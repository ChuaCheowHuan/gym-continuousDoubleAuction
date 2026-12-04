"""The watchdog (`supervise`), the chunk restarts in `train_to_budget`, and the queue runner."""

from __future__ import annotations

import json
import os
import sys
import time

import pytest

from cda_rsi import runner, supervise
from cda_rsi.learner import budget as B

PY = sys.executable


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # A killed child of ours may linger as a zombie until reaped by init; read its state.
    try:
        with open(f"/proc/{pid}/stat") as fh:
            return fh.read().split()[2] != "Z"
    except OSError:
        return True


# --------------------------------------------------------------------------- supervise


def test_a_command_that_finishes_or_fails_is_reported(tmp_path):
    log = str(tmp_path / "a.log")
    ok = supervise.run([PY, "-c", "print('hi')"], log, stall_s=30, poll_s=0.05)
    bad = supervise.run([PY, "-c", "import sys; sys.exit(7)"], log, stall_s=30, poll_s=0.05)
    assert ok.ok and ok.code == 0
    assert not bad.ok and (bad.reason, bad.code) == ("exit", 7)
    assert "hi" in open(log).read()


@pytest.mark.skipif(os.name == "nt", reason="reads /proc to check the grandchild")
def test_a_hung_command_is_killed_with_its_whole_tree(tmp_path):
    # A trainer that started a Ray worker, then waits for ever: both must go.
    pid_file = tmp_path / "grandchild.pid"
    code = (
        "import subprocess, sys, time\n"
        "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'])\n"
        f"open({str(pid_file)!r}, 'w').write(str(p.pid))\n"
        "time.sleep(600)\n"
    )
    started = time.monotonic()
    out = supervise.run([PY, "-c", code], str(tmp_path / "h.log"), stall_s=1.0, poll_s=0.05)
    assert out.reason == "stall" and time.monotonic() - started < 30
    deadline = time.monotonic() + 10
    while _alive(int(pid_file.read_text())) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not _alive(int(pid_file.read_text()))


def test_a_quiet_command_that_still_writes_its_watched_files_is_not_stalled(tmp_path):
    marker = tmp_path / "run" / "progress.jsonl"
    marker.parent.mkdir()
    code = (
        "import time\n"
        "for i in range(12):\n"
        f"    open({str(marker)!r}, 'a').write('x\\n'); time.sleep(0.15)\n"
    )
    out = supervise.run(
        [PY, "-c", code],
        str(tmp_path / "q.log"),
        stall_s=0.6,
        watch=[str(tmp_path / "**" / "progress.jsonl")],
        poll_s=0.05,
    )
    assert out.ok
    # The same command with nothing watched is silent for longer than stall_s: stalled.
    out = supervise.run([PY, "-c", code], str(tmp_path / "q2.log"), stall_s=0.6, poll_s=0.05)
    assert out.reason == "stall"


def test_a_failure_pattern_in_the_output_stops_the_command(tmp_path):
    code = "import time; print('worker has not registered', flush=True); time.sleep(600)"
    out = supervise.run(
        [PY, "-c", code],
        str(tmp_path / "p.log"),
        stall_s=0,
        fail_patterns=["not registered"],
        poll_s=0.05,
    )
    assert out.reason == "pattern" and "not registered" in out.detail


def test_watchdog_defaults_come_from_the_environment(monkeypatch):
    monkeypatch.setenv(supervise.STALL_ENV, "120")
    monkeypatch.delenv(supervise.RETRIES_ENV, raising=False)
    assert supervise.env_float(supervise.STALL_ENV, 1.0) == 120.0
    assert supervise.env_int(supervise.RETRIES_ENV, 2) == 2


# --------------------------------------------------------------------------- train_to_budget


def _row(path, it, steps):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as fh:
        row = {"training_iteration": it, "num_env_steps_sampled_lifetime": steps}
        fh.write(json.dumps(dict(row, time_this_iter_s=1.0)) + "\n")


def _scripted(tmp_path, script):
    """A trainer that follows `script`: 'ok' trains one iteration, 'progress_then_stall'
    trains one and then hangs, 'stall' and 'crash' train nothing."""
    calls = []

    def run(cmd, log_path, **kw):
        calls.append((cmd, kw))
        what = script[len(calls) - 1]
        if what in ("ok", "progress_then_stall"):
            it = 1 + sum(1 for c in script[: len(calls) - 1] if c != "stall" and c != "crash")
            _row(str(tmp_path / "seed0" / "progress.jsonl"), it, 100 * it)
            os.makedirs(tmp_path / "chkpt" / f"iter_{it:05d}", exist_ok=True)
        if what == "ok":
            return supervise.Outcome("ok", 0, 1.0)
        if what == "crash":
            return supervise.Outcome("exit", 1, 1.0, "exit 1")
        return supervise.Outcome("stall", None, 5.0, "no activity")

    return calls, run


