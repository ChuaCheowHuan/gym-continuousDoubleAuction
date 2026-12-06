"""Unit tests for Continual Backprop's algorithm core.

No `Algorithm` and no Ray: everything here works on a plain `nn.Module`, which
is what `cbp.py` importing no RLlib buys. The wiring claims - that the mixin
composes, that the state survives a checkpoint, that it runs inside a real PPO
update - are in `integration/test_cbp_wiring.py`.

What these pin, in the order the algorithm runs:

  * Layer discovery finds the trunk-to-head layer, and does not find the parts
    of the network gradient descent is not training.
  * Each of the three utility measures matches the paper's formula, computed by
    hand rather than by the implementation under test.
  * A replacement zeroes the outgoing weights, resamples the incoming ones, and
    resets the bookkeeping and the optimiser slots.
  * The accumulator is a fractional counter, which is the detail that decides
    whether anything is ever replaced at a realistic replacement rate.
"""

import json
import logging
import math
import os

import pytest
import torch
import torch.nn as nn

from cda_cbp.cbp import (
    CBPConfig,
    CBPLayerState,
    ReplaceableLayer,
    activation_rows,
    activation_stats,
    bias_corrected,
    effective_rank,
    find_replaceable_layers,
    mature_fraction,
    plasticity_metrics,
    select_and_replace,
    synchronise_stats,
    update_utility,
    zero_stats,
)
from cda_cbp.learner import CBP_STATE, CBPLearnerMixin
from conftest import build_module, cbp, encoder_types, jepa_available, requires_jepa


def simple_block(fan_in=6, units=5, fan_out=3):
    """A bare `Linear -> Tanh -> Linear`, the shape the algorithm is defined on."""
    seq = nn.Sequential(nn.Linear(fan_in, units), nn.Tanh(), nn.Linear(units, fan_out))
    layer = ReplaceableLayer(name="block", incoming=seq[0], outgoing=[seq[2]], activation=seq[1])
    return seq, layer


# --- Layer discovery --------------------------------------------------------


class TestLayerDiscovery:
    """What counts as a replaceable layer, on the real modules."""

    def test_default_network_has_two_layers_per_network(self, spaces):
        """Four layers: two hidden layers each for the policy and the value net.

        This is the regression test for the structural trap. The second hidden
        layer's *outgoing* weights live in the pi/vf head, not in the encoder,
        so a walker that only descends into `encoder` finds one layer per
        network instead of two and silently leaves half the units unreplaceable.
        """
        layers = find_replaceable_layers(build_module(spaces))
        assert len(layers) == 4

        by_name = {layer.name: layer for layer in layers}
        assert set(by_name) == {
            "encoder.actor_encoder.net.mlp.0",
            "encoder.actor_encoder.net.mlp.2",
            "encoder.critic_encoder.net.mlp.0",
            "encoder.critic_encoder.net.mlp.2",
        }
        assert all(layer.num_units == 256 for layer in layers)

    def test_the_last_hidden_layer_consumes_into_the_head(self, spaces):
        """The policy head has 29 outputs and the value head exactly 1.

        29 = 9 category + 5 order_slot + 10 price + 3 price_offset + 2 for
        the one Box head's mean and log-std. It was 31 with the two size
        heads (docs/29 S3-2, S3-3) and 26 before `order_slot` existed (S3-24).
        """
        by_name = {l.name: l for l in find_replaceable_layers(build_module(spaces))}

        actor = by_name["encoder.actor_encoder.net.mlp.2"]
        critic = by_name["encoder.critic_encoder.net.mlp.2"]
        assert [out.out_features for out in actor.outgoing] == [29]
        assert [out.out_features for out in critic.outgoing] == [1]

        # The first hidden layer's consumer is still inside the encoder.
        assert [o.out_features for o in by_name["encoder.actor_encoder.net.mlp.0"].outgoing] == [
            256
        ]

    def test_a_shared_trunk_feeds_both_heads(self, spaces):
        """Under `vf_share_layers` one layer has two consumers, not one.

        The utility sums over both and a replacement zeroes both; getting this
        wrong would credit a unit for only half of what it contributes.
        """
        layers = find_replaceable_layers(build_module(spaces, vf_share_layers=True))
        assert len(layers) == 2
        last = max(layers, key=lambda layer: layer.name)
        assert sorted(out.out_features for out in last.outgoing) == [1, 29]

    @requires_jepa
    def test_frozen_layers_are_skipped(self, spaces):
        """The `jepa` encoder's EMA target trunk must not be replaceable.

        It is structurally identical to the trunk it mirrors, so discovery finds
        it; it is held under stop-gradient and updated by EMA, so replacing a
        unit there would break the EMA relationship and never be undone, because
        nothing updates it by gradient descent.
        """
        module = build_module(spaces, encoder_type="jepa")
        names = [layer.name for layer in find_replaceable_layers(module)]

        assert names, "the jepa encoder should still contribute its own blocks"
        assert not any("target_trunk" in name for name in names)
        assert any("trunk" in name for name in names)

    def test_an_unknown_scope_raises(self, spaces):
        with pytest.raises(ValueError, match="Unknown scope"):
            find_replaceable_layers(build_module(spaces), scope="everything")


# --- Config -----------------------------------------------------------------


class TestConfig:
    def test_rejects_unknown_settings(self):
        for field, value, message in (
            ("utility", "made_up", "Unknown utility"),
            ("scope", "made_up", "Unknown scope"),
            ("fire_on", "made_up", "Unknown fire_on"),
            ("utility_decay", 1.0, "utility_decay"),
            ("replacement_rate", -1.0, "replacement_rate"),
            ("maturity_threshold", -1, "maturity_threshold"),
            ("optimizer", "sgd", "Unknown optimizer"),
            ("count_rule", "while", "Unknown count_rule"),
        ):
            with pytest.raises(ValueError, match=message):
                CBPConfig(**{field: value})

    def test_from_dict_reads_the_prefixed_keys(self):
        config = CBPConfig.from_dict(
            {"cbp_enabled": True, "cbp_replacement_rate": 0.5, "unrelated": 1}
        )
        assert config.enabled and config.replacement_rate == 0.5

    @pytest.mark.parametrize(
        "field, value, message",
        [
            ("metrics_only", "false", "metrics_only"),
            ("reset_optimizer_state", "no", "reset_optimizer_state"),
            ("compensate_mean", 1, "compensate_mean"),
            ("replacement_rate", "1e-4", "replacement_rate"),
            ("utility_decay", "0.9", "utility_decay"),
            ("dead_unit_threshold", "0.01", "dead_unit_threshold"),
            ("maturity_threshold", 1.0, "maturity_threshold"),
            ("maturity_threshold", True, "maturity_threshold"),
            ("metrics_every_n_updates", 1.0, "metrics_every_n_updates"),
            ("metrics_every_n_updates", True, "metrics_every_n_updates"),
        ],
    )
    def test_rejects_values_of_the_wrong_type(self, field, value, message):
        """A truthy string is not a bool; it silently ran the wrong experiment (#12)."""
        with pytest.raises(ValueError, match=message):
            CBPConfig(**{field: value})

    @pytest.mark.parametrize(
        "field, value, message",
        [
            ("metrics_every_n_updates", 0, "metrics_every_n_updates"),
            ("metrics_every_n_updates", -1, "metrics_every_n_updates"),
            ("dead_unit_threshold", -0.1, "dead_unit_threshold"),
        ],
    )
    def test_rejects_out_of_range_values(self, field, value, message):
        with pytest.raises(ValueError, match=message):
            CBPConfig(**{field: value})

    def test_compensate_mean_on_a_recurrent_scope_warns(self, caplog):
        """The feed-forward layers still honour it; the LSTM layer cannot."""
        with caplog.at_level(logging.WARNING, logger="cda_cbp.cbp"):
            CBPConfig(compensate_mean=True, scope="recurrent")
        assert "compensate_mean" in caplog.text and "recurrent" in caplog.text


