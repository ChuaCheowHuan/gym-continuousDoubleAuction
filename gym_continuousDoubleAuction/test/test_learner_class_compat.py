"""Learner classes pickled into existing checkpoints must keep loading.

`Algorithm.from_checkpoint` rebuilds from the config stored in the checkpoint,
and that config holds the composed Learner class. The class itself is made with
`type()` and pickled by value, but its mixins are pickled *by module path*: a
checkpoint that ran tuned Adam or Continual Backprop names
`gym_continuousDoubleAuction.train.model.cbp_learner.TunedAdamMixin` or
`...CBPLearnerMixin`. Moving either class without leaving that name behind makes
every such checkpoint fail to unpickle.

Continual Backprop has since moved to the `cda-cbp` package: with it installed
the old name resolves to its mixin, and without it loading fails naming the
package, rather than with a bare AttributeError from inside pickle.

`fixtures/learner_classes_f7c1353.pkl` holds `_learner_class(...)` cloudpickled
on master at f7c1353, before any of the code moved, for five configs.

Unlike `callback_before_league.pkl` (see `test_refactors.py`), this fixture holds
its classes *by reference*: every nested pickle resolves a module path with
`STACK_GLOBAL`, and no object carries bytecode. Loading it under another Python
minor therefore cannot execute 3.12 bytecode, so it needs no version skip
(#368).
"""

import os
import pickle

import pytest

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "learner_classes_f7c1353.pkl")


def _classes():
    with open(FIXTURE, "rb") as fh:
        return pickle.load(fh)["classes"]


def _load(name):
    return pickle.loads(_classes()[name])


class TestOldPickledLearnerClassesLoad:
    def test_the_fixture_covers_every_composition(self):
        assert set(_classes()) == {
            "default",
            "tuned_adam",
            "cbp",
            "cbp_tuned_adam",
            "cbp_metrics_only",
        }

    def test_the_default_learner_is_the_plain_ppo_learner(self):
        from gym_continuousDoubleAuction.train.model.moe_learner import CDAPPOTorchLearner

        assert _load("default") is CDAPPOTorchLearner

    def test_a_tuned_adam_learner_loads_with_the_current_mixin(self):
        from gym_continuousDoubleAuction.train.model.optim_learner import TunedAdamMixin

        cls = _load("tuned_adam")
        assert cls.__mro__[1] is TunedAdamMixin
        assert cls.configure_optimizers_for_module is TunedAdamMixin.configure_optimizers_for_module

    @pytest.mark.parametrize("name", ["cbp", "cbp_tuned_adam", "cbp_metrics_only"])
    def test_without_the_package_it_fails_naming_it(self, name, monkeypatch):
        import sys

        monkeypatch.setitem(sys.modules, "cda_cbp", None)
        monkeypatch.setitem(sys.modules, "cda_cbp.learner", None)
        with pytest.raises(ImportError, match="cda-cbp"):
            _load(name)
