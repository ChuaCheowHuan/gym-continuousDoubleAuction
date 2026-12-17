"""Priority 2, 3 and 5: the L0 arms, the warm start, the speed preset, the mispricing head.

No training by default. `CDA_RSI_TRAIN=1` adds one-iteration real runs: the X1 arm logging the
auxiliary loss, and the W1 arm's trainable modules starting from the cloned module."""

import json
import os

import numpy as np
import pytest

from cda_rsi.baseline import episodes, rules
from cda_rsi.evaluator import panel as panel_mod
from cda_rsi.l0 import __main__ as cli
from cda_rsi.l0 import arms, config, mispricing, speed, warmstart

TRAIN = os.environ.get("CDA_RSI_TRAIN") == "1"


def _cfg(meta, tmp_path):
    from gym_continuousDoubleAuction.train.cli import _parse_args

    return _parse_args(config.train_args(meta, 0, str(tmp_path / "log")))


def test_arms_are_the_plan_s_overrides_in_the_scored_market():
    a1 = arms.overrides("A1")
    assert a1["exogenous"] == {"enabled": True} and a1["terminal_valuation"] == "settlement"
    assert (a1["mkt_max_size"], a1["limit_size_multiple"]) == (10, 2)
    assert (a1["entropy_coeff_final"], a1["entropy_decay_iters"]) == (0.003, 400)
    assert "mkt_max_size" not in arms.overrides("long_explore")
    # The sizes and the tape an arm trains with are the evaluator's (Approvals 2 and 3).
    protocol = panel_mod.load_panel()["protocol"]["env"]
    for key in ("mkt_max_size", "limit_size_multiple", "trade_history"):
        assert a1[key] == protocol[key]
    assert "trade_history" not in arms.overrides("A0")
    assert "entropy_decay_iters" not in arms.overrides("small_orders")
    assert arms.overrides("A0") == arms.EXO
    with pytest.raises(ValueError, match="unknown arm"):
        arms.overrides("B7")
    # 1M env steps at 4 episodes of 512 steps an iteration; a checkpoint every ~100k.
    assert arms.batch_steps() == 2048
    assert arms.iterations(1_000_000) == 489 and arms.checkpoint_freq() == 49


@pytest.mark.parametrize(
    "name",
    ["A0", "small_orders", "long_explore", "trade_tape", "A1", "A2", "X1", "A3", "A5n", "D0"],
)
def test_every_arm_is_a_config_gym_cda_accepts(name, tmp_path):
    meta = config.prepare(name, str(tmp_path), steps=4096)
    cfg = _cfg(meta, tmp_path)
    assert cfg.num_iters == 2 and cfg.chkpt_freq == arms.checkpoint_freq()
    assert cfg.env_config["exogenous"]["enabled"] is True
    assert cfg.terminal_valuation == "settlement"
    if "small_orders" in meta["parts"]:
        assert cfg.mkt_max_size == 10
    assert cfg.trade_history == (16 if "trade_tape" in meta["parts"] else 0)
    if name == "A2":
        assert cfg.extensions_enabled == ["rsi_curriculum"]
        state = json.load(open(tmp_path / "A2" / config.STATE_FILE))
        kinds = sorted(m["kind"] for m in state["population"])
        assert kinds == ["market_maker", "mean_reversion", "momentum", "random"]
        w = {m["member"]: m["weight"] for m in state["opponent_mix"]}
        assert w["league"] == arms.BOTS_LEAGUE_WEIGHT and sum(w.values()) == pytest.approx(1.0)
    if name == "X1":
        assert cfg.extensions_enabled == [mispricing.NAME]
    if name == "A3":
        # Every validation market type but the 60-step replay, equally weighted, and the
        # league alone in the opponent seats.
        assert cfg.extensions_enabled == ["rsi_curriculum"]
        state = json.load(open(tmp_path / "A3" / config.STATE_FILE))
        val = [r["name"] for r in panel_mod.regimes(panel_mod.load_panel(), "validation")]
        assert [r["name"] for r in state["regimes"]] == [n for n in val if n != "exo_replay_btc"]
        assert {r["weight"] for r in state["regimes"]} == {1.0}
        assert state["opponent_mix"] == [{"member": "league", "weight": 1.0}]
        assert state["population"] == []
        for r in state["regimes"]:
            assert "step_valuation" not in r["env"]
    if name == "A5n":
        # A3's markets, and in the ones without a fundamental the position is valued against
        # the book on every step; gym-CDA must take the key in every regime.
        state = json.load(open(tmp_path / "A5n" / config.STATE_FILE))
        for r in state["regimes"]:
            exo = (r["env"].get("exogenous") or {}).get("enabled")
            assert r["env"].get("step_valuation") == (None if exo else "liquidation"), r["name"]
            from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import (
                continuousDoubleAuctionEnv,
            )

            env = continuousDoubleAuctionEnv(arms.merge(cfg.env_config, r["env"]))
            assert env.step_valuation == r["env"].get("step_valuation", "mark")


def test_the_warm_arm_refuses_a_missing_module_and_extra_parts_stack(tmp_path):
    for warm in ("W1", "A4", "A5", "D1", "D2"):
        with pytest.raises(ValueError, match="warmstart"):
            config.prepare(warm, str(tmp_path))
    meta = config.prepare("A1", str(tmp_path), extra_parts=["mispricing_aux"])
    assert meta["parts"] == ["small_orders", "long_explore", "trade_tape", "mispricing_aux"]
    cmd = config.train_command(meta, 3, "logs")
    assert cmd[cmd.index("--seed") + 1] == "3" and "--no-episode-data" in cmd
    with pytest.raises(ValueError, match="regime_mix"):
        config.prepare("A1", str(tmp_path), extra_parts=["step_charge"])


def test_the_speed_preset_parallelises_sampling_and_fits_the_timeout(tmp_path):
    p = speed.preset(cores=16, parallel_runs=3)
    assert p["num_env_runners"] == 3 and p["num_envs_per_env_runner"] == speed.ENVS_PER_RUNNER
    assert p["sample_timeout_s"] >= 600
    assert speed.preset(cores=2)["num_env_runners"] == 0
    meta = config.prepare("A1", str(tmp_path), speed=p)
    cfg = _cfg(meta, tmp_path)
    assert (cfg.num_env_runners, cfg.num_envs_per_env_runner) == (3, speed.ENVS_PER_RUNNER)


def test_profile_reports_steps_per_second_and_hot_spots():
    res = speed.profile_env(steps=32, top=5)
    assert res["steps"] == 32 and res["steps_per_s"] > 0 and len(res["top_tottime"]) == 5