def test_a_hung_chunk_is_restarted_from_its_checkpoint(tmp_path):
    calls, run = _scripted(tmp_path, ["ok", "stall", "ok"])
    tier = {"agents": 4, "max_step": 64, "iters": 1}
    log = str(tmp_path / "log")
    rows = B.train_to_budget(
        str(tmp_path),
        0,
        "c.json",
        B.Budget(200),
        tier,
        2,
        1,
        log,
        stall_s=9,
        retries=1,
        runner=run,
    )
    assert rows[-1]["env_steps"] == 200 and len(calls) == 3
    assert calls[2][0][-2:] == ["--restore", "--iters-is-delta"]
    assert calls[1][1]["stall_s"] == 9
    assert any(w.endswith("progress.jsonl") for w in calls[1][1]["watch"])
    assert "restart 1 of 1" in open(log).read()


def test_a_chunk_that_keeps_failing_without_progress_gives_up(tmp_path):
    calls, run = _scripted(tmp_path, ["ok", "stall", "crash", "ok"])
    tier = {"agents": 4, "max_step": 64, "iters": 1}
    with pytest.raises(RuntimeError, match="gave up after 1 restarts"):
        B.train_to_budget(
            str(tmp_path),
            0,
            "c.json",
            B.Budget(300),
            tier,
            2,
            1,
            str(tmp_path / "log"),
            stall_s=9,
            retries=1,
            runner=run,
        )
    assert len(calls) == 3


def test_progress_between_failures_resets_the_count(tmp_path):
    # Each failed chunk got one iteration further: never two failures in a row without one.
    script = ["progress_then_stall", "progress_then_stall", "progress_then_stall", "ok"]
    calls, run = _scripted(tmp_path, script)
    tier = {"agents": 4, "max_step": 64, "iters": 1}
    rows = B.train_to_budget(
        str(tmp_path),
        0,
        "c.json",
        B.Budget(400),
        tier,
        2,
        1,
        str(tmp_path / "log"),
        stall_s=9,
        retries=1,
        runner=run,
    )
    assert rows[-1]["env_steps"] == 400 and len(calls) == 4


def test_train_to_budget_reads_its_watchdog_settings_from_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv(supervise.STALL_ENV, "77")
    monkeypatch.setenv(supervise.RETRIES_ENV, "0")
    calls, run = _scripted(tmp_path, ["stall"])
    tier = {"agents": 4, "max_step": 64, "iters": 1}
    with pytest.raises(RuntimeError, match="gave up after 0 restarts"):
        B.train_to_budget(
            str(tmp_path),
            0,
            "c.json",
            B.Budget(100),
            tier,
            2,
            1,
            str(tmp_path / "log"),
            runner=run,
        )
    assert calls[0][1]["stall_s"] == 77.0


# --------------------------------------------------------------------------- runner


def _queue(tmp_path, steps, **defaults):
    q = {
        "state": "state",
        "env": {"RSI_TEST_VAR": "set"},
        "defaults": dict({"stall_s": 30, "retries": 1, "backoff_s": 0, "poll_s": 0.05}, **defaults),
        "steps": steps,
    }
    path = tmp_path / "queue.json"
    path.write_text(json.dumps(q))
    return str(path)


def _py(code):
    return ["{python}", "-c", code]


def test_steps_run_in_order_once_and_see_the_queue_environment(tmp_path):
    out = tmp_path / "out.txt"
    code = f"import os; open({str(out)!r}, 'a').write('%s ' + os.environ['RSI_TEST_VAR'] + '\\n')"
    path = _queue(
        tmp_path, [{"name": "a", "cmd": _py(code % "a")}, {"name": "b", "cmd": _py(code % "b")}]
    )
    q = runner.load(path)
    assert q["steps"][0]["cmd"][0] == sys.executable
    assert runner.run_queue(q) == 0
    assert out.read_text() == "a set\nb set\n"
    assert runner.run_queue(q) == 0  # stamped: nothing runs again
    assert out.read_text() == "a set\nb set\n"
    assert [r["status"] for r in runner.status(q)] == ["done", "done"]
    events = [json.loads(x)["event"] for x in open(tmp_path / "state" / "events.jsonl")]
    assert events.count("step_done") == 2 and events[-1] == "all_done"


def test_a_failing_step_is_restarted_then_succeeds(tmp_path):
    count = tmp_path / "n"
    cleaned = tmp_path / "cleaned"
    code = (
        f"import os, sys; p = {str(count)!r}\n"
        "n = int(open(p).read()) if os.path.exists(p) else 0\n"
        "open(p, 'w').write(str(n + 1)); sys.exit(0 if n >= 1 else 1)\n"
    )
    clean = _py(f"open({str(cleaned)!r}, 'a').write('x')")
    q = runner.load(_queue(tmp_path, [{"name": "a", "cmd": _py(code), "cleanup": clean}]))
    slept = []
    assert runner.run_queue(q, sleep=slept.append) == 0
    assert count.read_text() == "2" and cleaned.read_text() == "x" and slept == [0.0]
    assert runner.failures(q["state"], "a") == 0