# --- The utility measures ---------------------------------------------------


class TestUtility:
    """Each formula against a hand-computed value, not against itself."""

    def setup_method(self):
        torch.manual_seed(0)
        self.seq, self.layer = simple_block()
        self.state = CBPLayerState.zeros(self.layer.num_units)
        self.h = torch.randn(8, self.layer.num_units)

    def _stats(self, config):
        return activation_stats(self.h, self.state, config)

    def test_contribution_utility_matches_nature_equation_1(self):
        config = CBPConfig(utility="contribution", utility_decay=0.5)
        stats = self._stats(config)

        expected_instant = self.h.abs().mean(0) * self.layer.outgoing[0].weight.abs().sum(0)
        corrected = update_utility(self.state, self.layer, stats, config)

        # One step from zero: u = (1 - decay) * instantaneous, then the bias
        # correction divides by (1 - decay^1), which is the same (1 - decay).
        torch.testing.assert_close(self.state.utility, 0.5 * expected_instant)
        torch.testing.assert_close(corrected, expected_instant)

    def test_mean_corrected_subtracts_the_running_mean(self):
        config = CBPConfig(utility="mean_corrected", utility_decay=0.5)
        # A non-zero history, so f_hat is not trivially zero.
        self.state.mean_act = torch.full((self.layer.num_units,), 0.25)
        self.state.age = torch.full((self.layer.num_units,), 3, dtype=torch.long)

        f_hat = bias_corrected(self.state.mean_act, self.state.age, 0.5)
        stats = self._stats(config)
        torch.testing.assert_close(stats["dev_abs_mean"], (self.h - f_hat).abs().mean(0))

        expected = stats["dev_abs_mean"] * self.layer.outgoing[0].weight.abs().sum(0)
        update_utility(self.state, self.layer, stats, config)
        # utility = decay * 0 + (1 - decay) * expected
        torch.testing.assert_close(self.state.utility, 0.5 * expected)

    def test_overall_utility_divides_by_the_incoming_magnitude(self):
        """The adaptation term: a unit with small incoming weights adapts faster."""
        config = CBPConfig(utility="overall", utility_decay=0.5)
        stats = self._stats(config)

        expected = (
            stats["dev_abs_mean"]
            * self.layer.outgoing[0].weight.abs().sum(0)
            / self.layer.incoming.weight.abs().sum(1)
        )
        update_utility(self.state, self.layer, stats, config)
        torch.testing.assert_close(self.state.utility, 0.5 * expected)

    def test_outgoing_magnitude_sums_over_every_consumer(self):
        """A shared trunk's unit is credited for both heads, not one."""
        config = CBPConfig(utility="contribution", utility_decay=0.5)
        second = nn.Linear(self.layer.num_units, 2)
        shared = ReplaceableLayer(
            name="shared",
            incoming=self.layer.incoming,
            outgoing=[self.layer.outgoing[0], second],
            activation=self.layer.activation,
        )
        stats = self._stats(config)
        expected = stats["abs_mean"] * (
            shared.outgoing[0].weight.abs().sum(0) + shared.outgoing[1].weight.abs().sum(0)
        )
        update_utility(self.state, shared, stats, config)
        torch.testing.assert_close(self.state.utility, 0.5 * expected)

    def test_age_advances_before_the_utility_is_corrected(self):
        config = CBPConfig(utility_decay=0.9)
        update_utility(self.state, self.layer, self._stats(config), config)
        assert torch.all(self.state.age == 1)

    def test_bias_correction_leaves_age_zero_alone(self):
        """Age 0 has a zero denominator; those units have no estimate yet."""
        value = torch.tensor([1.0, 2.0])
        age = torch.tensor([0, 2])
        out = bias_corrected(value, age, 0.5)
        assert out[0] == 1.0
        assert out[1] == pytest.approx(2.0 / (1 - 0.25))


# --- Replacement ------------------------------------------------------------


