"""The skill scripts and gym-CDA's benchmarks run without the deprecated RLlib package (issue #552).

The RLlib implementation is to be deleted from `deprecated/` (issue #553). What must outlive it
is checked here: no skill script under `.agents/skills/*/scripts/` (or its `.claude/skills/`
copy) and nothing in `gym_continuousDoubleAuction_jax/bench/` imports `gym_continuousDoubleAuction`,
by an import statement or by code in a string run elsewhere. A path that merely names the
package's folder (`facts.py` counts its tests while it exists) is not an import.

The repository's own tools that still serve the package (`tools/local_ci.py`, `tools/dev_env.py`)
go with it in #553 and are not checked here.
"""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = "gym_continuousDoubleAuction"
CODE = re.compile(rf"\b(?:from|import)\s+{REFERENCE}\b")


def _imports_reference(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(
            a.name.split(".")[0] == REFERENCE for a in node.names
        ):
            return True
        if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == REFERENCE:
            return True
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and CODE.search(node.value)
        ):
            return True
    return False


def _checked():
    files = sorted(ROOT.glob(".agents/skills/*/scripts/*.py"))
    files += sorted(ROOT.glob(".claude/skills/*/scripts/*.py"))
    files += sorted((ROOT / "gym_continuousDoubleAuction_jax" / "bench").glob("*.py"))
    return files


def test_no_skill_script_or_benchmark_imports_the_reference():
    found = [p.relative_to(ROOT).as_posix() for p in _checked() if _imports_reference(p)]
    assert found == [], f"these import the deprecated package, which is to be deleted: {found}"


def test_the_check_reaches_the_scripts_it_claims_to():
    names = {p.name for p in _checked()}
    assert {"facts.py", "claims.py", "scan_ledger.py", "env.py", "profile.py"} <= names, names


def test_an_import_in_a_string_counts_and_a_path_does_not(tmp_path):
    run = tmp_path / "a.py"
    run.write_text('CODE = "from gym_continuousDoubleAuction.envs import x"\n')
    path = tmp_path / "b.py"
    path.write_text('TESTS = "deprecated/gym_continuousDoubleAuction/test"\n')
    assert _imports_reference(run) and not _imports_reference(path)
