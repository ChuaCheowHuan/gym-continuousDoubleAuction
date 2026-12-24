"""Make the deprecated RLlib package importable from this checkout, for every test run.

The RLlib implementation moved to `deprecated/gym_continuousDoubleAuction/` and keeps its
import name (deprecated/MOVED.md): the JAX port's parity tests import it as their reference.
An editable install maps it through `setup.py`'s `package_dir`, but that install may point at
another checkout of the repository, and Python would then import that copy. Putting this
checkout's `deprecated/` first on `sys.path` makes every test read the code beside it.
"""

import sys
from pathlib import Path

_DEPRECATED = str(Path(__file__).resolve().parent / "deprecated")
if _DEPRECATED not in sys.path:
    sys.path.insert(0, _DEPRECATED)