class TestReplacement:
    def setup_method(self):
        torch.manual_seed(0)
        self.seq, self.layer = simple_block()
        self.state = CBPLayerState.zeros(self.layer.num_units)
        self.config = CBPConfig(enabled=True, replacement_rate=1.0, maturity_threshold=0)

    def _mature(self, ages=10):
        self.state.age = torch.full((self.layer.num_units,), ages, dtype=torch.long)

    def test_replacement_zeroes_outgoing_and_resamples_incoming(self):
        self._mature()
        utility = torch.tensor([5.0, 0.1, 5.0, 5.0, 5.0])
        before_in = self.layer.incoming.weight.clone()

        replaced = select_and_replace(self.state, self.layer, utility, self.config)

        assert replaced == [1]
        assert torch.all(self.layer.outgoing[0].weight[:, 1] == 0.0)
        assert not torch.equal(self.layer.incoming.weight[1], before_in[1])
        # Every other unit is untouched.
        untouched = [0, 2, 3, 4]
        torch.testing.assert_close(self.layer.incoming.weight[untouched], before_in[untouched])

    def test_resampled_weights_come_from_the_layers_init_distribution(self):
        """PyTorch's default `nn.Linear` init: U(+/- 1/sqrt(fan_in))."""
        self._mature()
        bound = 1.0 / math.sqrt(self.layer.incoming.in_features)
        select_and_replace(
            self.state,
            self.layer,
            torch.tensor([0.0, 5.0, 5.0, 5.0, 5.0]),
            self.config,
        )
        assert torch.all(self.layer.incoming.weight[0].abs() <= bound)
        # The papers zero a new unit's bias rather than drawing it (gym-CDA #251).
        assert self.layer.incoming.bias[0] == 0.0
        assert torch.all(self.layer.incoming.bias[1:] != 0.0)

    def test_the_replacement_injects_no_new_randomness(self):
        """The exact half of the guarantee.

        Once the outgoing weights are zero, the fresh random incoming weights
        are multiplied by zero and reach the output not at all. What *does* move
        the function is dropping the old unit's contribution, which nothing
        makes zero - it is bounded only by selecting minimum utility. See
        docs/16 section 16.13.
        """
        self._mature()
        x = torch.randn(16, self.layer.incoming.in_features)

        with torch.no_grad():
            self.layer.outgoing[0].weight[:, 2] = 0.0
        after_zeroing = self.seq(x).clone()

        select_and_replace(
            self.state,
            self.layer,
            torch.tensor([5.0, 5.0, 0.0, 5.0, 5.0]),
            self.config,
        )
        torch.testing.assert_close(self.seq(x), after_zeroing, rtol=0, atol=0)

    def test_replacement_resets_utility_age_and_mean(self):
        self._mature()
        self.state.utility.fill_(3.0)
        self.state.mean_act.fill_(3.0)
        select_and_replace(
            self.state,
            self.layer,
            torch.tensor([0.0, 5.0, 5.0, 5.0, 5.0]),
            self.config,
        )
        assert self.state.utility[0] == 0.0
        assert self.state.mean_act[0] == 0.0
        assert self.state.age[0] == 0

    def test_adam_moments_are_cleared_for_the_replaced_slices(self):
        """arXiv Algorithm 2: an inherited second moment keeps the unit dead."""
        self._mature()
        optimizer = torch.optim.Adam(self.seq.parameters(), lr=0.1)
        self.seq(torch.randn(4, self.layer.incoming.in_features)).sum().backward()
        optimizer.step()

        assert optimizer.state[self.layer.incoming.weight]["exp_avg_sq"].abs().sum() > 0

        select_and_replace(
            self.state,
            self.layer,
            torch.tensor([0.0, 5.0, 5.0, 5.0, 5.0]),
            self.config,
            optimizer=optimizer,
        )
        for key in ("exp_avg", "exp_avg_sq"):
            assert torch.all(optimizer.state[self.layer.incoming.weight][key][0] == 0)
            assert torch.all(optimizer.state[self.layer.outgoing[0].weight][key][:, 0] == 0)

    def test_optimizer_reset_can_be_switched_off(self):
        self._mature()
        optimizer = torch.optim.Adam(self.seq.parameters(), lr=0.1)
        self.seq(torch.randn(4, self.layer.incoming.in_features)).sum().backward()
        optimizer.step()
        config = CBPConfig(
            enabled=True,
            replacement_rate=1.0,
            maturity_threshold=0,
            reset_optimizer_state=False,
        )
        select_and_replace(
            self.state,
            self.layer,
            torch.tensor([0.0, 5.0, 5.0, 5.0, 5.0]),
            config,
            optimizer=optimizer,
        )
        assert optimizer.state[self.layer.incoming.weight]["exp_avg_sq"][0].abs().sum() > 0


class TestAccumulator:
    """The fractional counter, which decides whether anything ever fires."""

    def setup_method(self):
        torch.manual_seed(0)
        self.seq, self.layer = simple_block(units=5)
        self.state = CBPLayerState.zeros(5)
        self.state.age = torch.full((5,), 10, dtype=torch.long)
        self.utility = torch.arange(5, dtype=torch.float)

    def test_a_small_rate_replaces_nothing_until_the_counter_fills(self):
        """`rate * n` rounded to an integer would be 0 forever; it accumulates."""
        config = CBPConfig(enabled=True, replacement_rate=0.1, maturity_threshold=0)
        # 5 units * 0.1 = 0.5 per step, so nothing on the first step.
        assert select_and_replace(self.state, self.layer, self.utility, config) == []
        assert self.state.accumulator == pytest.approx(0.5)
        # 1.0 exactly is not > 1.0; the third step is the one that fires.
        assert select_and_replace(self.state, self.layer, self.utility, config) == []
        assert select_and_replace(self.state, self.layer, self.utility, config) == [0]
        assert self.state.accumulator == pytest.approx(0.5)

    def test_at_most_one_unit_is_replaced_per_step(self):
        """Nature Algorithm 1 says `If c > 1`, not `while` - the cap is the spec.

        5 units at a rate of 0.5 accumulates 2.5 in one step, which a `while`
        would spend on two replacements. The cap is what bounds how far a single
        optimiser step can move the function, which is what makes a replacement
        safe to run inside PPO's minibatch loop.
        """
        config = CBPConfig(enabled=True, replacement_rate=0.5, maturity_threshold=0)
        replaced = select_and_replace(self.state, self.layer, self.utility, config)
        assert len(replaced) == 1
        # 2.5 - 1.0 would leave 1.5 pending, more than one step can spend: capped (#26).
        assert self.state.accumulator == pytest.approx(1.0)

    def test_immature_units_are_never_selected(self):
        """A just-replaced unit has zero utility and must still be protected."""
        config = CBPConfig(enabled=True, replacement_rate=1.0, maturity_threshold=5)
        self.state.age = torch.tensor([0, 10, 10, 10, 10])
        # Unit 0 has the lowest utility but is immature.
        for _ in range(3):
            replaced = select_and_replace(self.state, self.layer, self.utility, config)
            assert 0 not in replaced

    def test_nothing_happens_when_no_unit_is_mature(self):
        config = CBPConfig(enabled=True, replacement_rate=1.0, maturity_threshold=100)
        assert select_and_replace(self.state, self.layer, self.utility, config) == []
        assert self.state.accumulator == 0.0

    def test_a_known_eligible_step_does_not_read_the_count(self):
        """With `arxiv` and a positive previous count, the common step needs no device read."""
        state = CBPLayerState.zeros(5, device=torch.device("meta"))
        state.n_eligible_last = 1
        config = CBPConfig(
            enabled=True, count_rule="arxiv", replacement_rate=1e-6, maturity_threshold=0
        )
        # `.item()` on a meta tensor raises; the cached path returns before it.
        assert select_and_replace(state, self.layer, torch.zeros(5), config) == []

    def test_metrics_only_never_replaces(self):
        config = CBPConfig(
            enabled=True,
            metrics_only=True,
            replacement_rate=1.0,
            maturity_threshold=0,
        )
        before = self.layer.outgoing[0].weight.clone()
        assert select_and_replace(self.state, self.layer, self.utility, config) == []
        torch.testing.assert_close(self.layer.outgoing[0].weight, before)

    def test_replacements_are_counted(self):
        """The metric that tells a working mechanism from one that never fired."""
        config = CBPConfig(enabled=True, replacement_rate=0.5, maturity_threshold=0)
        for _ in range(4):
            select_and_replace(self.state, self.layer, self.utility, config)
        assert self.state.replacements == 4


