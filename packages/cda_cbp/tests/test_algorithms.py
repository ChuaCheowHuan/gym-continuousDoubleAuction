"""CBP under gym-CDA's `algorithm` menu (gym-CDA docs/32): APPO and IMPALA as well as PPO.

CBP acts on the optimiser step and the trunk's layers, not on an algorithm's loss, so it
declares every actor-critic entry; SAC is listed in `NOT_DECLARED`. These run one real iteration under each V-trace algorithm and
check what `test_wiring` checks under PPO: the Learner is composed, only the trainable modules'
four layers are attached (APPO's target-network copies are not), and units are replaced.
"""

import pytest
from conftest import TEST_CFG, cbp

from gym_continuousDoubleAuction.train import extensions
from gym_continuousDoubleAuction.train.train import TrainConfig, build_config

import cda_cbp
from cda_cbp.learner import CBPLearnerMixin

MENU = "algorithms" in extensions.Extension.__dataclass_fields__
requires_menu = pytest.mark.skipif(not MENU, reason="gym-CDA before 2.4 has no algorithm menu")

FIRING_CFG = cbp(replacement_rate=0.05, maturity_threshold=1, metrics_every_n_updates=1)


@requires_menu
def test_cbp_declares_every_menu_entry():
    from gym_continuousDoubleAuction.train.algorithms import ALGORITHMS

    # Every entry is either declared or listed, with a reason, as not declared.
    declared = set(cda_cbp.EXTENSION.algorithms)
    assert declared.isdisjoint(cda_cbp.NOT_DECLARED)
    assert declared | (set(cda_cbp.NOT_DECLARED) & set(ALGORITHMS)) == set(ALGORITHMS)


@requires_menu
@pytest.mark.parametrize("name", ["appo", "impala"])
def test_cbp_replaces_units_inside_a_real_update(ray_session, name):
    algo = build_config(TrainConfig(**TEST_CFG, algorithm=name, **FIRING_CFG))[0].build_algo()
    try:
        algo.train()
        learner = algo.learner_group._learner
        assert isinstance(learner, CBPLearnerMixin)
        assert set(learner._cbp_layers) == {"policy_0", "policy_1"}
        for layers in learner._cbp_layers.values():
            assert len(layers) == 4
        total = sum(
            s.replacements for layers in learner._cbp_state.values() for s in layers.values()
        )
        assert total > 0
    finally:
        algo.stop()


@requires_menu
def test_gym_cda_refuses_cbp_under_an_entry_it_does_not_declare():
    from gym_continuousDoubleAuction.train.algorithms import ALGORITHMS

    for name in set(cda_cbp.NOT_DECLARED) & set(ALGORITHMS):
        with pytest.raises(ValueError, match="works under algorithm"):
            TrainConfig(**TEST_CFG, algorithm=name, **cbp())