def test_demonstrations_come_from_public_rules_only_in_the_arm_s_env(tmp_path):
    meta = config.prepare("A1", str(tmp_path))
    env = dict(_cfg(meta, tmp_path).env_config)
    with pytest.raises(ValueError, match="public"):
        warmstart.demonstrations(rules.spec("oracle"), env, 1, 8)
    d = warmstart.demonstrations(rules.spec("large_print", contracts=3, trigger=1.0), env, 2, 16)
    assert d["obs"].shape == (32, 233 + 3 * 16) and set(d["category"]) <= {0, 1, 5}
    # Sizes are fractions of the arm's small order ceiling: 3 contracts under mkt_max_size 10.
    from cda_rsi.baseline.public import contracts_to_size
    from cda_rsi.evaluator.play import make_env

    small = make_env(dict(episodes.exo_env(8), mkt_max_size=10, limit_size_multiple=2))
    traded = d["size"][np.isin(d["category"], warmstart.MARKET)]
    assert np.allclose(traded, contracts_to_size(small, 3))


def test_the_panel_market_maker_is_a_warm_start_rule_and_quotes_limit_orders(tmp_path):
    meta = config.prepare("A1", str(tmp_path))
    env = dict(_cfg(meta, tmp_path).env_config)
    mm = cli._panel_market_maker({})
    assert mm["kind"] == "market_maker" and mm["params"]["half_spread"] == 1
    d = warmstart.demonstrations(mm, env, 1, 24)
    lim = np.isin(d["category"], warmstart.LIMIT)
    assert lim.any() and set(d["price"][lim]) <= {0, 1}
    assert len(d["price"]) == len(d["price_offset"]) == len(d["category"])


class _TinyModule:
    """Enough of an RLModule for `clone_into`: a linear map to the action-distribution inputs."""

    def __init__(self, obs_dim):
        import gymnasium as gym
        import torch

        self.action_space = gym.spaces.Dict(
            {
                "category": gym.spaces.Discrete(9),
                "order_slot": gym.spaces.Discrete(5),
                "price": gym.spaces.Discrete(10),
                "price_offset": gym.spaces.Discrete(3),
                "size": gym.spaces.Box(0.0, 1.0, (1,), np.float32),
            }
        )
        self.net = torch.nn.Linear(obs_dim, 29)

    def parameters(self):
        return self.net.parameters()

    def train(self):
        pass

    def forward_train(self, batch):
        from ray.rllib.core.columns import Columns

        return {Columns.ACTION_DIST_INPUTS: self.net(batch[Columns.OBS])}


def test_cloning_learns_where_a_limit_order_sits():
    # A quoting rule: buy limits one level from the reference, sell limits at it.
    rng = np.random.default_rng(1)
    obs = rng.normal(size=(2000, 6)).astype(np.float32)
    buy = obs[:, 1] > 0
    cat = np.where(buy, 2, 6)
    price = np.where(buy, 1, 0)
    demos = {
        "obs": obs,
        "category": cat,
        "size": np.full(len(cat), 0.02, np.float32),
        "price": price,
        "price_offset": np.zeros(len(cat), np.int64),
    }
    import torch
    from ray.rllib.core.columns import Columns

    # The module's initial weights come from torch's global generator; seed it, or they depend on
    # whichever tests ran first (over 200 unseeded inits, 23 ended at or below 0.9, the lowest 0.843).
    torch.manual_seed(0)
    mod = _TinyModule(6)
    rep = warmstart.clone_into(mod, demos, epochs=30, lr=1e-2)

    sl = warmstart._slices(mod.action_space)
    with torch.no_grad():
        logits = mod.forward_train({Columns.OBS: torch.as_tensor(obs)})[Columns.ACTION_DIST_INPUTS]
    got = logits[:, sl["price"]].argmax(-1).numpy()
    assert (got == price).mean() > 0.9
    # Size is fitted on limit steps too, which a market-only fit would have skipped.
    assert rep["history"][-1]["size_nll"] < rep["history"][0]["size_nll"]


def test_cloning_learns_a_rule_that_depends_on_the_observation():
    rng = np.random.default_rng(0)
    obs = rng.normal(size=(2000, 6)).astype(np.float32)
    cat = np.where(obs[:, 0] > 0.5, 1, np.where(obs[:, 0] < -0.5, 5, 0))
    demos = {"obs": obs, "category": cat, "size": np.full(len(cat), 0.4, np.float32)}
    import torch

    torch.manual_seed(0)  # the initial weights, as in the test above
    rep = warmstart.clone_into(_TinyModule(6), demos, epochs=30, lr=1e-2)
    assert rep["final"]["acc"] > rep["majority_acc"] + 0.1
    assert rep["history"][-1]["size_nll"] < rep["history"][0]["size_nll"]


def test_the_mispricing_label_is_the_baseline_target_and_the_wrapper_keeps_spaces():
    from cda_rsi.evaluator.play import make_env

    env = make_env(dict(episodes.exo_env(8), num_of_agents=4))
    wrapped = mispricing.wrap(env, dict(mispricing.DEFAULTS))
    obs, infos = wrapped.reset(seed=1)
    assert wrapped.observation_spaces == env.observation_spaces
    for _ in range(4):
        exo = env.exogenous
        from cda_rsi.baseline.public import mid_of

        want = (exo.expected_settlement(env, exo.value) - mid_of(env)) / float(env.min_tick)
        assert all(infos[a][mispricing.LABEL] == pytest.approx(want) for a in obs)
        assert all(infos[a][mispricing.VALID] == 1.0 for a in obs)
        acts = {a: env.action_spaces[a].sample() for a in wrapped.agents}
        obs, _r, _t, _tr, infos = wrapped.step(acts)
    closed = make_env({"max_step": 8, "num_of_agents": 2})
    assert mispricing.label(closed) == {mispricing.LABEL: 0.0, mispricing.VALID: 0.0}


def test_the_extension_is_found_by_gym_cda_and_refuses_bad_settings():
    from gym_continuousDoubleAuction.train import extensions

    ext = extensions.load(mispricing.NAME)
    assert ext.learner_mixin is mispricing.MispricingLearner
    assert ext.module_mixin is mispricing.MispricingModule

    class Cfg:
        encoder_type = "mlp"

    mispricing.validate(dict(mispricing.DEFAULTS), Cfg())
    with pytest.raises(ValueError):
        mispricing.validate(dict(mispricing.DEFAULTS, cost=-1), Cfg())
    Cfg.encoder_type = "lstm"
    with pytest.raises(ValueError, match="stateless"):
        mispricing.validate(dict(mispricing.DEFAULTS), Cfg())