class TestDeterminism:
    """A seeded run must stay reproducible; `test_seeding.py` pins that."""

    def test_the_same_generator_gives_the_same_weights(self):
        config = CBPConfig(enabled=True, replacement_rate=1.0, maturity_threshold=0)
        results = []
        for _ in range(2):
            torch.manual_seed(0)
            seq, layer = simple_block()
            state = CBPLayerState.zeros(layer.num_units)
            state.age = torch.full((layer.num_units,), 10, dtype=torch.long)
            generator = torch.Generator().manual_seed(1234)
            select_and_replace(
                state,
                layer,
                torch.tensor([0.0, 5.0, 5.0, 5.0, 5.0]),
                config,
                generator=generator,
            )
            results.append(layer.incoming.weight[0].clone())
        torch.testing.assert_close(results[0], results[1])

    def test_replacement_does_not_disturb_the_global_stream(self):
        """A dedicated generator, so an otherwise seeded run does not diverge."""
        config = CBPConfig(enabled=True, replacement_rate=1.0, maturity_threshold=0)
        seq, layer = simple_block()
        state = CBPLayerState.zeros(layer.num_units)
        state.age = torch.full((layer.num_units,), 10, dtype=torch.long)

        torch.manual_seed(99)
        expected = torch.randn(3)

        torch.manual_seed(99)
        select_and_replace(
            state,
            layer,
            torch.tensor([0.0, 5.0, 5.0, 5.0, 5.0]),
            config,
            generator=torch.Generator().manual_seed(7),
        )
        torch.testing.assert_close(torch.randn(3), expected)


# --- State ------------------------------------------------------------------


class _CheckpointableBase:
    from ray.rllib.utils.checkpoints import Checkpointable as _C

    _check_component = _C._check_component

    def get_state(self, components=None, *, not_components=None, **kwargs):
        return {}

    def set_state(self, state):
        return None


class _GeneratorLearner(CBPLearnerMixin, _CheckpointableBase):
    """The smallest Learner that can round-trip CBP's generator and counter."""

    def __init__(self):
        seq, layer = simple_block(units=5)
        self.seq = seq
        self.layer = layer
        self._cbp_state = {"m": {layer.name: CBPLayerState.zeros(layer.num_units)}}
        self._cbp_generator = torch.Generator().manual_seed(11)
        self._cbp_updates = 0


class TestState:
    def test_round_trips(self):
        state = CBPLayerState.zeros(4)
        state.utility.fill_(1.5)
        state.age = torch.tensor([1, 2, 3, 4])
        state.accumulator = 0.75
        state.replacements = 9

        restored = CBPLayerState.zeros(4)
        restored.set_state(state.get_state())

        torch.testing.assert_close(restored.utility, state.utility)
        torch.testing.assert_close(restored.age, state.age)
        assert restored.accumulator == 0.75
        assert restored.replacements == 9

    def test_the_generator_and_update_counter_round_trip(self):
        """A resume must continue the same stream, not restart from the seed (#14)."""
        first = _GeneratorLearner()
        for _ in range(7):
            torch.rand(1, generator=first._cbp_generator)
        first._cbp_updates = 23
        snapshot = first.get_state()

        second = _GeneratorLearner()
        second.set_state(snapshot)

        assert second._cbp_updates == 23
        expected = torch.rand(8, generator=first._cbp_generator)
        actual = torch.rand(8, generator=second._cbp_generator)
        torch.testing.assert_close(actual, expected)

    def test_a_restored_generator_picks_the_same_replacement(self):
        first = _GeneratorLearner()
        first._cbp_state["m"][first.layer.name].age.fill_(10)
        for _ in range(3):
            torch.rand(1, generator=first._cbp_generator)
        snapshot = first.get_state()

        second = _GeneratorLearner()
        second.seq.load_state_dict(first.seq.state_dict())
        second.set_state(snapshot)

        utility = torch.tensor([5.0, 0.1, 5.0, 5.0, 5.0])
        config = CBPConfig(enabled=True, replacement_rate=1.0, maturity_threshold=0)
        left = select_and_replace(
            first._cbp_state["m"][first.layer.name],
            first.layer,
            utility,
            config,
            generator=first._cbp_generator,
        )
        right = select_and_replace(
            second._cbp_state["m"][second.layer.name],
            second.layer,
            utility,
            config,
            generator=second._cbp_generator,
        )

        assert left == right == [1]
        torch.testing.assert_close(first.layer.incoming.weight, second.layer.incoming.weight)


# --- Metrics ----------------------------------------------------------------


class TestMetrics:
    def test_effective_rank_is_nan_below_two_rows(self):
        """The one way the metric differs from gym-CDA's probe, which it calls: fewer than two
        rows is NaN in a metric series, where the probe's 0 would read as total collapse."""
        from gym_continuousDoubleAuction.train.probe import rank as rank_module

        for matrix in (torch.empty(0, 8), torch.ones(1, 8)):
            assert rank_module.effective_rank(matrix.numpy()) == 0
            assert math.isnan(effective_rank(matrix))

    def test_dead_and_saturated_fractions(self):
        seq, layer = simple_block(units=4)
        config = CBPConfig(dead_unit_threshold=0.1)
        # Two dead units, one saturated.
        h = torch.tensor([[0.0, 0.01, 0.5, 0.95]]).repeat(4, 1)
        state = CBPLayerState.zeros(4)
        stats = activation_stats(h, state, config)
        metrics = plasticity_metrics(layer, stats, torch.zeros(4), config)
        assert metrics["dead_unit_frac"] == 0.5
        assert metrics["saturated_unit_frac"] == 0.25

    @pytest.mark.parametrize("activation", [nn.GELU(), nn.ReLU(), None])
    def test_unbounded_activations_have_no_saturation_metric(self, activation):
        """A strongly active GELU unit is healthy, not saturated (#28)."""
        linear_in, linear_out = nn.Linear(6, 4), nn.Linear(4, 3)
        children = [linear_in] + ([activation] if activation is not None else []) + [linear_out]
        seq = nn.Sequential(*children)
        layer = ReplaceableLayer("block", seq[0], [seq[-1]], activation)
        config = CBPConfig()
        h = torch.full((4, 4), 10.0)  # far past tanh's 0.9
        stats = activation_stats(h, CBPLayerState.zeros(4), config)
        metrics = plasticity_metrics(layer, stats, torch.zeros(4), config)
        assert "saturated_unit_frac" not in metrics

    @pytest.mark.parametrize("activation", [nn.Tanh(), nn.Sigmoid()])
    def test_bounded_activations_keep_the_saturation_metric(self, activation):
        seq = nn.Sequential(nn.Linear(6, 4), activation, nn.Linear(4, 3))
        layer = ReplaceableLayer("block", seq[0], [seq[2]], activation)
        stats = activation_stats(torch.full((4, 4), 0.95), CBPLayerState.zeros(4), CBPConfig())
        metrics = plasticity_metrics(layer, stats, torch.zeros(4), CBPConfig())
        assert metrics["saturated_unit_frac"] == 1.0

    def test_mature_fraction_reports_a_mechanism_that_cannot_fire(self):
        """The metric that distinguishes 'no effect' from 'never ran'."""
        state = CBPLayerState.zeros(4)
        state.age = torch.tensor([1, 2, 300, 400])
        assert mature_fraction(state, CBPConfig(maturity_threshold=100)) == 0.5
        assert mature_fraction(state, CBPConfig(maturity_threshold=10_000)) == 0.0


