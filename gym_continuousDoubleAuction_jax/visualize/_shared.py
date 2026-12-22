"""Re-export a gym-CDA `visualize` module under this package's name (see `__init__`)."""

import importlib


def reexport(namespace: dict, name: str) -> None:
    """Copy every public and private name of `gym_continuousDoubleAuction.visualize.<name>` into `namespace`,
    so `visualize.<name>.f` is the same object as gym-CDA's `f`."""
    module = importlib.import_module(f"gym_continuousDoubleAuction.visualize.{name}")
    namespace.update({k: v for k, v in vars(module).items() if not k.startswith("__")})