def test_a_step_that_keeps_failing_stops_the_queue_and_stays_failed(tmp_path):
    later = tmp_path / "later"
    steps = [
        {"name": "a", "cmd": _py("import sys; sys.exit(1)"), "retries": 1, "backoff_s": 2},
        {"name": "b", "cmd": _py(f"open({str(later)!r}, 'w')")},
    ]
    q = runner.load(_queue(tmp_path, steps))
    slept = []
    assert runner.run_queue(q, sleep=slept.append) == runner.EXIT_FAILED
    assert not later.exists() and slept == [2.0]
    assert runner.failures(q["state"], "a") == 2
    # A restart of the machine does not try it again; `reset` does.
    assert runner.run_queue(q, sleep=slept.append) == runner.EXIT_FAILED
    assert runner.failures(q["state"], "a") == 2
    assert [r["status"] for r in runner.status(q)] == ["failed", "waiting"]
    runner.reset(q, "a")
    assert runner.failures(q["state"], "a") == 0 and runner.status(q)[0]["status"] == "waiting"


def test_failures_survive_a_restart_of_the_runner(tmp_path):
    # Killed after one failed attempt (the machine restarted): the count carries over.
    q = runner.load(_queue(tmp_path, [{"name": "a", "cmd": _py("import sys; sys.exit(1)")}]))
    runner.set_failures(q["state"], "a", 1)
    assert runner.run_queue(q, sleep=lambda s: None) == runner.EXIT_FAILED
    assert runner.failures(q["state"], "a") == 2


def test_a_second_runner_on_the_same_state_starts_nothing(tmp_path):
    out = tmp_path / "out"
    q = runner.load(_queue(tmp_path, [{"name": "a", "cmd": _py(f"open({str(out)!r}, 'w')")}]))
    held = runner.Lock(q["state"])
    assert held.acquire()
    try:
        assert runner.run_queue(q) == runner.EXIT_LOCKED and not out.exists()
    finally:
        held.release()
    assert runner.run_queue(q) == 0 and out.exists()


def test_a_stalled_step_is_restarted(tmp_path):
    flag = tmp_path / "flag"
    code = (
        f"import os, time; p = {str(flag)!r}\n"
        "if not os.path.exists(p):\n"
        "    open(p, 'w'); time.sleep(600)\n"
    )
    q = runner.load(_queue(tmp_path, [{"name": "a", "cmd": _py(code), "stall_s": 0.5}]))
    assert runner.run_queue(q, sleep=lambda s: None) == 0
    events = [json.loads(x)["event"] for x in open(tmp_path / "state" / "events.jsonl")]
    assert "step_stall" in events and "restart" in events


@pytest.mark.parametrize(
    "bad",
    [
        {"steps": []},
        {"steps": [{"name": "a"}]},
        {"steps": [{"name": "a/b", "cmd": ["x"]}]},
        {"steps": [{"name": "a", "cmd": ["x"]}, {"name": "a", "cmd": ["y"]}]},
        {"steps": [{"name": "a", "cmd": ["x"], "stall": 5}]},
        {"steps": [{"name": "a", "cmd": ["x"], "retries": -1}]},
        {"steps": [{"name": "a", "cmd": ["x"]}], "defaults": {"stal_s": 1}},
        {"steps": [{"name": "a", "cmd": ["x"]}], "extra": 1},
    ],
)
def test_a_bad_queue_is_refused(tmp_path, bad):
    path = tmp_path / "q.json"
    path.write_text(json.dumps(bad))
    with pytest.raises(runner.QueueError):
        runner.load(str(path))


def test_the_command_line(tmp_path, capsys):
    path = _queue(tmp_path, [{"name": "a", "cmd": _py("pass")}])
    assert runner.main(["status", path]) == 0
    assert "waiting" in capsys.readouterr().out
    assert runner.main(["run", path]) == 0
    assert runner.main(["status", path]) == 0
    assert "done" in capsys.readouterr().out.splitlines()[-1]
    assert runner.main(["reset", path, "a", "--done"]) == 0
    assert runner.status(runner.load(path))[0]["status"] == "waiting"


def test_the_shipped_windows_example_queue_loads():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    q = runner.load(os.path.join(here, "scripts", "windows", "queue.example.json"))
    assert [s["name"] for s in q["steps"]] == ["p3b_lstm_search", "p3b_lstm_pbt"]
    assert q["env"]["CDA_RSI_STALL_S"] == "3600" and q["steps"][0]["cleanup"]