class TestActivationStats:
    def test_a_time_major_batch_is_flattened_not_sliced(self):
        """A recurrent module gives (B, T, n); every row is an observation."""
        state = CBPLayerState.zeros(3)
        config = CBPConfig()
        h = torch.randn(2, 5, 3)
        stats = activation_stats(h, state, config)
        torch.testing.assert_close(stats["mean"], h.reshape(-1, 3).mean(0))

    def test_nothing_returned_carries_a_gradient(self):
        """The hook must not pin the autograd graph until the next forward."""
        seq, layer = simple_block()
        h = seq[:2](torch.randn(4, layer.incoming.in_features))
        assert h.requires_grad
        stats = activation_stats(h, CBPLayerState.zeros(5), CBPConfig())
        assert not any(value.requires_grad for value in stats.values())

    def test_a_loss_mask_drops_padded_rows(self):
        """A stateful encoder's zero padding is not an activation (#10)."""
        h = torch.randn(2, 5, 3)
        mask = torch.tensor([[1, 1, 0, 0, 0], [1, 1, 1, 0, 0]], dtype=torch.bool)
        stats = activation_stats(h, CBPLayerState.zeros(3), CBPConfig(), mask=mask)
        valid = h.reshape(-1, 3)[mask.reshape(-1)]

        assert int(stats["rows"]) == 5
        torch.testing.assert_close(stats["mean"], valid.mean(0))
        torch.testing.assert_close(activation_rows(h, mask), valid)

    def test_a_loss_mask_with_the_wrong_number_of_rows_raises(self):
        with pytest.raises(ValueError, match="loss_mask"):
            activation_stats(
                torch.randn(2, 5, 3),
                CBPLayerState.zeros(3),
                CBPConfig(),
                mask=torch.ones(4, dtype=torch.bool),
            )


# --- Device placement -------------------------------------------------------


class TestDevicePlacement:
    """State and RNG must live where the parameters live.

    None of this can be *executed* on a CPU-only box, which is the whole reason
    the bugs it covers shipped. What is checkable everywhere is the property
    that actually matters: that the device is derived from the module rather
    than defaulted, and that nothing hardcodes a CPU one. A meta-device module
    gives a non-CPU device to check against without needing a GPU.
    """

    def test_the_learner_derives_the_device_from_the_weights(self, spaces):
        """`_cbp_attach` must read the device off the layer, not default it.

        The module is moved to the learner's device by `super().build()` before
        any of this runs, so the weight is authoritative. A default-constructed
        state would sit on the CPU while `h` arrived on CUDA, and
        `activation_stats`'s `h - f_hat` would raise on the first forward pass
        of every GPU run. A meta-device module stands in for CUDA.
        """
        learner = TestNothingToReplace._Learner(build_module(spaces).to("meta"))
        learner._cbp_attach("policy_0")
        states = learner._cbp_state["policy_0"].values()
        assert states and all(s.utility.device.type == "meta" for s in states)
        assert all(s.age.device.type == "meta" for s in states)

    def test_a_layers_device_is_its_weights_device(self):
        """`layer.device` is what `_cbp_attach` reads, so it must be the weight's,
        for the Linear layers and for an LSTM's, whose unit is not a Linear row."""
        from cda_cbp.cbp import RecurrentLayer

        linear = ReplaceableLayer(
            "l", nn.Linear(3, 4, device="meta"), [nn.Linear(4, 2, device="meta")]
        )
        recurrent = RecurrentLayer(
            "r", nn.LSTM(3, 4, device="meta"), [nn.Linear(4, 2, device="meta")]
        )
        assert linear.device.type == "meta" and recurrent.device.type == "meta"

    def test_the_generator_is_built_on_the_learners_device(self):
        """`uniform_` refuses a generator whose device type differs.

        A CPU generator on a CUDA run does not fail at build time - it fails
        the first time a replacement actually fires, tens of optimiser steps in.
        """
        import inspect

        from cda_cbp import learner as cbp_learner

        source = inspect.getsource(cbp_learner.CBPLearnerMixin.build)
        assert "torch.Generator(device=self._cbp_device())" in source

    def test_reinitialise_draws_onto_the_parameters_device(self):
        """The resampled row must be built from the weight, not from scratch."""
        import inspect

        from cda_cbp import cbp

        source = inspect.getsource(cbp._reinitialise)
        # `empty_like` inherits device and dtype from the weight; `torch.empty`
        # or `torch.rand` with an explicit shape would not.
        assert "torch.empty_like(weight[index])" in source


class TestNothingToReplace:
    """CBP on a module with no replaceable layer must say so.

    `lstm` is that module: its token MLP is `Linear -> GELU` with no second
    Linear, and the recurrent cell and heads are not the two-Linear shape, so
    discovery finds nothing. `_cbp_attach` used to return quietly, and a run
    with `cbp_enabled` on `lstm` then trained exactly like one with it off -
    no replacements, no metrics, no message.
    """

    class _Learner(CBPLearnerMixin):
        def __init__(self, module):
            self.module = {"policy_0": module}
            self._cbp_config = CBPConfig(enabled=True)
            self._cbp_layers, self._cbp_state, self._cbp_handles = {}, {}, []

        def should_module_be_updated(self, module_id):
            return True

    def test_a_trained_module_with_nothing_to_replace_warns(self, spaces, caplog):
        learner = self._Learner(build_module(spaces, encoder_type="lstm"))
        with caplog.at_level(logging.WARNING, logger="gym_continuousDoubleAuction"):
            learner._cbp_attach("policy_0")
        assert "policy_0" in caplog.text and "no layer" in caplog.text
        assert learner._cbp_layers == {}

    def test_a_module_with_layers_does_not_warn(self, spaces, caplog):
        learner = self._Learner(build_module(spaces))
        with caplog.at_level(logging.WARNING, logger="gym_continuousDoubleAuction"):
            learner._cbp_attach("policy_0")
        assert "no layer" not in caplog.text
        assert len(learner._cbp_layers["policy_0"]) == 4