def test_command_line_lists_and_prepares(tmp_path, capsys):
    assert cli.main(["arms"]) == 0
    assert "X1" in capsys.readouterr().out
    assert cli.main(["prepare", "--arm", "A2", "--out", str(tmp_path), "--steps", "2048"]) == 0
    meta = json.load(open(tmp_path / "A2" / config.META_FILE))
    assert meta["iters"] == 1 and meta["parts"][-1] == "panel_bots"


# --------------------------------------------------------------------------- real runs


def _short(meta):
    return dict(meta, max_step=32, iters=1)


@pytest.mark.skipif(not TRAIN, reason="set CDA_RSI_TRAIN=1 to train")
def test_x1_trains_with_the_auxiliary_loss(tmp_path):
    from gym_continuousDoubleAuction.train.train import train

    meta = _short(config.prepare("X1", str(tmp_path)))
    algo, res = train(_cfg(meta, tmp_path))
    try:
        stats = res["learners"]["policy_0"]
        assert np.isfinite(stats[mispricing.LOSS_KEY]) and stats[mispricing.LOSS_KEY] > 0
        assert "rsi_mispricing_r2" in stats
    finally:
        algo.stop()


@pytest.mark.skipif(not TRAIN, reason="set CDA_RSI_TRAIN=1 to train")
def test_w1_starts_every_trainable_module_from_the_clone(tmp_path):
    import torch
    from gym_continuousDoubleAuction.train.build import build_algo
    from ray.rllib.core.rl_module.rl_module import RLModule

    out = str(tmp_path)
    assert (
        cli.main(
            ["warmstart", "--arm", "W1", "--out", out, "--params", '{"contracts": 3}']
            + ["--episodes", "2", "--episode-steps", "32", "--epochs", "2"]
        )
        == 0
    )
    clone = json.load(open(tmp_path / "W1" / "clone" / "clone.json"))
    meta = _short(config.prepare("W1", out, warm_module=clone["module"]))
    algo, _ = build_algo(_cfg(meta, tmp_path))
    try:
        want = RLModule.from_checkpoint(clone["module"]).state_dict()
        for pid in ("policy_0", "policy_1"):
            got = algo.learner_group._learner.module[pid].unwrapped().state_dict()
            assert all(torch.equal(got[k], want[k]) for k in want)
    finally:
        algo.stop()


@pytest.mark.skipif(not TRAIN, reason="set CDA_RSI_TRAIN=1 to train")
@pytest.mark.parametrize("name", ["A3", "A5n"])
def test_a3_trains_through_markets_with_and_without_a_fundamental(name, tmp_path):
    from gym_continuousDoubleAuction.train.train import train

    meta = _short(config.prepare(name, str(tmp_path)))
    algo, res = train(_cfg(meta, tmp_path))
    try:
        assert np.isfinite(res["learners"]["policy_0"]["total_loss"])
    finally:
        algo.stop()


def test_the_dial_arms_train_in_the_panel_s_training_market(tmp_path):
    # Panel version 5 (2026-12-06): the D arms' base market is the dial market, where public
    # data predicts the mispricing well enough to trade.
    market = arms.training_market()
    first_edge = next(
        r for r in panel_mod.regimes(panel_mod.load_panel(), "validation") if r["role"] == "edge"
    )
    assert market == first_edge["env"] and first_edge["name"] == "dial_settlement"
    for name in ("D0", "D1", "D2"):
        over = arms.overrides(name)
        assert over["exogenous"] == market["exogenous"]
        assert over["terminal_valuation"] == "settlement"
    assert arms.overrides("A1")["exogenous"] == {"enabled": True}  # earlier arms unchanged
    meta = config.prepare("D0", str(tmp_path), steps=4096)
    cfg = _cfg(meta, tmp_path)
    exo = cfg.env_config["exogenous"]
    assert exo["informed_traders"]["lag_steps"] == 4
    assert exo["fundamental"]["volatility_ticks"] == 2.0
    # D2 is A5's recipe: every validation market, the per-step charge, the warm start.
    assert set(arms.parts("D2")) >= {"regime_mix", "step_charge", "warm_start", "dial_market"}


# --- the anchor (D3, 2026-12-06) ----------------------------------------------------------


def test_d3_anchors_ppo_to_the_clone_it_starts_from(tmp_path):
    from cda_rsi.l0 import anchor

    warm = tmp_path / "clone" / "module"
    warm.mkdir(parents=True)
    for name, coeff in (("D3", arms.ANCHOR_COEFF), ("D3s", arms.ANCHOR_STRONG_COEFF)):
        meta = config.prepare(name, str(tmp_path), steps=4096, warm_module=str(warm))
        over = meta["overrides"]
        assert anchor.NAME in over["extensions_enabled"]
        assert over["extension_settings"][anchor.NAME] == {
            "module": str(warm),
            "coeff": coeff,
            "edge_only": False,
        }
        # The anchor and the warm start name the same module.
        assert set(over["init_weights_from"].values()) == {str(warm)}
        # `gentle` comes after `long_explore`, so its schedule wins.
        assert (over["lr"], over["entropy_coeff"]) == (2e-5, 0.003)
        assert (over["entropy_coeff_final"], over["entropy_decay_iters"]) == (0.001, 100)
    with pytest.raises(ValueError, match="warmstart"):
        config.prepare("D3", str(tmp_path))
    with pytest.raises(ValueError, match="anchor"):
        config.prepare("A1", str(tmp_path), extra_parts=["anchor"])
    with pytest.raises(ValueError, match="only one"):
        config.prepare("D3", str(tmp_path), warm_module=str(warm), extra_parts=["anchor_strong"])


def test_the_anchor_validates_its_settings(tmp_path):
    from types import SimpleNamespace

    from cda_rsi.l0 import anchor

    cfg = SimpleNamespace(encoder_type="mlp")
    ok = {"module": str(tmp_path), "coeff": 0.2, "edge_only": False}
    anchor.validate(ok, cfg)
    anchor.validate(dict(ok, edge_only=True), cfg)
    with pytest.raises(ValueError, match="directory"):
        anchor.validate(dict(ok, module=""), cfg)
    with pytest.raises(ValueError, match="coeff"):
        anchor.validate(dict(ok, coeff=-1.0), cfg)
    with pytest.raises(ValueError, match="edge_only"):
        anchor.validate(dict(ok, edge_only="yes"), cfg)
    with pytest.raises(ValueError, match="stateless"):
        anchor.validate(ok, SimpleNamespace(encoder_type="lstm"))


