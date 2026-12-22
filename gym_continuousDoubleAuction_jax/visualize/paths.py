"""Where `visualize/` writes, from config rather than from the working directory (gym-CDA's `visualize/paths.py`,
issue #359). A configured path is resolved against this package's directory unless it is absolute; the
configured defaults (`../runs/...`) are relative to a top-level package directory, so the JAX package and
gym-CDA write to the same repository `runs/` tree."""

from pathlib import Path

from ..config_loader import constant

PACKAGE_ROOT = Path(__file__).resolve().parents[1]


def directory(key: str, out_dir=None) -> Path:
    """The output directory for `key` (`chart_dir` or `dump_dir`), absolute."""
    base = Path(out_dir) if out_dir is not None else Path(constant("visualize_paths", key))
    if not base.is_absolute():
        base = PACKAGE_ROOT / base
    return base


def output_path(key: str, filename: str, out_dir=None) -> Path:
    """One output file under `directory(key, out_dir)`."""
    return directory(key, out_dir) / filename