class TestStateHonoursTheComponentFilter:
    """`get_state` must leave CBP state out when the caller did not ask for it.

    Every training iteration syncs weights with
    `get_state(components="rl_module")`. The mixin used to add its per-layer
    utility, mean-activation and age tensors to that too - a device-to-host
    copy of every hooked layer, then thrown away by the caller.
    """

    class _Base:
        from ray.rllib.utils.checkpoints import Checkpointable as _C

        _check_component = _C._check_component

        def get_state(self, components=None, *, not_components=None, **kwargs):
            return {}

    class _Learner(CBPLearnerMixin, _Base):
        def __init__(self):
            self._cbp_state = {"policy_0": {"layer": CBPLayerState.zeros(2)}}

    def test_a_full_state_carries_it(self):
        assert CBP_STATE in self._Learner().get_state()

    def test_a_weights_only_state_does_not(self):
        assert CBP_STATE not in self._Learner().get_state(components="rl_module")
        assert CBP_STATE not in self._Learner().get_state("rl_module")

    def test_it_can_be_excluded_by_name(self):
        assert CBP_STATE not in self._Learner().get_state(not_components=CBP_STATE)


class TestDDPUnwrapping:
    """Discovery must see through RLlib's DistributedDataParallel wrapper."""

    class _FakeDDP(nn.Module):
        """Stands in for `TorchDDPRLModule`.

        Same two properties that matter: the real module is a submodule named
        `module`, and no attribute forwarding is defined - so `wrapper.encoder`
        does not resolve, and `named_modules()` prefixes every name with
        `module.`.
        """

        def __init__(self, wrapped):
            super().__init__()
            self.module = wrapped

        def unwrapped(self):
            return self.module

    def test_a_wrapped_module_yields_the_same_layers(self, spaces):
        """Without unwrapping this drops the trunk-to-head layers silently.

        `_trunk_head_layers` reads `encoder`/`pi`/`vf` by attribute, which the
        wrapper does not forward, so it would return nothing and the default
        network would come back with 2 replaceable layers instead of 4 - half
        the mechanism, no error, and healthy-looking metrics.
        """
        module = build_module(spaces)
        plain = find_replaceable_layers(module)
        wrapped = find_replaceable_layers(self._FakeDDP(module))

        assert len(plain) == 4
        assert len(wrapped) == len(plain)

    def test_layer_names_are_unchanged_by_wrapping(self, spaces):
        """Names are checkpoint keys, so they must not depend on `num_learners`.

        `named_modules()` on the wrapper prefixes everything with `module.`. If
        that reached the state dict, a checkpoint from a single-learner run
        could not be restored into a distributed one, or the reverse.
        """
        module = build_module(spaces)
        plain = sorted(l.name for l in find_replaceable_layers(module))
        wrapped = sorted(l.name for l in find_replaceable_layers(self._FakeDDP(module)))

        assert wrapped == plain
        assert not any(name.startswith("module.") for name in wrapped)


class TestAUnitIsJudgedOnEveryCallOfTheStep:
    """docs/29 R-14 (#184): the hook combined nothing, so a layer that ran twice in one step
    (each MoE expert once per top-k slot; the JEPA trunk on the masked and the full input) was
    judged on its last call alone."""

    @staticmethod
    def _probe(units=4, activation=None):
        from cda_cbp.cbp import (
            CBPConfig,
            CBPLayerState,
            ReplaceableLayer,
        )
        from cda_cbp.learner import CBPLearnerMixin

        mixin = CBPLearnerMixin.__new__(CBPLearnerMixin)
        mixin._cbp_config = CBPConfig(enabled=True)
        mixin._cbp_state = {"m": {"t": CBPLayerState.zeros(units)}}
        mixin._cbp_stats, mixin._cbp_activations, mixin._cbp_updates = {}, {}, 0
        mixin._cbp_collecting = True
        mixin._cbp_loss_masks = {}
        first, act = nn.Linear(3, units), activation or nn.Tanh()
        layer = ReplaceableLayer("t", first, [nn.Linear(units, 2)], act)
        act.register_forward_hook(mixin._cbp_hook("m", layer))
        return mixin, first, act

    def test_two_calls_in_a_step_equal_one_call_on_both_batches(self):
        mixin, first, act = self._probe()
        a, b = torch.randn(32, 3), torch.randn(8, 3) * 5 + 3  # different sizes and scales

        act(first(a))
        act(first(b))
        kept = mixin._cbp_stats[("m", "t")]

        mixin2, first2, act2 = self._probe()
        first2.load_state_dict(first.state_dict())
        act2(first2(torch.cat([a, b])))
        whole = mixin2._cbp_stats[("m", "t")]

        for key in ("mean", "abs_mean", "dev_abs_mean"):
            assert torch.allclose(kept[key], whole[key], atol=1e-6), key
        assert int(kept["rows"]) == 40

    def test_the_last_call_alone_is_not_what_is_kept(self):
        mixin, first, act = self._probe()
        a, b = torch.randn(32, 3), torch.randn(32, 3) * 5 + 3

        act(first(a))
        act(first(b))

        last_only = act(first(b)).abs().mean(0).detach()
        assert not torch.allclose(mixin._cbp_stats[("m", "t")]["abs_mean"], last_only)

    def test_a_new_step_starts_from_nothing(self):
        mixin, first, act = self._probe()
        act(first(torch.randn(16, 3)))
        mixin._cbp_stats.pop(("m", "t"))  # what `_cbp_run` does when it consumes a step

        act(first(torch.randn(16, 3)))

        assert int(mixin._cbp_stats[("m", "t")]["rows"]) == 16

    def test_a_single_call_is_unchanged(self):
        mixin, first, act = self._probe()
        x = torch.randn(16, 3)

        act(first(x))

        assert torch.allclose(mixin._cbp_stats[("m", "t")]["abs_mean"], act(first(x)).abs().mean(0))

    def test_the_rank_sample_contains_both_calls(self):
        """The rank metric must not see only the last call (#27)."""
        mixin, first, act = self._probe(activation=nn.Identity())
        a, b = torch.randn(600, 3), torch.randn(600, 3) * 5 + 3

        act(first(a))
        act(first(b))
        sample = mixin._cbp_activations[("m", "t")]

        assert sample.shape[0] == 1024
        torch.testing.assert_close(sample[0], first(a)[0].detach())
        torch.testing.assert_close(sample[-1], first(b)[-1].detach())

    def test_a_small_rank_sample_keeps_every_row_from_both_calls(self):
        mixin, first, act = self._probe(activation=nn.Identity())
        a, b = torch.randn(20, 3), torch.randn(12, 3)

        act(first(a))
        act(first(b))

        torch.testing.assert_close(
            mixin._cbp_activations[("m", "t")],
            torch.cat([first(a).detach(), first(b).detach()]),
        )

    def test_a_forward_outside_the_update_is_ignored(self):
        """The GAE connector's `compute_values` pass must not be counted (#11)."""
        mixin, first, act = self._probe()
        mixin._cbp_collecting = False

        act(first(torch.randn(16, 3)))

        assert mixin._cbp_stats == {} and mixin._cbp_activations == {}

    def test_the_hook_applies_the_loss_mask_to_stats_and_rank_sample(self):
        mixin, first, act = self._probe(activation=nn.Identity())
        x = torch.randn(2, 5, 3)
        mask = torch.tensor([[1, 1, 0, 0, 0], [1, 1, 1, 0, 0]], dtype=torch.bool)
        mixin._cbp_loss_masks = {"m": mask}

        act(first(x))

        stats = mixin._cbp_stats[("m", "t")]
        sample = mixin._cbp_activations[("m", "t")]
        assert int(stats["rows"]) == int(mask.sum()) == sample.shape[0]
        torch.testing.assert_close(stats["abs_mean"], sample.abs().mean(0))

    def test_the_update_brackets_collection(self):
        seen = []

        class Base:
            def _uncompiled_update(learner, batch, **kwargs):
                seen.append(learner._cbp_collecting)
                return "result"

        class Learner(CBPLearnerMixin, Base):
            pass

        learner = Learner()
        assert learner._uncompiled_update({}) == "result"
        assert seen == [True]
        assert learner._cbp_collecting is False