def test_the_anchor_kl_is_zero_at_the_clone_and_grows_away_from_it():
    import torch
    from ray.rllib.core.columns import Columns
    from ray.rllib.core.distribution.torch.torch_distribution import TorchCategorical

    from cda_rsi.l0 import anchor

    logits = torch.tensor([[2.0, 0.0, -1.0], [0.0, 0.5, 0.0]])

    class Mod:
        def __init__(self, out):
            self.out = out

        def get_train_action_dist_cls(self):
            return TorchCategorical

        def forward_train(self, batch):
            return {Columns.ACTION_DIST_INPUTS: self.out}

    ref = Mod(logits)
    same, _ = anchor.anchor_kl(ref, ref, {}, {Columns.ACTION_DIST_INPUTS: logits})
    assert float(same) == pytest.approx(0.0, abs=1e-7)
    moved = logits + torch.tensor([[-2.0, 0.0, 2.0], [0.0, 0.0, 0.0]])
    kl, rows = anchor.anchor_kl(ref, ref, {}, {Columns.ACTION_DIST_INPUTS: moved})
    assert float(kl) > 0.3 and float(rows[1]) == pytest.approx(0.0, abs=1e-7)
    # Only the rows PPO trains on count.
    masked, _ = anchor.anchor_kl(
        ref, ref, {Columns.LOSS_MASK: torch.tensor([0.0, 1.0])}, {Columns.ACTION_DIST_INPUTS: moved}
    )
    assert float(masked) == pytest.approx(0.0, abs=1e-7)
    # D4: only the rows of markets with a fundamental count.
    edge, _ = anchor.anchor_kl(
        ref, ref, {anchor.EDGE: torch.tensor([0.0, 1.0])}, {Columns.ACTION_DIST_INPUTS: moved}
    )
    assert float(edge) == pytest.approx(0.0, abs=1e-7)
    first, _ = anchor.anchor_kl(
        ref, ref, {anchor.EDGE: torch.tensor([1.0, 0.0])}, {Columns.ACTION_DIST_INPUTS: moved}
    )
    assert float(first) == pytest.approx(float(rows[0]))


def test_d4_anchors_only_in_the_markets_with_information(tmp_path):
    from cda_rsi.l0 import anchor

    warm = tmp_path / "clone" / "module"
    warm.mkdir(parents=True)
    over = config.prepare("D4", str(tmp_path), steps=4096, warm_module=str(warm))["overrides"]
    assert over["extension_settings"][anchor.NAME] == {
        "module": str(warm),
        "coeff": arms.ANCHOR_COEFF,
        "edge_only": True,
    }
    # The markets are told apart by the curriculum wrapper, which regime_mix enables.
    assert "rsi_curriculum" in over["extensions_enabled"]
    assert set(arms.parts("D4")) - set(arms.parts("D3")) == {"anchor_edge"}
    with pytest.raises(ValueError, match="regime_mix"):
        config.prepare("D1", str(tmp_path), warm_module=str(warm), extra_parts=["anchor_edge"])
    with pytest.raises(ValueError, match="only one"):
        config.prepare("D4", str(tmp_path), warm_module=str(warm), extra_parts=["anchor"])


# --- flattening before the end (D5, 2026-12-06) -------------------------------------------


def test_d5_charges_inventory_near_the_end_of_the_no_information_markets(tmp_path):
    from cda_rsi.l0 import flatten

    warm = tmp_path / "clone" / "module"
    warm.mkdir(parents=True)
    over = config.prepare("D5", str(tmp_path), steps=4096, warm_module=str(warm))["overrides"]
    assert over["extension_settings"][flatten.NAME] == flatten.DEFAULTS
    assert over["extension_settings"]["rsi_anchor"]["edge_only"] is True
    assert set(arms.parts("D5")) - set(arms.parts("D4")) == {"flatten"}
    with pytest.raises(ValueError, match="regime_mix"):
        config.prepare("D1", str(tmp_path), warm_module=str(warm), extra_parts=["flatten"])
    flatten.validate(dict(flatten.DEFAULTS), None)
    with pytest.raises(ValueError, match="coeff"):
        flatten.validate(dict(flatten.DEFAULTS, coeff=-0.1), None)
    with pytest.raises(ValueError, match="window"):
        flatten.validate(dict(flatten.DEFAULTS, window=0), None)


def _flatten_twins(exogenous: bool, window: int, coeff: float = 0.5, steps: int = 32):
    """The same seeded episode with and without the wrapper; per step, reward difference and
    the charge the wrapper reports."""
    from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv,
    )

    from cda_rsi.evaluator.baselines import mid_of
    from cda_rsi.l0 import flatten

    cfg = {
        "num_of_agents": 4,
        "max_step": steps,
        "episode_length_mode": "fixed",
        "init_cash": 1000000,
        "tick_size": 1,
        "initial_price_min": 50,
        "initial_price_max": 100,
        "exogenous": {"enabled": exogenous},
        "terminal_valuation": "settlement" if exogenous else "liquidation",
        "is_render": False,
    }
    plain = continuousDoubleAuctionEnv(dict(cfg))
    wrapped = flatten.wrap(
        continuousDoubleAuctionEnv(dict(cfg)), {"coeff": coeff, "window": window}
    )
    plain.reset(seed=11)
    wrapped.reset(seed=11)
    space = plain.action_spaces["agent_0"]
    space.seed(3)
    rows = []
    for t in range(1, steps + 1):
        acts = {a: space.sample() for a in plain.agents}
        # The charge is on the position after the step, before any end-of-episode liquidation.
        _o, r0, term, _tr, _i = plain.step(acts)
        _o, r1, _t1, _tr1, infos = wrapped.step(acts)
        pos = [abs(float(tr.acc.net_position)) for tr in wrapped.env.traders]
        expect = [
            coeff * p * mid_of(wrapped.env) / float(tr.acc.init_nav)
            for p, tr in zip(pos, wrapped.env.traders)
        ]
        rows.append((t, {a: r0[a] - r1[a] for a in r1}, infos, expect))
        if term["__all__"]:
            break
    return rows


