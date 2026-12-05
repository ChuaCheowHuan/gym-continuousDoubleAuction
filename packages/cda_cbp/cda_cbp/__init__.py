"""Continual Backprop for gym-continuousDoubleAuction, as an installable extension.

Installing this package registers it with gym-CDA through the
`gym_cda.extensions` entry point; a run uses it only when `"cbp"` is in
`extensions_enabled`. See gym-CDA's docs/30_extensions.md for the contract,
`config.py` for the settings and docs/continual_backprop.md for the method.
"""

from importlib.metadata import PackageNotFoundError, version

from cda_cbp._gym_cda import check as _check_gym_cda

_check_gym_cda()  # before gym-CDA's import, so a missing one says how to install it

from gym_continuousDoubleAuction.train.extensions import Extension

from cda_cbp import config
from cda_cbp.learner import CBPLearnerMixin

try:
    #: The installed distribution's version, so pyproject.toml is the one source.
    #: gym-CDA records it beside every checkpoint that enables `cbp`; a hardcoded
    #: copy here would drift from the release it names.
    __version__ = version("cda-cbp")
except PackageNotFoundError:  # a source checkout that was never installed
    __version__ = "0+unknown"

#: Wraps every other extension's Learner mixin, as CBP did inside gym-CDA:
#: it observes and replaces units after the whole optimiser step.
LEARNER_ORDER = 100

#: The gym-CDA `algorithm` menu entries CBP works under (gym-CDA docs/32). CBP acts on the
#: optimiser step and the trunk's layers, not on any algorithm's loss, so it runs under every
#: actor-critic entry. Passed only to a gym-CDA that has the field (2.4 and later); an older one
#: runs PPO only.
ALGORITHMS = ("ppo", "appo", "impala")

#: Menu entries CBP is not declared for, with the reason; gym-CDA refuses CBP under them.
NOT_DECLARED = {
    "sac": "gym-CDA's hybrid-action SAC (2.5) has separate actor and twin-critic networks with "
    "four optimisers, not the trunk and single optimiser CBP replaces units in",
}

_menu = {"algorithms": ALGORITHMS} if "algorithms" in Extension.__dataclass_fields__ else {}

EXTENSION = Extension(
    name=config.NAME,
    version=__version__,
    defaults=config.DEFAULTS,
    validate=config.validate,
    learner_mixin=CBPLearnerMixin,
    learner_order=LEARNER_ORDER,
    **_menu,
)