class TestMeanCompensation:
    """docs/29 R-13 (#183): a replaced unit's mean contribution can be moved into the next bias.

    Zeroing a unit's outgoing weights, as the papers do, removes whatever steady glow it fed
    the next layer. A saturated tanh unit looks useless to `overall` utility (its activation
    never varies), is replaced first, and its constant contribution disappears: one
    replacement shifted the outputs by about 8-10 standard deviations. `cbp_compensate_mean`
    leaves a bias of the same size behind. Default off, so the paper's rule stays the baseline.
    """

    @staticmethod
    def _net(compensate):
        from cda_cbp import cbp as cbp_module

        torch.manual_seed(0)
        l1, act, l2 = nn.Linear(8, 16), nn.Tanh(), nn.Linear(16, 4)
        with torch.no_grad():
            l1.bias[0] = 8.0  # unit 0 sits at tanh's ceiling: ~1.0 whatever the input
            l2.weight[:, 0] = torch.tensor([2.0, -1.5, 1.0, 0.5])
        net = nn.Sequential(l1, act, l2)
        layer = cbp_module.ReplaceableLayer("t", l1, [l2], act)
        config = cbp_module.CBPConfig(
            enabled=True,
            replacement_rate=0.5,
            maturity_threshold=10,
            utility="overall",
            utility_decay=0.9,
            compensate_mean=compensate,
        )
        state = cbp_module.CBPLayerState.zeros(16)
        data = torch.randn(2000, 8)
        for i in range(60):
            x = data[i * 32 : i * 32 + 32]
            stats = cbp_module.activation_stats(act(l1(x)), state, config)
            cbp_module.update_utility(state, layer, stats, config)
        return cbp_module, net, layer, state, config

    @pytest.mark.parametrize("compensate, small", [(True, True), (False, False)])
    def test_the_output_shift_of_replacing_a_saturated_unit(self, compensate, small):
        cbp_module, net, layer, state, config = self._net(compensate)
        x = torch.randn(512, 8)
        before = net(x)

        cbp_module._reinitialise(state, layer, 0, None, None, config)

        shift = (net(x) - before).mean(0).abs().max().item()
        assert (shift < 0.1) is small, f"max mean output shift {shift:.3f}"

    def test_without_compensation_the_shift_is_the_whole_contribution(self):
        """Pins the paper-faithful path: `-1.0 x (outgoing weights)` for a unit at ~1.0."""
        cbp_module, net, layer, state, config = self._net(False)
        x = torch.randn(512, 8)
        before = net(x)
        cbp_module._reinitialise(state, layer, 0, None, None, config)
        shift = (net(x) - before).mean(0)
        assert torch.allclose(shift, -torch.tensor([2.0, -1.5, 1.0, 0.5]), atol=0.05)

    def test_a_layer_whose_consumer_has_no_bias_is_left_alone(self):
        cbp_module, net, layer, state, config = self._net(True)
        layer.outgoing[0].bias = None
        cbp_module._reinitialise(state, layer, 0, None, None, config)  # must not raise
        assert torch.all(layer.outgoing[0].weight[:, 0] == 0)

    def test_it_reaches_the_learner_and_is_unrestorable(self):
        from gym_continuousDoubleAuction.train.checkpoint import _config_fingerprint
        from gym_continuousDoubleAuction.train.config import TrainConfig
        from gym_continuousDoubleAuction.train.train import build_config

        from cda_cbp.config import DEFAULTS
        from cda_cbp.learner import _as_config

        assert DEFAULTS["compensate_mean"] is False
        ppo, _cb = build_config(TrainConfig(**cbp(compensate_mean=True)))
        assert _as_config(ppo.learner_config_dict).compensate_mean is True
        # Every resolved extension setting is fingerprinted, so a resume cannot change it.
        assert _config_fingerprint(ppo)["ext.cbp.compensate_mean"] is True