def test_the_flatten_charge_is_the_inventory_on_the_last_steps_only():
    from cda_rsi.l0 import flatten

    rows = _flatten_twins(exogenous=False, window=8)
    charged = 0
    for t, diff, infos, expect in rows:
        if t <= 32 - 8:
            assert all(d == pytest.approx(0.0, abs=1e-12) for d in diff.values())
            assert all(flatten.CHARGE not in (i or {}) for i in infos.values())
        else:
            for k, a in enumerate(sorted(diff)):
                assert diff[a] == pytest.approx(infos[a][flatten.CHARGE], abs=1e-12)
                if t < 32:  # coeff x |position| x mid / starting NAV
                    assert infos[a][flatten.CHARGE] == pytest.approx(expect[k], rel=1e-9)
            charged += sum(1 for d in diff.values() if d > 0)
    assert charged > 0  # random play leaves inventory to charge
    # A market with a hidden fundamental is never charged.
    for _t, diff, _infos, _e in _flatten_twins(exogenous=True, window=32):
        assert all(d == pytest.approx(0.0, abs=1e-12) for d in diff.values())


# --- D6: RL only, a book-only self-supervised head (2026-12-07) ----------------------------


def test_d6_is_ppo_from_scratch_with_d5_s_markets_and_the_book_head(tmp_path):
    from cda_rsi.l0 import selfsup

    d6 = config.prepare("D6", str(tmp_path), steps=4096)
    over = d6["overrides"]
    # No predictor anywhere: no warm start, no anchor, no mispricing label.
    assert "init_weights_from" not in over
    assert set(over["extensions_enabled"]) == {"rsi_curriculum", "rsi_flatten", selfsup.NAME}
    assert over["extension_settings"][selfsup.NAME] == selfsup.DEFAULTS
    assert set(arms.parts("D5")) - set(arms.parts("D6")) == {"warm_start", "anchor_edge", "gentle"}
    assert set(arms.parts("D6")) - set(arms.parts("D6-noaux")) == {"book_aux"}
    noaux = config.prepare("D6-noaux", str(tmp_path), steps=4096)["overrides"]
    assert selfsup.NAME not in noaux["extensions_enabled"]
    # Apart from the head, the twins are the same run.
    strip = {"extensions_enabled", "extension_settings"}
    assert {k: v for k, v in over.items() if k not in strip} == {
        k: v for k, v in noaux.items() if k not in strip
    }
    for meta in (d6, config.prepare("D6-noaux", str(tmp_path), steps=4096)):
        cfg = _cfg(meta, tmp_path)
        assert cfg.trade_history == 16 and cfg.lr == 5e-5
    # The wrapper must see the market the curriculum picked: it wraps the curriculum wrapper,
    # and gym-CDA applies wrappers in name order.
    assert sorted(["rsi_curriculum", selfsup.NAME]) == ["rsi_curriculum", selfsup.NAME]


def test_the_book_head_validates_its_settings():
    from cda_rsi.l0 import selfsup

    class Cfg:
        encoder_type = "mlp"

    selfsup.validate(dict(selfsup.DEFAULTS), Cfg())
    assert selfsup.target_names(selfsup.DEFAULTS) == ["mid4", "mid16", "flow4"]
    selfsup.validate(dict(selfsup.DEFAULTS, flow_horizons=[]), Cfg())
    for bad, match in [
        ({"cost": -1}, "cost"),
        ({"mid_horizons": [0]}, "mid_horizons"),
        ({"mid_horizons": [2.5]}, "mid_horizons"),
        ({"flow_horizons": [4, 4]}, "repeats"),
        ({"mid_horizons": 4}, "list"),
        ({"mid_horizons": [], "flow_horizons": []}, "both"),
        ({"clip_flow": 0}, "clip_flow"),
    ]:
        with pytest.raises(ValueError, match=match):
            selfsup.validate(dict(selfsup.DEFAULTS, **bad), Cfg())
    Cfg.encoder_type = "lstm"
    with pytest.raises(ValueError, match="stateless"):
        selfsup.validate(dict(selfsup.DEFAULTS), Cfg())
    from gym_continuousDoubleAuction.train import extensions

    ext = extensions.load(selfsup.NAME)
    assert ext.module_mixin is selfsup.SelfSupModule and ext.env_wrapper is selfsup.wrap


def test_the_book_head_targets_are_future_mid_moves_and_flow_sums():
    from cda_rsi.l0 import selfsup

    mids = [100, 101, 103, 102, 110, 110]
    flows = [0, 5, -2, 7, 1, 3]
    tgt, ok = selfsup.targets(mids, flows, [1, 2], [2])
    # Row t: mid[t+h] - mid[t]; flow printed after observation t, through t+h.
    assert tgt[:, 0].tolist()[:5] == [1, 2, -1, 8, 0]
    assert tgt[:, 1].tolist()[:4] == [3, 1, 7, 8]
    assert tgt[:, 2].tolist()[:4] == [3, 5, 8, 4]
    # A row whose horizon runs past the fragment has no target.
    assert ok.tolist() == [1, 1, 1, 1, 0, 0]
    assert tgt[4:].tolist() == [[0, 0, 0], [0, 0, 0]]
    # A missing info (NaN) invalidates every target that reads it, and only those.
    _, ok = selfsup.targets([100, np.nan, 102, 103], [0, 1, 1, 1], [1], [])
    assert ok.tolist() == [0, 0, 1, 0]
    _, ok = selfsup.targets([1, 1, 1, 1, 1], [0, 1, np.nan, 1, 1], [], [1])
    assert ok.tolist() == [1, 0, 1, 1, 0]
    # Clipping, and a fragment shorter than the horizon.
    tgt, _ = selfsup.targets([0, 50], [0, -900], [1], [1], clip_ticks=20, clip_flow=500)
    assert tgt[0].tolist() == [20, -500]
    assert selfsup.targets([1, 2], [0, 0], [16], [])[1].tolist() == [0, 0]


def test_the_book_head_reads_only_the_book_and_the_tape():
    """The wrapper's mid is the book's mid in ticks, its flow the signed prints on the public
    tape since the last observation; spaces and rewards pass through unchanged."""
    from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv,
    )

    from cda_rsi.evaluator.baselines import mid_of
    from cda_rsi.l0 import selfsup

    cfg = {
        "num_of_agents": 4,
        "max_step": 24,
        "episode_length_mode": "fixed",
        "init_cash": 1000000,
        "tick_size": 1,
        "exogenous": {"enabled": True},
        "terminal_valuation": "settlement",
        "is_render": False,
    }
    plain = continuousDoubleAuctionEnv(dict(cfg))
    env = selfsup.wrap(continuousDoubleAuctionEnv(dict(cfg)), dict(selfsup.DEFAULTS))
    assert env.observation_spaces == plain.observation_spaces
    o0, _ = plain.reset(seed=5)
    o1, infos = env.reset(seed=5)
    assert all(np.array_equal(o0[a], o1[a]) for a in o0)
    assert all(infos[a][selfsup.FLOW] == 0.0 for a in o1)
    space = plain.action_spaces["agent_0"]
    space.seed(2)
    printed = 0.0
    for _ in range(24):
        acts = {a: space.sample() for a in plain.agents}
        before = len(env.env.LOB.tape)
        _o, r0, term, _t, _i = plain.step(acts)
        _o, r1, _t1, _t2, infos = env.step(acts)
        assert r0 == r1
        new = list(env.env.LOB.tape)[before:]
        want = sum(
            (1 if (e.get("init_party") or {}).get("side") == "bid" else -1) * float(e["quantity"])
            for e in new
        )
        for a in infos:
            assert infos[a][selfsup.FLOW] == pytest.approx(want)
            assert infos[a][selfsup.MID] == pytest.approx(mid_of(env.env) / env.env.min_tick)
        printed += abs(want)
        if term["__all__"]:
            break
    assert printed > 0  # random play prints, so the flow was exercised


