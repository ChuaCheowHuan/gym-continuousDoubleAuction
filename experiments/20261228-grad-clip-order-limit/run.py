"""Run and score the experiment in `plan.md`: the script of `20261227-grad-clip`, with this folder's
`config.json` and its `env` group put over the market's settings.

    python experiments/20261228-grad-clip-order-limit/run.py train    # every arm and seed
    python experiments/20261228-grad-clip-order-limit/run.py score    # the numbers and the verdict
"""

import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "20261227-grad-clip" / "run.py"

spec = importlib.util.spec_from_file_location("grad_clip_run", SCRIPT)
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
# the script finds its default settings, and starts one process a run, by these two names
base.HERE, base.__file__ = HERE, __file__
base_run_config = base.run_config


def run_config(cfg, out, arm, seed, **override):
    return base_run_config(cfg, out, arm, seed, env_overrides=dict(cfg["env"]), **override)


base.run_config = run_config

if __name__ == "__main__":
    base.main()