class TestContinualBackpropWithSeveralLearners:
    """docs/15 R-12 (#182): the replacement choice is synchronised (#31).

    Several learners keep one set of weights by averaging gradients. CBP
    overwrites weights directly, so it all-reduces each layer's statistics
    first; every learner then ranks and replaces the same units.
    """

    @pytest.mark.parametrize("learners", [0, 1, 2])
    def test_any_learner_count_is_accepted(self, learners):
        from gym_continuousDoubleAuction.train.config import TrainConfig

        TrainConfig(**cbp(), num_learners=learners)

    def test_measuring_only_with_many_learners_is_still_fine(self):
        from gym_continuousDoubleAuction.train.config import TrainConfig

        TrainConfig(**cbp(metrics_only=True), num_learners=2)

    def test_statistics_are_all_reduced_weighted_by_rows(self, monkeypatch):
        """Rank 1's rows are combined with rank 2's, rather than overwriting them."""
        import cda_cbp.cbp as cbp_module

        distributed = cbp_module.torch.distributed
        monkeypatch.setattr(distributed, "is_available", lambda: True)
        monkeypatch.setattr(distributed, "is_initialized", lambda: True)
        monkeypatch.setattr(distributed, "get_world_size", lambda: 2)

        others = iter(
            [
                3.0,  # rows: rank 2 observed three
                torch.tensor([6.0, 12.0]),  # mean * rows
                torch.tensor([3.0, 6.0]),  # abs_mean * rows
                torch.tensor([9.0, 18.0]),  # dev_abs_mean * rows
            ]
        )

        def fake_all_reduce(tensor, op=None):
            tensor.add_(others.__next__())

        monkeypatch.setattr(distributed, "all_reduce", fake_all_reduce)
        monkeypatch.setattr(distributed, "broadcast", lambda tensor, src=0: None)
        stats = {
            "mean": torch.tensor([0.5, 1.0]),
            "abs_mean": torch.tensor([1.0, 2.0]),
            "dev_abs_mean": torch.tensor([2.0, 4.0]),
            "rows": torch.tensor(2.0),
        }

        reduced = synchronise_stats(stats)

        assert float(reduced["rows"]) == 5.0
        torch.testing.assert_close(
            reduced["mean"], (2 * stats["mean"] + 3 * torch.tensor([2.0, 4.0])) / 5
        )
        torch.testing.assert_close(
            reduced["abs_mean"], (2 * stats["abs_mean"] + torch.tensor([3.0, 6.0])) / 5
        )
        torch.testing.assert_close(
            reduced["dev_abs_mean"], (2 * stats["dev_abs_mean"] + torch.tensor([9.0, 18.0])) / 5
        )

    def test_zero_rows_means_nothing_to_update(self, monkeypatch):
        import cda_cbp.cbp as cbp_module

        distributed = cbp_module.torch.distributed
        monkeypatch.setattr(distributed, "is_available", lambda: True)
        monkeypatch.setattr(distributed, "is_initialized", lambda: True)
        monkeypatch.setattr(distributed, "get_world_size", lambda: 2)
        monkeypatch.setattr(distributed, "all_reduce", lambda tensor, op=None: None)
        assert synchronise_stats(zero_stats(3)) is None

    def test_outside_a_distributed_run_the_stats_are_unchanged(self):
        stats = {
            "mean": torch.ones(3),
            "abs_mean": torch.ones(3),
            "dev_abs_mean": torch.ones(3),
            "rows": torch.tensor(4.0),
        }
        assert synchronise_stats(stats) is stats


class TestDiscoveryMatchesTheRecordedLayers:
    """Every encoder's replaceable layers, as discovered on master at f7c1353.

    CBP's state is keyed by layer name across a checkpoint, so the layers found
    - their names, kinds, incoming module, consumers and widths - must not move
    when discovery is rewritten (it now reads trunks through `layout`).
    """

    FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "cbp_layers_f7c1353.json")

    def test_every_encoder_scope_and_sharing_matches(self, spaces):
        from cda_cbp.cbp import RecurrentLayer

        with open(self.FIXTURE) as fh:
            recorded = json.load(fh)
        if not jepa_available():
            # `jepa` left gym-CDA for cda-jepa; its rows are checked when that is installed.
            recorded = {k: v for k, v in recorded.items() if not k.startswith("jepa|")}
        got = {}
        for encoder_type in encoder_types():
            for share in (False, True):
                module = build_module(spaces, encoder_type, vf_share_layers=share)
                path = {id(m): n for n, m in module.named_modules()}
                for scope in ("feedforward", "recurrent"):
                    got[f"{encoder_type}|share={share}|{scope}"] = [
                        [
                            layer.name,
                            type(layer).__name__,
                            path[
                                id(
                                    layer.lstm
                                    if isinstance(layer, RecurrentLayer)
                                    else layer.incoming
                                )
                            ],
                            [path[id(o)] for o in layer.outgoing],
                            layer.num_units,
                        ]
                        for layer in find_replaceable_layers(module, scope)
                    ]
        assert got == recorded


def _two_rank_cbp_run(rank, init_file, metrics_only, out):
    """One rank of `test_a_layer_missing_on_one_learner_keeps_the_collectives_in_step`."""
    import datetime

    import torch.distributed as dist

    dist.init_process_group(
        "gloo",
        init_method=f"file://{init_file}",
        rank=rank,
        world_size=2,
        timeout=datetime.timedelta(seconds=20),
    )
    try:
        units = 4
        mixin = CBPLearnerMixin.__new__(CBPLearnerMixin)
        mixin._cbp_config = CBPConfig(enabled=True, metrics_only=metrics_only)
        mixin._cbp_state = {"m": {"t": CBPLayerState.zeros(units)}}
        mixin._cbp_stats, mixin._cbp_activations, mixin._cbp_updates = {}, {}, 1
        mixin._cbp_collecting = True
        mixin._cbp_loss_masks = {}
        mixin._cbp_generator = torch.Generator().manual_seed(0)
        mixin._cbp_optimizer = lambda module_id: None
        mixin._cbp_log = lambda module_id, per_layer: None
        mixin._cbp_wants_rank_sample = lambda: False
        torch.manual_seed(0)
        first, act = nn.Linear(3, units), nn.Tanh()
        layer = ReplaceableLayer("t", first, [nn.Linear(units, 2)], act)
        mixin._cbp_layers = {"m": [layer]}
        if rank == 0:  # only this learner's shard held the module
            act.register_forward_hook(mixin._cbp_hook("m", layer))
            act(first(torch.randn(16, 3)))
        mixin._cbp_run()
        # Still in step: this all-reduce must pair with the other rank's, not with a CBP one.
        probe = torch.tensor([float(rank + 1)])
        dist.all_reduce(probe)
        out.put((rank, float(probe)))
    except Exception as exc:  # noqa: BLE001 - reported to the parent
        out.put((rank, repr(exc)))
    finally:
        dist.destroy_process_group()


@pytest.mark.skipif(
    not torch.distributed.is_available() or os.name == "nt",
    reason="needs torch.distributed's gloo backend",
)
@pytest.mark.parametrize("metrics_only", [False, True])
def test_a_layer_missing_on_one_learner_keeps_the_collectives_in_step(tmp_path, metrics_only):
    """Under `metrics_only` a learner that did not see a layer skipped the statistics
    all-reduce the other learner entered, so the ranks fell out of step (#38)."""
    import multiprocessing as mp

    ctx = mp.get_context("spawn")
    out = ctx.Queue()
    init_file = str(tmp_path / "pg")
    procs = [
        ctx.Process(target=_two_rank_cbp_run, args=(r, init_file, metrics_only, out))
        for r in range(2)
    ]
    for p in procs:
        p.start()
    for p in procs:
        p.join(60)
        if p.is_alive():
            p.kill()
    results = dict(out.get(timeout=5) for _ in range(2))
    assert results == {0: 3.0, 1: 3.0}