def test_the_book_head_loss_is_one_minus_r2_over_valid_unmasked_rows():
    import torch

    from cda_rsi.l0 import selfsup

    g = torch.Generator().manual_seed(0)
    target = torch.randn(64, 3, generator=g) * torch.tensor([1.0, 4.0, 100.0])
    valid = torch.ones(64)
    valid[-8:] = 0
    mask = torch.ones(64, dtype=torch.bool)
    mask[:8] = False
    names = ["mid4", "mid16", "flow4"]
    # Perfect on the counted rows (garbage elsewhere): zero loss, R² 1.
    pred = target.clone()
    pred[:8] += 1e3
    pred[-8:] -= 1e3
    term, stats = selfsup.selfsup_loss(pred, target, valid, mask, names)
    assert float(term) == pytest.approx(0.0, abs=1e-6)
    assert float(stats["rsi_selfsup_r2_flow4"]) == pytest.approx(1.0)
    assert float(stats[selfsup.ROWS_KEY]) == pytest.approx(48 / 56)
    # Predicting each counted mean gives R² 0 on every target, whatever its scale.
    rows = (valid * mask.float()).bool()
    pred = target[rows].mean(0).expand(64, 3).clone()
    term, stats = selfsup.selfsup_loss(pred, target, valid, mask, names)
    assert float(term) == pytest.approx(1.0, rel=1e-5)
    for n in names:
        assert float(stats[f"rsi_selfsup_r2_{n}"]) == pytest.approx(0.0, abs=1e-5)
    pred.requires_grad_(True)
    selfsup.selfsup_loss(pred, target, valid, mask, names)[0].backward()
    assert pred.grad[~rows].abs().sum() == 0


@pytest.mark.skipif(not TRAIN, reason="set CDA_RSI_TRAIN=1 to train")
def test_d6_trains_with_the_book_head(tmp_path):
    from gym_continuousDoubleAuction.train.train import train

    from cda_rsi.l0 import selfsup

    meta = _short(config.prepare("D6", str(tmp_path)))
    algo, res = train(_cfg(meta, tmp_path))
    try:
        stats = res["learners"]["policy_0"]
        assert np.isfinite(stats[selfsup.LOSS_KEY]) and stats[selfsup.LOSS_KEY] > 0
        assert 0.3 < stats[selfsup.ROWS_KEY] <= 1.0
        for n in ("mid4", "mid16", "flow4"):
            assert np.isfinite(stats[f"rsi_selfsup_r2_{n}"])
    finally:
        algo.stop()


# --- D7: the market-activity input, and its stay-flat fallback (2026-12-07) ----------------


def _tape_obs(ages, prints=16, private=None, width=None):
    """An observation whose recent-trade block holds one print per age in `ages` (newest first)."""
    from cda_rsi.l0 import activity

    private = private or activity.private_dim()
    width = width or (233 + 3 * prints)
    obs = np.zeros(width, dtype=np.float32)
    end = width - private
    for slot, age in enumerate(ages):
        obs[end - 3 * prints + 3 * slot : end - 3 * prints + 3 * slot + 3] = [
            0.3,
            0.1,
            np.log1p(age),
        ]
    return obs


def test_d7_is_d6_with_the_activity_input_and_d7q_adds_the_quiet_charge(tmp_path):
    from cda_rsi.l0 import activity, quiet

    for name in ("D7", "D7q"):
        over = config.prepare(name, str(tmp_path), steps=4096)["overrides"]
        assert over["extension_settings"][activity.NAME] == activity.DEFAULTS
        assert "init_weights_from" not in over and "rsi_anchor" not in over["extensions_enabled"]
    assert set(arms.parts("D7")) - set(arms.parts("D6")) == {"activity"}
    assert set(arms.parts("D7q")) - set(arms.parts("D7")) == {"quiet"}
    assert (
        quiet.NAME
        in config.prepare("D7q", str(tmp_path), steps=4096)["overrides"]["extension_settings"]
    )
    from types import SimpleNamespace

    cfg = SimpleNamespace(encoder_type="mlp", env_config={"trade_history": 16})
    activity.validate(dict(activity.DEFAULTS), cfg)
    quiet.validate(dict(quiet.DEFAULTS), cfg)
    with pytest.raises(ValueError, match="trade_history"):
        activity.validate(dict(activity.DEFAULTS, prints=8), cfg)
    with pytest.raises(ValueError, match="window"):
        activity.validate(dict(activity.DEFAULTS, window=0), cfg)
    with pytest.raises(ValueError, match="min_rate"):
        quiet.validate(dict(quiet.DEFAULTS, min_rate=-1), cfg)


def test_the_activity_reading_is_prints_per_step_from_the_tape():
    from cda_rsi.l0 import activity

    # Sixteen prints within 7 steps: the block covers 8 steps, 2 prints a step.
    busy = _tape_obs([0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7])
    assert activity.rate(busy) == pytest.approx(2.0)
    # Four prints in the last 32 steps and empty slots: 4 / 32.
    quiet_ = _tape_obs([1, 5, 20, 31])
    assert activity.rate(quiet_) == pytest.approx(4 / 32)
    # Prints older than the window do not count; an empty tape reads 0.
    assert activity.rate(_tape_obs([40, 50])) == 0.0
    assert activity.rate(_tape_obs([])) == 0.0
    f = activity.features(np.stack([busy, quiet_]), 16, 32, activity.private_dim())
    assert f.shape == (2, activity.K)
    assert f[0, 1] == pytest.approx(1.0) and f[1, 1] == pytest.approx(2 / 16)  # age < 8
    assert f[1, 2] == pytest.approx(4 / 16)  # filled slots


