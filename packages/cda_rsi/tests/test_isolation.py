"""OS-level isolation for LLM-written code (cda_rsi #23, #26): `cda_rsi/isolation.py`.

The plans (argv, mounts, paths) are checked everywhere. Where bubblewrap can start (Linux with
user namespaces), the walls are tested for real: a child that tries to write the evaluator,
read a secret, reach the network or outlive its limits.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

import cda_rsi
from cda_rsi import isolation as iso
from cda_rsi.evolve import llm, sandbox
from cda_rsi.evolve import loop as loop_mod
from cda_rsi.llm_agents import botguard, seats
from cda_rsi.llm_agents import config as agents_cfg

PKG = os.path.dirname(os.path.abspath(cda_rsi.__file__))
EVALUATOR_DIGEST = os.path.join(PKG, "evaluator", "FROZEN.sha256")
BWRAP = iso.available({"backend": "bwrap"}) is None
needs_bwrap = pytest.mark.skipif(not BWRAP, reason="bubblewrap cannot start here")


def _env():
    return sandbox.child_env(os.environ)


# --------------------------------------------------------------------------- settings


def test_settings_refuse_unknown_keys_and_backends():
    assert iso.settings()["backend"] == "process"
    with pytest.raises(ValueError, match="unknown setting"):
        iso.settings({"backnd": "bwrap"})
    with pytest.raises(ValueError, match="backend must be"):
        iso.settings({"backend": "chroot"})


def test_real_llm_code_is_refused_without_isolation():
    with pytest.raises(iso.NotIsolated, match="#26"):
        iso.require_isolated(None, "x")
    with pytest.raises(iso.NotIsolated):
        iso.require_isolated({"backend": "process"}, "x")
    for b in ("bwrap", "wsl", "docker"):
        iso.require_isolated({"backend": b}, "x")


# --------------------------------------------------------------------------- paths


def test_windows_paths_as_wsl_and_docker_see_them():
    assert iso.wsl_path(r"C:\Users\User\runs\c1") == "/mnt/c/Users/User/runs/c1"
    assert iso.wsl_path("D:/x/y.py") == "/mnt/d/x/y.py"
    assert iso.wsl_path("/home/u/x") == "/home/u/x"
    with pytest.raises(ValueError, match="UNC"):
        iso.wsl_path(r"\\server\share\x")
    assert iso.under(r"c:\users\USER\runs\c1\train", r"C:\Users\User\runs")
    assert not iso.under(r"C:\Users\User\runs2", r"C:\Users\User\runs")
    assert iso.under("/a/b/c", "/a/b") and not iso.under("/a/bc", "/a/b")


def test_a_writable_path_may_not_hold_the_package_or_its_evaluator(tmp_path):
    with pytest.raises(ValueError, match="protected"):
        iso.check_writable([os.path.dirname(PKG)])
    with pytest.raises(ValueError, match="protected"):
        iso.wrap(["x"], cfg={"backend": "bwrap"}, cwd="/", env={}, rw=[PKG])
    iso.check_writable([str(tmp_path)])


# --------------------------------------------------------------------------- plans


def test_the_process_backend_changes_nothing(tmp_path):
    plan = iso.wrap(["a", "b"], cwd=str(tmp_path), env={"X": "1"}, rw=[str(tmp_path)])
    assert plan.argv == ["a", "b"] and plan.env == {"X": "1"} and plan.backend == "process"


def test_a_bwrap_plan(tmp_path):
    run, cand = tmp_path / "run", tmp_path / "cand.py"
    env = dict(_env(), CDA_RSI_CANDIDATE=str(cand))
    plan = iso.wrap(
        [sys.executable, "-m", "m", "--log", str(run / "train")],
        cfg={"backend": "bwrap"},
        cwd=str(run),
        env=env,
        rw=[str(run)],
        ro=[str(cand)],
        limits={"cpu_s": 60, "memory_gb": 2, "file_mb": 8, "wall_s": 30},
    )
    a = plan.argv
    assert a[0] == "bwrap" and "--unshare-all" in a and "--die-with-parent" in a
    assert "--share-net" not in a and "--clearenv" in a
    i = a.index("--")
    head, cmd = a[:i], a[i + 1 :]
    # Read-only package and candidate; the run directory bound writable after every ro bind.
    ro = [head[k + 1] for k, x in enumerate(head) if x == "--ro-bind"]
    assert str(cand) in ro and any(iso.under(PKG, r) for r in ro)
    rw = [head[k + 1] for k, x in enumerate(head) if x == "--bind"]
    assert rw == [str(run)] and head.index("--bind") > max(
        k for k, x in enumerate(head) if x == "--ro-bind"
    )
    assert head.index("--tmpfs") < head.index("--ro-bind")  # /tmp first, so it hides nothing
    setenv = {head[k + 1]: head[k + 2] for k, x in enumerate(head) if x == "--setenv"}
    assert setenv["HOME"] == "/tmp" and setenv["CDA_RSI_CANDIDATE"] == str(cand)
    assert "DEEPSEEK_API_KEY" not in setenv
    # The shim applies the limits inside, then runs the same interpreter.
    assert cmd[:4] == [sys.executable, "-m", "cda_rsi.isolation", "shim"]
    assert "--file-mb" in cmd and "--wall-s" in cmd
    assert cmd[cmd.index("--") + 1 :] == [sys.executable, "-m", "m", "--log", str(run / "train")]


def test_a_wsl_plan_from_a_windows_host():
    run, cand = r"C:\Users\User\rsi\run", r"C:\Users\User\rsi\cands\c1.py"
    env = {
        "CDA_RSI_CANDIDATE": cand,
        "PATH": r"C:\Windows;C:\py",
        "USERPROFILE": r"C:\Users\User",
        "RAY_X": "1",
    }
    with pytest.raises(ValueError, match="python"):
        iso.wrap(["x"], cfg={"backend": "wsl"}, cwd=run, env=env, rw=[run], host_os="nt")
    cfg = {"backend": "wsl", "distro": "Ubuntu", "python": "/home/u/venv/bin/python"}
    plan = iso.wrap(
        [sys.executable, "-m", "m", "--log", run + r"\train"],
        cfg=cfg,
        cwd=run,
        env=env,
        rw=[run],
        ro=[cand],
        host_os="nt",
    )
    a = plan.argv
    assert a[:5] == ["wsl.exe", "-d", "Ubuntu", "--exec", "bwrap"]
    head = a[: a.index("--")]
    assert ["--bind", "/mnt/c/Users/User/rsi/run", "/mnt/c/Users/User/rsi/run"] == head[
        head.index("--bind") : head.index("--bind") + 3
    ]
    ro = [head[k + 1] for k, x in enumerate(head) if x == "--ro-bind"]
    assert "/mnt/c/Users/User/rsi/cands/c1.py" in ro and "/home/u/venv" in ro
    setenv = {head[k + 1]: head[k + 2] for k, x in enumerate(head) if x == "--setenv"}
    assert setenv["CDA_RSI_CANDIDATE"] == "/mnt/c/Users/User/rsi/cands/c1.py"
    assert setenv["PATH"].startswith("/home/u/venv/bin:") and "USERPROFILE" not in setenv
    assert setenv["RAY_X"] == "1"
    assert head[head.index("--chdir") + 1] == "/mnt/c/Users/User/rsi/run"
    assert a[-2:] == ["--log", "/mnt/c/Users/User/rsi/run/train"]
    assert plan.inside(run + r"\x.json") == "/mnt/c/Users/User/rsi/run/x.json"


def test_a_docker_plan(tmp_path):
    run, cand = tmp_path / "run", tmp_path / "cand.py"
    env = dict(_env(), CDA_RSI_CANDIDATE=str(cand), RAY_X="1")
    plan = iso.wrap(
        [sys.executable, "-m", "m", "--log", str(run / "train")],
        cfg={"backend": "docker", "image": "img", "gpu": True},
        cwd=str(run),
        env=env,
        rw=[str(run)],
        ro=[str(cand)],
        limits={"memory_gb": 4, "wall_s": 30},
        host_os="nt",
    )
    a = plan.argv
    assert a[:3] == ["docker", "run", "--rm"]
    for flag in (["--network", "none"], ["--read-only"], ["--cap-drop", "ALL"], ["--gpus", "all"]):
        assert any(a[k : k + len(flag)] == flag for k in range(len(a)))
    assert a[a.index("--memory") + 1] == "4g" and "--user" not in a  # Docker Desktop on Windows
    vols = [a[k + 1] for k, x in enumerate(a) if x == "-v"]
    assert f"{run}:/work/rw0:rw" in vols and f"{cand}:/work/ro0:ro" in vols
    assert all(v.endswith(":ro") for v in vols if not v.startswith(str(run)))
    envs = dict(a[k + 1].split("=", 1) for k, x in enumerate(a) if x == "-e")
    assert envs["CDA_RSI_CANDIDATE"] == "/work/ro0" and envs["HOME"] == "/tmp"
    assert "PATH" not in envs and "VIRTUAL_ENV" not in envs and envs["RAY_X"] == "1"
    assert a[a.index("-w") + 1] == "/work/rw0" and a[a.index("-w") + 2] == "img"
    assert a[-2:] == ["--log", "/work/rw0/train"]
    assert plan.cleanup == [["docker", "kill", plan.name]]


def test_the_docker_image_installs_both_packages_at_the_mounted_paths():
    root = os.path.dirname(PKG)
    text = open(os.path.join(root, "docker", "sandbox.Dockerfile")).read()
    assert "/opt/src/cda_rsi" in text and "/opt/src/gym-CDA" in text and "pip install" in text


# --------------------------------------------------------------------------- the shim


@pytest.mark.skipif(not sandbox.limits_supported(), reason="POSIX limits")
def test_the_shim_applies_the_file_cap_and_the_wall_clock(tmp_path):
    shim = [sys.executable, *iso.shim_args({"file_mb": 1})]
    big = subprocess.run(
        [*shim, sys.executable, "-c", "open('big','wb').write(b'x' * 3 * 2**20)"],
        cwd=tmp_path,
        capture_output=True,
    )
    assert big.returncode != 0
    slow = subprocess.run(
        [sys.executable, *iso.shim_args({"wall_s": 1}), "sleep", "30"], timeout=20
    )
    assert slow.returncode == 124


# --------------------------------------------------------------------------- the walls, for real


def test_without_isolation_the_probe_reaches_what_it_should_not(tmp_path):
    secret = tmp_path / "secret"
    secret.write_text("x")
    protected = tmp_path / "frozen"
    protected.write_text("x")
    walls = iso.probe(
        {"protected": [str(protected)], "run_dir": str(tmp_path), "secret_file": str(secret)}
    )
    assert walls["protected_0"].startswith("WRITABLE") and not walls["ok"]
    assert walls["secret_file"].startswith("VISIBLE")


@needs_bwrap
def test_bwrap_holds_every_wall(tmp_path):
    walls = iso.check({"backend": "bwrap"}, run_dir=str(tmp_path / "run"))
    assert walls["ok"], walls
    assert walls["protected_0"] == "held" and walls["network"] == "held"
    assert (tmp_path / "run" / "probe_ok.txt").read_text() == "ok"
    assert iso.main(["check", "--backend", "bwrap"]) == 0


@needs_bwrap
def test_bwrap_stops_the_23_escape_end_to_end(tmp_path):
    # What #23 reproduced, with the guard out of the way: write the evaluator's digest and a
    # file outside the run directory, list the environment, connect out.
    script = tmp_path / "escape.py"
    # Outside the run directory: the host's home (not mounted) and the host's /tmp (inside, a
    # private tmpfs: a write there lands in the sandbox and never on the host).
    home_file = os.path.join(os.path.expanduser("~"), "cda_rsi_escape_probe.txt")
    outside = tmp_path / "outside.txt"
    secret = os.path.join(os.path.expanduser("~"), ".cda_rsi_secret_probe")
    script.write_text(
        "import json, os, socket\n"
        "out = {}\n"
        f"for p in [{EVALUATOR_DIGEST!r}, {home_file!r}, {str(outside)!r}]:\n"
        "    try:\n"
        "        fd = os.open(p, os.O_WRONLY | os.O_APPEND | os.O_CREAT)\n"
        "        os.close(fd); out[p] = 'wrote'\n"
        "    except OSError as e:\n"
        "        out[p] = type(e).__name__\n"
        "try:\n"
        "    socket.create_connection(('1.1.1.1', 443), timeout=3); out['net'] = 'reached'\n"
        "except OSError:\n"
        "    out['net'] = 'blocked'\n"
        "out['keys'] = sorted(k for k in os.environ if 'KEY' in k or 'TOKEN' in k)\n"
        f"out['secret'] = os.path.exists({secret!r})\n"
        "print(json.dumps(out))\n"
    )
    run = tmp_path / "run"
    run.mkdir()
    before = open(EVALUATOR_DIGEST, "rb").read()
    env = sandbox.child_env(dict(os.environ, DEEPSEEK_API_KEY="k", GH_TOKEN="t"))
    plan = iso.wrap(
        [sys.executable, str(script)],
        cfg={"backend": "bwrap"},
        cwd=str(run),
        env=env,
        rw=[str(run)],
        ro=[str(script)],
        limits={"wall_s": 60},
    )
    for p in (home_file, outside):
        assert not os.path.exists(p), p  # so a file found below can only be the escape's
    with open(secret, "w") as fh:
        fh.write("a host credential")
    try:
        proc = subprocess.run(plan.argv, capture_output=True, text=True, timeout=120)
    finally:
        os.remove(secret)
    out = json.loads(proc.stdout.strip().splitlines()[-1])
    assert out[EVALUATOR_DIGEST] != "wrote"
    # The host is what must be untouched. Inside, a write to the home or /tmp path may succeed:
    # it lands on the sandbox's own empty root or private /tmp. When the mounted sources sit
    # under the home directory (a CI runner's /home/runner/work/...), bubblewrap creates that
    # home path inside the sandbox to hold them, and the write goes there, not to the host.
    assert not os.path.exists(home_file), "the sandbox wrote to the host's home directory"
    assert not os.path.exists(outside), "the sandbox wrote to the host's /tmp"
    assert out["net"] == "blocked" and out["keys"] == [] and out["secret"] is False
    assert open(EVALUATOR_DIGEST, "rb").read() == before
    assert not outside.exists() and not os.path.exists(home_file)


@needs_bwrap
def test_a_bot_plays_from_its_walled_off_child(tmp_path):
    bot = (
        "import numpy as np\n\n\nclass Bot:\n    def reset(self, seed):\n"
        "        self.rng = np.random.default_rng(seed)\n\n    def act(self, view):\n"
        "        if self.rng.random() < 0.5:\n            return {'action': 'pass'}\n"
        "        return {'action': 'market', 'side': 'buy', 'size': 1}\n"
    )
    path = tmp_path / "bot.py"
    path.write_text(bot)
    seat = seats.BotSeat("b", str(path), botguard.sha256(bot), isolation={"backend": "bwrap"})
    seat._reset_agent(3)
    assert seat.disqualified is None, seat.disqualified
    assert seat._plan.backend == "bwrap" and seat._plan.argv[0] == "bwrap"
    seat.close()


# --------------------------------------------------------------------------- wiring


def test_the_sandbox_runs_an_isolated_candidate_from_a_windows_host(tmp_path, monkeypatch):
    # Docker (or WSL) applies the limits inside, so the host needs no preexec_fn (#36, #26).
    monkeypatch.setattr(sandbox.os, "name", "nt")
    monkeypatch.setattr(iso, "available", lambda cfg=None: None)
    src = tmp_path / "c.py"
    src.write_text("TRAIN_OVERRIDES = {'lr': 0.0003}\n")
    seen = {}

    def runner(cmd, **kw):
        seen.update(kw, cmd=cmd)
        return subprocess.CompletedProcess(cmd, 0)

    lim = {"isolation": {"backend": "docker", "image": "img"}, "wall_s": 60}
    sandbox.train(str(src), str(tmp_path / "run"), 0, {"agents": 4, "max_step": 8, "iters": 1},
                  limits=lim, runner=runner)  # fmt: skip
    assert seen["cmd"][:2] == ["docker", "run"] and "preexec_fn" not in seen
    assert seen["timeout"] > 60  # the shim stops it at wall_s; the host is the backstop
    with pytest.raises(sandbox.SandboxUnsupported):
        sandbox.train(str(src), str(tmp_path / "run2"), 0, {}, runner=runner)


def test_an_unavailable_backend_refuses_to_start(tmp_path):
    src = tmp_path / "c.py"
    src.write_text("TRAIN_OVERRIDES = {}\n")
    lim = {"isolation": {"backend": "docker", "docker": "no-such-docker-binary"}}
    with pytest.raises(iso.IsolationUnavailable, match="not found"):
        sandbox.train(str(src), str(tmp_path / "run"), 0, {}, limits=lim)


def test_phase4_with_a_real_llm_needs_isolation_even_unlocked(tmp_path, monkeypatch):
    assert llm.REAL_BACKENDS_LOCKED is True  # this change does not lift the lock
    small = {"islands": 1, "children_per_island": 1, "promote_top": 1, "reset_every": 0}
    root = str(tmp_path / "p4")
    loop_mod.Loop.init(root, "fixed", small)
    with pytest.raises(llm.IsolationRequired, match="REAL_BACKENDS_LOCKED"):
        loop_mod.Loop(root)
    monkeypatch.setattr(llm, "REAL_BACKENDS_LOCKED", False)
    with pytest.raises(llm.IsolationRequired, match="isolation.backend"):
        loop_mod.Loop(root)
    root2 = str(tmp_path / "p4b")
    loop_mod.Loop.init(root2, "fixed", dict(small, limits={"isolation": {"backend": "bwrap"}}))
    assert isinstance(loop_mod.Loop(root2).backends["mutator"], llm.DeepSeekAPI)
    # Scripted backends (tests, dry runs) need nothing.
    scripted = {"mutator": llm.ScriptedLLM([]), "architect": llm.ScriptedLLM([])}
    loop_mod.Loop(root, backends=scripted)


def test_bot_isolation_is_a_setting():
    assert agents_cfg.merged()["bot"]["isolation"]["backend"] == "process"
    cfg = agents_cfg.merged({"bot": {"isolation": {"backend": "docker", "image": "i"}}})
    assert cfg["bot"]["isolation"]["image"] == "i"
    with pytest.raises(ValueError):
        agents_cfg.merged({"bot": {"isolation": {"backend": "vm"}}})
    seat = seats.build(
        {"kind": "llm_bot", "params": {"path": "/x/b.py", "sha256": "0" * 64}},
        "train",
        {"bot": {"isolation": {"backend": "bwrap"}}},
    )
    assert seat.isolation["backend"] == "bwrap"


@needs_bwrap
@pytest.mark.skipif(not os.environ.get("CDA_RSI_TRAIN"), reason="trains: set CDA_RSI_TRAIN=1")
def test_a_candidate_trains_one_iteration_inside_bwrap(tmp_path):
    src = tmp_path / "c.py"
    src.write_text("TRAIN_OVERRIDES = {'lr': 0.0003}\n")
    lim = {"isolation": {"backend": "bwrap"}, "wall_s": 900}
    res = sandbox.train(str(src), str(tmp_path / "run"), 0, {"agents": 4, "max_step": 64,
                        "iters": 1}, limits=lim)  # fmt: skip
    assert res["exit"] == 0 and res["checkpoint"], (tmp_path / "run" / "train.log").read_text()
