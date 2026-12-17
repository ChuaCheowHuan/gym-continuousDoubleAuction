"""gym-CDA is checked here, not required by name in pyproject.toml (gym-CDA #400, #41).

gym-CDA is not on PyPI and nobody holds its name there, so a plain requirement
`gym_continuousDoubleAuction>=2.7,<3` would make pip, in an environment without gym-CDA,
install whatever someone uploads under that name. The `gymcda` extra points at the repository
instead, and this check keeps the version range the plain requirement used to give.
"""

import re
from importlib.metadata import PackageNotFoundError, version

DISTRIBUTION = "gym_continuousDoubleAuction"
#: Lowest (major, minor) this package runs on, and the first it does not. 2.7 is the version
#: the `gymcda` extra installs; 2.2, which still shipped gym-CDA's own `jepa`, is no longer
#: supported (cda_jepa #23).
MINIMUM = (2, 7)
BELOW = (3, 0)
INSTALL = 'pip install "cda-jepa[gymcda] @ git+https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction#subdirectory=packages/cda_jepa"'


def check(installed: str | None = None) -> str:
    """Return gym-CDA's installed version, or raise ImportError saying what to install."""
    wanted = f">={MINIMUM[0]}.{MINIMUM[1]},<{BELOW[0]}"
    if installed is None:
        try:
            installed = version(DISTRIBUTION)
        except PackageNotFoundError:
            raise ImportError(
                f"cda-jepa needs gym-CDA {wanted}, which is not installed. Install both with "
                f"{INSTALL}, or install gym-CDA from a checkout first."
            ) from None
    match = re.match(r"(\d+)\.(\d+)", installed)
    if match is None or not MINIMUM <= (int(match[1]), int(match[2])) < BELOW:
        raise ImportError(f"cda-jepa needs gym-CDA {wanted}; {installed} is installed.")
    return installed