def test_the_quiet_charge_follows_each_agent_s_own_tape():
    """`rsi_quiet` charges coeff x |position| x mid / starting NAV where the agent's own
    observation reads under `min_rate` prints a step, and nothing where it reads busy."""
    from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv,
    )

    from cda_rsi.evaluator.baselines import mid_of
    from cda_rsi.l0 import activity, quiet

    cfg = {
        "num_of_agents": 4,
        "max_step": 24,
        "episode_length_mode": "fixed",
        "init_cash": 1000000,
        "tick_size": 1,
        "initial_price_min": 50,
        "initial_price_max": 100,
        "exogenous": {"enabled": False},
        "terminal_valuation": "liquidation",
        "trade_history": 16,
        "is_render": False,
    }
    plain = continuousDoubleAuctionEnv(dict(cfg))
    wrapped = quiet.wrap(continuousDoubleAuctionEnv(dict(cfg)), dict(quiet.DEFAULTS, coeff=0.5))
    plain.reset(seed=5)
    wrapped.reset(seed=5)
    space = plain.action_spaces["agent_0"]
    space.seed(2)
    seen_quiet = seen_charge = 0
    for _ in range(23):
        acts = {a: space.sample() for a in plain.agents}
        _o, r0, *_ = plain.step(acts)
        obs, r1, _t, _tr, infos = wrapped.step(acts)
        for k, a in enumerate(wrapped.possible_agents):
            if a not in obs:
                continue
            acc = wrapped.env.traders[k].acc
            if activity.rate(obs[a]) < quiet.DEFAULTS["min_rate"]:
                seen_quiet += 1
                want = (
                    0.5 * abs(float(acc.net_position)) * mid_of(wrapped.env) / float(acc.init_nav)
                )
            else:
                want = 0.0
            seen_charge += want > 0
            assert r0[a] - r1[a] == pytest.approx(want, abs=1e-12)
    assert seen_quiet and seen_charge


def test_d7_trains_and_its_module_reads_the_tape(tmp_path):
    """One iteration: the activity maps are in the inference module, start at zero, and the
    checkpoint reloads with them (the evaluator loads it the same way)."""
    if not os.environ.get("CDA_RSI_TRAIN"):
        pytest.skip("set CDA_RSI_TRAIN=1 for the training runs")
    meta = config.prepare("D7", str(tmp_path), steps=2048)
    assert config.train(meta, [0], str(tmp_path), 1) == [0]
    from gym_continuousDoubleAuction.train.probe.features import load_module

    chk = sorted((tmp_path / "D7" / "seed0" / "chkpt").iterdir())[-1]
    m = load_module(str(chk), "policy_0")
    assert hasattr(m, "rsi_activity_pi") and hasattr(m, "rsi_activity_vf")


# --- D8: the predictor's order-flow features, with a 16-step memory in the module (2026-12-08) -


def test_d8_is_d6_noaux_with_the_flow_input(tmp_path):
    from types import SimpleNamespace

    from cda_rsi.l0 import flow

    over = config.prepare("D8", str(tmp_path), steps=4096)["overrides"]
    assert over["extension_settings"][flow.NAME] == flow.DEFAULTS
    assert flow.NAME in over["extensions_enabled"]
    assert "init_weights_from" not in over and "rsi_anchor" not in over["extensions_enabled"]
    assert set(arms.parts("D8")) - set(arms.parts("D6-noaux")) == {"flow"}
    assert set(arms.parts("D6-noaux")) - set(arms.parts("D8")) == set()

    cfg = SimpleNamespace(encoder_type="mlp", env_config={"n_hist": 4, "book_mode": "grid"})
    flow.validate(dict(flow.DEFAULTS), cfg)
    with pytest.raises(ValueError, match="n_hist"):
        flow.validate(dict(flow.DEFAULTS, frames=3), cfg)
    with pytest.raises(ValueError, match="window"):
        flow.validate(dict(flow.DEFAULTS, window=2), cfg)
    with pytest.raises(ValueError, match="grid"):
        flow.validate(
            dict(flow.DEFAULTS),
            SimpleNamespace(encoder_type="mlp", env_config={"book_mode": "levels"}),
        )
    with pytest.raises(ValueError, match="mlp"):
        flow.validate(dict(flow.DEFAULTS), SimpleNamespace(encoder_type="lstm", env_config={}))


def test_d9_seats_the_panel_s_bots_only_in_the_no_information_markets(tmp_path):
    meta = config.prepare("D9", str(tmp_path), steps=4096)
    assert set(arms.parts("D9")) - set(arms.parts("D6-noaux")) == {"bots_no_info"}
    assert set(arms.parts("D6-noaux")) - set(arms.parts("D9")) == set()
    over = meta["overrides"]
    noaux = config.prepare("D6-noaux", str(tmp_path / "noaux"), steps=4096)["overrides"]
    # The same run apart from the state file it points at.
    strip = {"extension_settings"}
    assert {k: v for k, v in over.items() if k not in strip} == {
        k: v for k, v in noaux.items() if k not in strip
    }
    with open(over["extension_settings"]["rsi_curriculum"]["state_file"]) as fh:
        st = json.load(fh)
    bots = [o["name"] for o in panel_mod.opponent_specs(panel_mod.load_panel(), "validation")]
    assert sorted(m["name"] for m in st["population"]) == sorted(bots)
    assert st["opponent_mix"] == [{"member": "league", "weight": 1.0}]
    fundamental = {
        r["name"]: bool((r["env"].get("exogenous") or {}).get("enabled")) for r in st["regimes"]
    }
    assert set(fundamental.values()) == {True, False}
    for reg in st["regimes"]:
        if fundamental[reg["name"]]:
            assert "opponent_mix" not in reg
        else:
            mix = {e["member"]: e["weight"] for e in reg["opponent_mix"]}
            assert mix.pop("league") == pytest.approx(arms.BOTS_LEAGUE_WEIGHT)
            assert set(mix) == set(bots)
            assert sum(mix.values()) == pytest.approx(1.0 - arms.BOTS_LEAGUE_WEIGHT)
    # It needs the markets regime_mix adds, and panel_bots would seat the bots everywhere.
    with pytest.raises(ValueError, match="bots_no_info"):
        config.prepare("D0", str(tmp_path / "x"), steps=4096, extra_parts=["bots_no_info"])
    with pytest.raises(ValueError, match="bots_no_info"):
        config.prepare("D9", str(tmp_path / "y"), steps=4096, extra_parts=["panel_bots"])


