"""DiscoRL components for gym-continuousDoubleAuction, as an installable extension.

Installing this package registers it with gym-CDA through the
`gym_cda.extensions` entry point; a run uses it only when `"discorl"` is in
`extensions_enabled`. See gym-CDA's docs/30_extensions.md for the contract and
`config.py` for the settings.
"""

from cda_discorl._gym_cda import check as _check_gym_cda

_check_gym_cda()  # before gym-CDA's import, so a missing one says how to install it

from gym_continuousDoubleAuction.train.extensions import Extension

from cda_discorl import components, config

__version__ = "0.2.0"

EXTENSION = Extension(
    name="discorl",
    version=__version__,
    defaults=config.DEFAULTS,
    validate=config.validate,
    learner_mixin=components.DiscoLearnerMixin,
    module_mixin=components.DiscoModuleMixin,
    module_ids=components.module_ids,
    structural_keys=config.STRUCTURAL_KEYS,
)