def test_d10_is_d9_with_a_stronger_end_charge(tmp_path):
    from cda_rsi.l0 import flatten

    assert set(arms.parts("D10")) - set(arms.parts("D9")) == {"flatten_strong"}
    assert set(arms.parts("D9")) - set(arms.parts("D10")) == set()
    over = config.prepare("D10", str(tmp_path / "d10"), steps=4096)["overrides"]
    d9 = config.prepare("D9", str(tmp_path / "d9"), steps=4096)["overrides"]
    assert over["extension_settings"][flatten.NAME] == {"coeff": 0.2, "window": 128}
    assert d9["extension_settings"][flatten.NAME] == flatten.DEFAULTS
    flatten.validate(over["extension_settings"][flatten.NAME], None)
    # Apart from the charge (and the state file's path), the same run.
    strip = {"extension_settings"}
    assert {k: v for k, v in over.items() if k not in strip} == {
        k: v for k, v in d9.items() if k not in strip
    }
    with pytest.raises(ValueError, match="flatten_strong"):
        config.prepare("D0", str(tmp_path / "x"), steps=4096, extra_parts=["flatten_strong"])


def _dial_episode(steps=80, seed=3):
    """A passive seat's observations and the predictor's public features, step by step, in the
    dial market against random seats."""
    import copy

    from cda_rsi.evaluator.baselines import PublicView
    from cda_rsi.evaluator.opponents import PASS, action
    from cda_rsi.evaluator.play import make_env

    p = panel_mod.load_panel()
    cfg = arms.merge(copy.deepcopy(p["protocol"]["env"]), arms.training_market(p))
    cfg.update(max_step=steps + 8, num_of_agents=4)
    env = make_env(cfg)
    obs, _ = env.reset(seed=seed)
    me = env.possible_agents[0]
    view = PublicView()
    view.reset()
    view.observe(env, 0)
    observations, public = [obs[me]], [dict(view.last["features"])]
    space = env.action_spaces[me]
    space.seed(seed)
    for _ in range(steps):
        acts = {a: space.sample() for a in env.agents}
        acts[me] = action(PASS)
        obs, *_ = env.step(acts)
        view.observe(env, 0)
        observations.append(obs[me])
        public.append(dict(view.last["features"]))
    return np.array(observations), public, float(env.limit_max_size)


def test_the_flow_features_are_the_predictor_s_from_the_observation_alone():
    """Read only from the seat's own observations and the module's memory, the flows equal the
    evaluator's `PublicView` flows (which read the tape) and the imbalances and mid move track
    its readings. A passive seat, so the seat's own prints (which `PublicView` leaves out and
    the observation counts) never occur."""
    from cda_rsi.l0 import flow

    observations, public, scale = _dial_episode()
    feats = flow.features_numpy(observations)
    assert feats.shape == (len(observations), flow.K)

    def contracts(x):
        return np.sign(x) * np.expm1(np.abs(x)) * scale

    for name in ("flow_1", "flow_4", "flow_16", "flow_cum"):
        mine = contracts(feats[:, flow.NAMES.index(name)])
        theirs = np.array([f[name] for f in public])
        assert np.abs(theirs).max() > 0, name
        np.testing.assert_allclose(mine, theirs, atol=1e-2, err_msg=name)
    # 16-step flow is not 4-step flow: the memory reaches past the observation's 4 frames.
    assert not np.allclose(
        feats[:, flow.NAMES.index("flow_16")], feats[:, flow.NAMES.index("flow_4")]
    )
    for name, key in (
        ("touch_imbalance", "touch_imbalance"),
        ("depth_imbalance", "depth_imbalance"),
        ("mid_move", "mid_move_ticks"),
    ):
        theirs = np.array([f[key] for f in public])
        assert np.corrcoef(feats[:, flow.NAMES.index(name)], theirs)[0, 1] > 0.98, name


def test_the_flow_memory_carries_across_calls_and_starts_fresh():
    """One call over a sequence equals one call per step with the state carried, as RLlib runs
    it in training and in the env runners; a zero state is a fresh episode."""
    import torch

    from cda_rsi.l0 import flow

    observations, _public, _scale = _dial_episode(steps=40)
    lay, w = flow.layout(), flow.DEFAULTS["window"]
    obs = torch.as_tensor(observations, dtype=torch.float32)[None]
    zero = torch.zeros(1, flow.state_dim(w))
    whole, end = flow.sequence(obs, zero, w, 4, lay)
    state, steps = zero, []
    for t in range(obs.shape[1]):
        f, state = flow.step(obs[:, t], state, w, 4, lay)
        steps.append(f)
    torch.testing.assert_close(whole[0], torch.stack(steps, 1)[0])
    torch.testing.assert_close(end, state)
    # Split in two with the state carried: the same features.
    first, mid_state = flow.sequence(obs[:, :17], zero, w, 4, lay)
    second, _ = flow.sequence(obs[:, 17:], mid_state, w, 4, lay)
    torch.testing.assert_close(torch.cat([first, second], 1), whole)
    # A fresh state forgets: the mid move restarts from 0 and the running total from this step.
    again, _ = flow.sequence(obs[:, 17:], zero, w, 4, lay)
    assert again[0, 0, flow.NAMES.index("mid_move")] == 0.0
    assert not torch.allclose(again, second)


def test_d8_trains_with_its_memory_and_the_evaluator_plays_it(tmp_path):
    """One iteration: the module is stateful, its maps are in the inference module and moved,
    and the evaluator's `Module` seat plays a whole episode with it, carrying its state."""
    if not os.environ.get("CDA_RSI_TRAIN"):
        pytest.skip("set CDA_RSI_TRAIN=1 for the training runs")
    import copy

    from gym_continuousDoubleAuction.train.probe.features import load_module

    from cda_rsi.evaluator import opponents
    from cda_rsi.evaluator.play import play_episode
    from cda_rsi.l0 import flow

    meta = config.prepare("D8", str(tmp_path), steps=2048)
    assert config.train(meta, [0], str(tmp_path), 1) == [0]
    chk = sorted((tmp_path / "D8" / "seed0" / "chkpt").iterdir())[-1]
    m = load_module(str(chk), "policy_0")
    assert m.is_stateful()
    assert set(m.get_initial_state()) == {flow.ACTOR, flow.CRITIC}
    assert hasattr(m, "rsi_flow_pi") and hasattr(m, "rsi_flow_vf")
    assert float(m.rsi_flow_pi.weight.abs().sum()) > 0
    env = copy.deepcopy(panel_mod.load_panel()["protocol"]["env"])
    env["max_step"] = 12
    result = play_episode(env, [opponents.Module(m), opponents.Random()], seed=1)
    assert result["seats"][0]["steps"] == 12
