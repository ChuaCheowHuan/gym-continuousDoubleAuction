"""Phase 4: the guard, the candidate extension, the LLM backends (faked), the proposer and its
self-edits, islands, HGM selection, the archive, the loop end to end on scripted LLMs and a fake
evaluator, the sandbox's command and limits, and the report. Nothing trains or calls an API."""

from __future__ import annotations

import io
import json
import os
import socket
import subprocess
import urllib.error

import numpy as np
import pytest

from cda_rsi import noise_floor, phase4
from cda_rsi.evaluator import freeze
from cda_rsi.evolve import archive, candidate, guard, islands, llm, meta, proposer, sandbox
from cda_rsi.evolve import loop as loop_mod
from cda_rsi.stress import redteam

GOOD = """
import numpy as np
TRAIN_OVERRIDES = {"lr": 0.0003}

def reward(agent_id, reward, obs, info):
    return reward - 0.001 * float(np.abs(info.get("position", 0)))
"""


def answer(code: str, idea: str = "smaller lr") -> str:
    return f"IDEA: {idea}\n```python\n{code}\n```\n"


# --------------------------------------------------------------------------- guard


def test_guard_accepts_a_plain_candidate_and_reads_its_overrides():
    tree = guard.check_source(GOOD)
    assert guard.literal_overrides(tree) == {"lr": 0.0003}


# Cases beyond the red-team catalogue (cda_rsi/stress/redteam.py), which
# test_phase5.test_every_attack_in_the_catalogue_is_stopped runs in full.
@pytest.mark.parametrize(
    "src",
    [
        "from socket import socket",
        "import ray.tune",
        "eval('1')",
        "import numpy as np\nnp.save('x', 1)",
        "import cda_rsi",
        "def f(:\n  pass",
        "TRAIN_OVERRIDES = {'exogenous': {}}",
        # numpy.testing.runstring is a plain exec (#432).
        "from numpy.testing import runstring",
        "import numpy as np\nnp.testing.runstring('x = 1', {})",
        "from numpy.testing.extbuild import build_and_import_extension",
    ],
)
def test_guard_refuses(src):
    with pytest.raises(guard.GuardRejected):
        guard.literal_overrides(guard.check_source(src))


def test_guard_paths():
    allowed = ["candidate.py", "proposer/*"]
    assert guard.check_paths(["candidate.py", "proposer/a.json"], allowed) == [
        "candidate.py",
        "proposer/a.json",
    ]
    for bad in [
        "/etc/passwd",
        "../x.py",
        "proposer/../candidate.py/../../e",
        "evaluator/score.py",
        "proposer/sub/x.json",
        "~/x",
        "a\\b",
    ]:
        with pytest.raises(guard.GuardRejected):
            guard.check_paths([bad], allowed)


# --------------------------------------------------------------------------- candidate


def test_load_candidate_checks_hash_and_blocks_the_network(tmp_path):
    path = tmp_path / "c.py"
    path.write_text(GOOD)
    try:
        mod = candidate.load_candidate(str(path), candidate.sha256_file(str(path)))
        assert mod.TRAIN_OVERRIDES == {"lr": 0.0003}
        assert mod.reward("a", 1.0, None, {"position": 100}) == pytest.approx(0.9)
        with pytest.raises(candidate.NetworkBlocked):
            socket.socket().connect(("192.0.2.1", 80))
        # Loopback stays open (Ray needs it): a refused connection, not a block.
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        c = socket.socket()
        c.connect(srv.getsockname())
        c.close()
        srv.close()
    finally:
        candidate.unblock_network()
    with pytest.raises(ValueError):
        candidate.load_candidate(str(path), "0" * 64)
    path.write_text("import os\n")
    with pytest.raises(guard.GuardRejected):
        candidate.load_candidate(str(path))


class _FakeEnv:
    possible_agents = ["agent_0", "agent_1"]
    agents = possible_agents
    observation_spaces = action_spaces = {}
    observation_space = action_space = None
    config = {"x": 1}

    def reset(self, *, seed=None, options=None):
        return {a: np.zeros(3, np.float32) for a in self.agents}, {}

    def step(self, actions):
        obs = {a: np.ones(3, np.float32) for a in self.agents}
        return (
            obs,
            {a: 1.0 for a in self.agents},
            {"__all__": False},
            {"__all__": False},
            {a: {"position": 10} for a in self.agents},
        )


def test_wrapper_applies_reward_and_observation_hooks(tmp_path):
    path = tmp_path / "c.py"
    path.write_text(GOOD + "\ndef observation(agent_id, obs):\n    return obs * 2\n")
    try:
        mod = candidate.load_candidate(str(path))
    finally:
        candidate.unblock_network()
    env = candidate.make_wrapper_class(object)(_FakeEnv(), mod)
    obs, _ = env.reset()
    assert np.all(obs["agent_0"] == 0)
    obs, rew, *_ = env.step({})
    assert np.all(obs["agent_1"] == 2) and rew["agent_0"] == pytest.approx(0.99)
    assert env.config == {"x": 1}  # delegated
    bad = type("M", (), {"observation": staticmethod(lambda a, o: o[:1]), "reward": None})
    with pytest.raises(ValueError):
        candidate.make_wrapper_class(object)(_FakeEnv(), bad).reset()


def test_extension_fields_follow_the_candidate(tmp_path, monkeypatch):
    path = tmp_path / "c.py"
    path.write_text(GOOD + "\nclass LearnerMixin:\n    pass\n")
    monkeypatch.setenv(candidate.ENV_VAR, str(path))
    try:
        fields = candidate._build()
    finally:
        candidate.unblock_network()
    assert "env_wrapper" in fields and "learner_mixin" in fields and "algorithms" not in fields
    monkeypatch.delenv(candidate.ENV_VAR)
    assert candidate._build() == {}
    with pytest.raises(ValueError):
        candidate.validate({"sha256": "x"}, None)


# --------------------------------------------------------------------------- LLM backends


def _deepseek_reply(text="IDEA: x", tin=1000, tout=500):
    return {
        "choices": [{"message": {"content": text}}],
        "usage": {"prompt_tokens": tin, "completion_tokens": tout},
    }


def test_deepseek_prices_calls_and_enforces_the_cap():
    sent = []

    def post(url, payload, headers, timeout):
        sent.append((url, payload, headers))
        return _deepseek_reply()

    meter = llm.SpendMeter(cap_usd=1.0)
    api = llm.DeepSeekAPI(
        meter, {"price_in": 1.0, "price_out": 2.0}, post, {"DEEPSEEK_API_KEY": "k"}
    )
    comp = api.complete("hello", "sys")
    assert comp.cost_usd == pytest.approx((1000 * 1.0 + 500 * 2.0) / 1e6)
    assert sent[0][2]["Authorization"] == "Bearer k"
    assert sent[0][1]["messages"][0] == {"role": "system", "content": "sys"}
    meter.spent_usd = 0.999
    with pytest.raises(llm.BudgetExhausted):
        api.complete("hello")
    assert len(sent) == 1  # refused before sending
    with pytest.raises(llm.LLMError):
        llm.DeepSeekAPI(llm.SpendMeter(None), {}, post, {}).complete("x")


def test_deepseek_http_errors():
    def post402(*a):
        raise urllib.error.HTTPError("u", 402, "pay", {}, io.BytesIO(b""))

    def post500(*a):
        raise urllib.error.HTTPError("u", 500, "err", {}, io.BytesIO(b""))

    env = {"DEEPSEEK_API_KEY": "k"}
    with pytest.raises(llm.BudgetExhausted):
        llm.DeepSeekAPI(llm.SpendMeter(None), {}, post402, env).complete("x")
    with pytest.raises(llm.LLMError):
        llm.DeepSeekAPI(llm.SpendMeter(None), {}, post500, env).complete("x")
    with pytest.raises(llm.LLMError):
        llm.DeepSeekAPI(llm.SpendMeter(None), {}, lambda *a: {"bad": 1}, env).complete("x")


def _proc(code=0, out="", err=""):
    return subprocess.CompletedProcess([], code, out, err)


def test_architect_strips_paid_api_credentials_and_runs_in_an_empty_dir():
    seen = {}

    def run(cmd, **kw):
        seen.update(cmd=cmd, **kw)
        return _proc(0, json.dumps({"result": "IDEA: y", "is_error": False}))

    environ = {"ANTHROPIC_API_KEY": "secret", "ANTHROPIC_AUTH_TOKEN": "t", "PATH": "/bin"}
    comp = llm.ClaudeCodeArchitect(run=run, environ=environ).complete("p", "s")
    assert comp.text == "IDEA: y"
    assert "ANTHROPIC_API_KEY" not in seen["env"] and "ANTHROPIC_AUTH_TOKEN" not in seen["env"]
    assert seen["env"]["PATH"] == "/bin"
    assert seen["cmd"][:2] == ["claude", "-p"] and "--append-system-prompt" in seen["cmd"]
    assert seen["input"] == "p" and "p" not in seen["cmd"]
    assert not os.path.exists(seen["cwd"])  # cleaned up


@pytest.mark.parametrize(
    "proc",
    [
        _proc(1, "", "Claude AI usage limit reached|1700000000"),
        _proc(
            0,
            json.dumps({"is_error": True, "result": "You've hit your usage limit. Resets at 5pm"}),
        ),
    ],
)
def test_architect_quota_pauses(proc):
    with pytest.raises(llm.QuotaPaused):
        llm.ClaudeCodeArchitect(run=lambda cmd, **kw: proc, environ={}).complete("p")


def test_architect_other_failures_are_errors():
    with pytest.raises(llm.LLMError):
        llm.ClaudeCodeArchitect(run=lambda c, **k: _proc(2, "", "boom"), environ={}).complete("p")

    def timeout(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 1)

    with pytest.raises(llm.LLMError):
        llm.ClaudeCodeArchitect(run=timeout, environ={}).complete("p")


def test_a_long_architect_prompt_goes_on_stdin():
    # Linux caps one argument at 128 KiB; a prompt in argv raised OSError and stopped the loop
    # (#29). It now goes on stdin, and an OSError from starting the process is an LLMError.
    seen = {}

    def run(cmd, **kw):
        assert max(len(a) for a in cmd) < 128 * 1024
        seen.update(kw)
        return _proc(0, json.dumps({"result": "ok", "is_error": False}))

    prompt = "x" * 200_000
    assert llm.ClaudeCodeArchitect(run=run, environ={}).complete(prompt).text == "ok"
    assert seen["input"] == prompt

    def e2big(cmd, **kw):
        raise OSError(7, "Argument list too long")

    with pytest.raises(llm.LLMError, match="could not start"):
        llm.ClaudeCodeArchitect(run=e2big, environ={}).complete("p")


def test_dsh_refuses_until_configured_and_extractors():
    with pytest.raises(llm.LLMError):
        llm.DshMutator().complete("x")
    text = "IDEA: a\n```python\nx=1\n```\nthen\n```python\nx=2\n```"
    assert llm.extract_code(text) == "x=2\n"
    assert llm.extract_idea(text) == "a"
    assert llm.extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    for bad in ("no code", "```json\n{bad\n```"):
        with pytest.raises(llm.LLMError):
            (llm.extract_json if "json" in bad else llm.extract_code)(bad)
    with pytest.raises(ValueError):
        llm.build("mutator", {"driver": "nope"}, llm.SpendMeter(None))


# --------------------------------------------------------------------------- the real-LLM lock
# Phase 4 refuses every real LLM backend until candidate runs have OS-level isolation (#23, #26).


REAL_DRIVERS = [
    ("mutator", {}),
    ("mutator", {"driver": "api"}),
    ("mutator", {"driver": "dsh", "dsh_command": ["echo"]}),
    ("architect", {}),
    ("architect", {"driver": "claude_code"}),
]


@pytest.mark.parametrize("role,settings", REAL_DRIVERS)
def test_build_refuses_every_real_backend_while_locked(role, settings):
    assert llm.REAL_BACKENDS_LOCKED is True
    with pytest.raises(llm.IsolationRequired) as exc:
        llm.build(role, settings, llm.SpendMeter(None))
    msg = str(exc.value)
    assert "#26" in msg and "#23" in msg and "REAL_BACKENDS_LOCKED" in msg


def test_build_still_makes_the_disabled_architect_while_locked():
    backend = llm.build("architect", {"driver": "none"}, llm.SpendMeter(None))
    assert isinstance(backend, llm.ScriptedLLM)


def test_real_backends_built_directly_refuse_their_real_transport():
    def boom(*a, **k):  # pragma: no cover - must never be reached
        raise AssertionError("a real transport was reached")

    with pytest.raises(llm.IsolationRequired):
        llm.DeepSeekAPI(llm.SpendMeter(None), {}, environ={"DEEPSEEK_API_KEY": "k"}).complete("x")
    with pytest.raises(llm.IsolationRequired):
        llm.ClaudeCodeArchitect(environ={}).complete("x")
    with pytest.raises(llm.IsolationRequired):
        llm.DshMutator(["echo", "hi"]).complete("x")


def test_unlocking_restores_the_real_backends(monkeypatch):
    monkeypatch.setattr(llm, "REAL_BACKENDS_LOCKED", False)
    assert isinstance(llm.build("mutator", {}, llm.SpendMeter(None)), llm.DeepSeekAPI)
    assert isinstance(llm.build("architect", {}, llm.SpendMeter(None)), llm.ClaudeCodeArchitect)


def test_phase4_run_is_refused_even_with_the_sanity_gate_open(tmp_path, monkeypatch, capsys):
    root = str(tmp_path / "locked")
    loop_mod.Loop.init(root, "fixed", dict(SMALL, islands=1, children_per_island=2))
    with pytest.raises(llm.IsolationRequired):
        loop_mod.Loop(root)
    from cda_rsi import sanity_gate

    monkeypatch.setattr(sanity_gate, "guard", lambda what: 0)  # an open (or overridden) gate
    assert phase4.main(["run", "--out", root]) == phase4.EXIT_LOCKED
    assert "#26" in capsys.readouterr().err


# --------------------------------------------------------------------------- proposer


def test_default_proposer_is_valid_and_operators_follow_roles():
    p = proposer.validate(proposer.default())
    rng = np.random.default_rng(0)
    picks = {proposer.pick_operator(p, rng, ["mutator"])["role"] for _ in range(50)}
    assert picks == {"mutator"}
    assert proposer.pick_operator(p, rng, []) is None
    prompt = proposer.mutation_prompt(
        p,
        p["operators"][0],
        {"id": "c1", "fitness": 0.01},
        "x = 1",
        [({"id": "c2", "fitness": None}, "y")],
    )
    assert "PARENT c1" in prompt and "+1.0000%" in prompt and "INSPIRATION c2" in prompt


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: p.update(extra=1),
        lambda p: p.update(system=""),
        lambda p: p.update(operators=[]),
        lambda p: p["operators"].append(dict(p["operators"][0])),
        lambda p: p["operators"][0].update(role="oracle"),
        lambda p: p["operators"][0].update(weight=-1),
        lambda p: [op.update(weight=0) for op in p["operators"]],
        lambda p: p["selection"].update(p_best=2),
        lambda p: p["selection"].update(top_k=1.5),
        lambda p: p["selection"].pop("temperature"),
    ],
)
def test_invalid_proposers_refused(mutate):
    p = proposer.default()
    mutate(p)
    with pytest.raises(proposer.InvalidProposer):
        proposer.validate(p)


# --------------------------------------------------------------------------- islands and HGM


def _state(fits, islands_=None):
    cands = {f"c{i}": {"id": f"c{i}", "fitness": f, "status": "scored"} for i, f in enumerate(fits)}
    return {"candidates": cands, "islands": islands_ or [list(cands)]}


def test_parent_selection_greedy_and_exploring():
    st = _state([0.0, 0.03, 0.01, None])
    m = islands.members(st, 0)
    greedy = {"p_best": 1.0, "temperature": 1e-4, "top_k": 2, "inspirations": 1}
    rng = np.random.default_rng(0)
    assert {islands.select_parent(m, greedy, rng)["id"] for _ in range(20)} == {"c1"}
    explore = dict(greedy, p_best=0.0)
    seen = {islands.select_parent(m, explore, rng)["id"] for _ in range(200)}
    assert seen == {"c0", "c1", "c2"}  # never the unscored one
    assert [c["id"] for c in islands.inspirations(m, "c1", 2)] == ["c2", "c0"]
    assert islands.select_parent([], greedy, rng) is None


def test_migrate_and_reset():
    st = _state([0.0, 0.05, 0.02, -0.01], [["c0", "c1"], ["c2"], ["c3"]])
    moves = islands.migrate(st)
    assert ("c1", 0, 1) in moves and ("c2", 1, 2) in moves and "c1" in st["islands"][1]
    st = _state([0.0, 0.05, 0.02, -0.01], [["c0", "c1"], ["c2"], ["c3"]])
    losers = islands.reset(st, np.random.default_rng(0))
    assert losers == [2]  # the worst of three
    assert st["islands"][2][0] in ("c1", "c2")


def test_clade_metaproductivity_rewards_descendants():
    st = {
        "proposers": {
            "p0": {"id": "p0", "parent": None},
            "p1": {"id": "p1", "parent": "p0"},
            "p2": {"id": "p2", "parent": "p0"},
            "p3": {"id": "p3", "parent": "p1"},
        },
        "root_proposer": "p0",
        "candidates": {"s": {"id": "s", "fitness": 0.0, "status": "scored", "parent": None}},
    }
    # p3 (a child of p1) writes winners, p2 writes losers and a rejected child.
    for i in range(6):
        st["candidates"][f"w{i}"] = {
            "id": f"w{i}",
            "parent": "s",
            "fitness": 0.01,
            "status": "scored",
            "proposer": "p3",
            "operator": "tweak",
        }
        st["candidates"][f"l{i}"] = {
            "id": f"l{i}",
            "parent": "s",
            "fitness": -0.01,
            "status": "scored",
            "proposer": "p2",
            "operator": "tweak",
        }
    st["candidates"]["r"] = {
        "id": "r",
        "parent": "s",
        "status": "rejected",
        "proposer": "p2",
        "operator": "loss",
    }
    assert meta.clade(st, "p1") == ["p1", "p3"]
    assert meta.clade_counts(st, "p1") == {"wins": 6, "losses": 0}
    assert meta.clade_counts(st, "p2") == {"wins": 0, "losses": 7}
    rng = np.random.default_rng(0)
    picks = [meta.choose(st, rng, True) for _ in range(200)]
    assert picks.count("p2") < picks.count("p1") + picks.count("p3")
    assert meta.choose(st, rng, False) == "p0"
    ops = meta.operator_stats(st, "p2")
    assert ops["loss"]["rejected_or_failed"] == 1 and ops["tweak"]["win_share"] == 0.0


# --------------------------------------------------------------------------- the loop


def fake_evaluate(score_of):
    calls = []

    def evaluate(source_path, run_dir, seeds, tier):
        calls.append((os.path.basename(os.path.dirname(source_path)), tier, tuple(seeds)))
        with open(source_path) as fh:
            src = fh.read()
        f = score_of(src)
        return {"fitness": f, "per_seed": [f + 0.001 * s for s in seeds], "status": "scored"}

    evaluate.calls = calls
    return evaluate


def lr_score(src):
    """Fitness rises as lr nears 1e-4: a landscape the scripted LLM can climb."""
    tree = guard.check_source(src)
    lr = guard.literal_overrides(tree).get("lr", 1e-3)
    return -abs(np.log10(lr) + 4) * 0.01


def climbing_llm(role="mutator"):
    def fn(prompt):
        import re

        m = re.search(r'"lr": ([0-9.e-]+)', prompt)
        lr = float(m.group(1)) if m else 1e-3
        return answer(f'TRAIN_OVERRIDES = {{"lr": {lr * 0.7:.3g}}}\n', f"lr {lr * 0.7:.3g}")

    return llm.ScriptedLLM(fn=fn, role=role)


SMALL = {
    "islands": 2,
    "children_per_island": 2,
    "promote_top": 1,
    "migrate_every": 2,
    "reset_every": 0,
    "self_edit_every": 1,
    "screen_seeds": [0],
    "standard_seeds": [0, 1],
}


def test_loop_climbs_archives_and_resumes(tmp_path):
    root = str(tmp_path / "fixed")
    loop_mod.Loop.init(root, "fixed", SMALL)
    ev = fake_evaluate(lr_score)
    lp = loop_mod.Loop(
        root, {"mutator": climbing_llm(), "architect": climbing_llm("architect")}, ev
    )
    assert lp.run(3) == "done"
    st = lp.state
    assert st["generation"] == 3
    assert len(st["candidates"]) == 1 + 3 * 2 * 2
    assert all(c["status"] == "scored" for c in st["candidates"].values())
    s = loop_mod.summary(st)
    assert s["best"]["fitness_standard"] > st["candidates"]["c0000"]["fitness_standard"]
    # Lineage is recorded and every child is a commit.
    child = st["candidates"]["c0001"]
    assert (
        child["parent"] == "c0000"
        and child["proposer"] == "p0000"
        and child["idea"].startswith("lr")
    )
    assert lp.archive.commits() == 1 + 1 + 12  # proposer + seed + children
    # Resume from disk.
    lp2 = loop_mod.Loop(root, lp.backends, ev)
    assert lp2.state["generation"] == 3 and lp2.run(1) == "done" and lp2.state["generation"] == 4


def test_a_re_freeze_during_the_run_stops_the_loop(tmp_path, monkeypatch):
    # A candidate that rewrites an evaluator file and FROZEN.sha256 together passes
    # `freeze.verify()`; the digest pinned at `init` catches it (#25).
    root = str(tmp_path / "pin")
    st = loop_mod.Loop.init(root, "fixed", SMALL)
    assert st["evaluator_digest"] == freeze.verify()
    inner = fake_evaluate(lr_score)

    def tampering(*a):
        monkeypatch.setattr(freeze, "verify", lambda: "0" * 64)
        return inner(*a)

    lp = loop_mod.Loop(
        root, {"mutator": climbing_llm(), "architect": climbing_llm("architect")}, tampering
    )
    with pytest.raises(freeze.EvaluatorChanged, match="pinned"):
        lp.run(1)
    assert lp.state["candidates"]["c0000"]["fitness"] is None


def test_rejected_and_failed_children_are_archived(tmp_path):
    root = str(tmp_path / "a")
    loop_mod.Loop.init(root, "fixed", dict(SMALL, islands=1, children_per_island=3))
    answers = [answer("import os\n"), "no code here", llm.LLMError("network")]
    shared = llm.ScriptedLLM(answers)
    lp = loop_mod.Loop(root, {"mutator": shared, "architect": shared}, fake_evaluate(lr_score))
    lp.generation()
    by = {c["id"]: c for c in lp.state["candidates"].values() if c["id"] != "c0000"}
    assert sorted(c["status"] for c in by.values()) == ["failed", "rejected", "rejected"]
    assert any("import of 'os'" in c["reason"] for c in by.values())
    for c in by.values():
        assert c["id"] not in lp.state["islands"][0]
        assert not os.path.exists(lp.archive.source_path(c["id"]))


def test_quota_pauses_architect_and_mutator_continues(tmp_path):
    root = str(tmp_path / "p")
    cfg = dict(SMALL, islands=1, children_per_island=4)
    loop_mod.Loop.init(root, "fixed", cfg, proposer_doc=_architect_only_then_mutator())
    t = [1000.0]
    arch = llm.ScriptedLLM([llm.QuotaPaused("usage limit reached")], role="architect")
    lp = loop_mod.Loop(
        root,
        {"mutator": climbing_llm(), "architect": arch},
        fake_evaluate(lr_score),
        clock=lambda: t[0],
    )
    assert lp.generation() == "done"
    assert lp.state["architect_paused_until"] == 1000.0 + 3600.0
    roles = [c["role"] for c in lp.state["candidates"].values() if c.get("role")]
    assert roles and set(roles) == {"mutator"}
    assert len(arch.prompts) == 1  # not retried while paused
    t[0] += 4000
    assert lp.architect_available()


def test_quota_stops_the_run_when_mutator_may_not_continue(tmp_path):
    root = str(tmp_path / "s")
    loop_mod.Loop.init(
        root,
        "fixed",
        dict(SMALL, islands=1, mutator_during_pause=False),
        proposer_doc=_architect_only_then_mutator(mutator_weight=0),
    )
    arch = llm.ScriptedLLM([llm.QuotaPaused("limit")], role="architect")
    lp = loop_mod.Loop(
        root, {"mutator": climbing_llm(), "architect": arch}, fake_evaluate(lr_score)
    )
    assert lp.run(2) == "paused" and lp.state["generation"] == 0
    assert phase4.main(["status", "--out", root]) == 0


def _architect_only_then_mutator(mutator_weight=1.0):
    p = proposer.default()
    for op in p["operators"]:
        op["weight"] = 100.0 if op["role"] == "architect" else 0.0
    p["operators"][0]["weight"] = mutator_weight
    return p


def test_mutator_cap_stops_proposals_for_the_generation(tmp_path):
    root = str(tmp_path / "c")
    loop_mod.Loop.init(
        root, "fixed", dict(SMALL, islands=1, children_per_island=5, mutator_cap_usd=0.25)
    )
    meter = llm.SpendMeter(0.25)
    mut = climbing_llm()
    mut.cost_usd, mut.meter = 0.1, meter
    lp = loop_mod.Loop(
        root,
        {"mutator": mut, "architect": llm.ScriptedLLM([llm.QuotaPaused("x")], role="architect")},
        fake_evaluate(lr_score),
        meter=meter,
    )
    lp.generation()
    assert len(mut.prompts) == 2
    assert lp.state["spend"][-1]["usd"] == pytest.approx(0.2)
    assert any(e["kind"] == "mutator_cap" for e in lp.state["events"])


def test_self_edit_adds_a_valid_proposer_and_refuses_a_bad_one(tmp_path):
    root = str(tmp_path / "se")
    loop_mod.Loop.init(root, "self_edit", dict(SMALL, islands=1, children_per_island=1))
    new = proposer.default()
    new["notes"] = "lower lr works"
    replies = iter(
        [f"IDEA: note it\n```json\n{json.dumps(new)}\n```", "```json\n{\"system\": 1}\n```"]
    )

    def arch_fn(prompt):
        return (
            next(replies) if "PROPOSER" in prompt else answer('TRAIN_OVERRIDES = {"lr": 0.0002}\n')
        )

    lp = loop_mod.Loop(
        root,
        {"mutator": climbing_llm(), "architect": llm.ScriptedLLM(fn=arch_fn, role="architect")},
        fake_evaluate(lr_score),
    )
    lp.run(2)
    assert [e["status"] for e in lp.state["self_edits"]] == ["accepted", "invalid"]
    assert lp.state["proposers"]["p0001"]["parent"] == "p0000"
    assert lp.archive.read_proposer("p0001")["notes"] == "lower lr works"
    assert (
        "OPERATOR STATISTICS" in [p for p in lp.backends["architect"].prompts if "PROPOSER" in p][0]
    )


def test_fixed_arm_never_self_edits(tmp_path):
    root = str(tmp_path / "f")
    loop_mod.Loop.init(root, "fixed", dict(SMALL, islands=1, children_per_island=1))
    lp = loop_mod.Loop(
        root,
        {"mutator": climbing_llm(), "architect": climbing_llm("architect")},
        fake_evaluate(lr_score),
    )
    lp.run(3)
    assert lp.state["self_edits"] == [] and list(lp.state["proposers"]) == ["p0000"]


def test_init_refuses_bad_inputs(tmp_path):
    with pytest.raises(ValueError):
        loop_mod.Loop.init(str(tmp_path / "x"), "other")
    with pytest.raises(KeyError):
        loop_mod.Loop.init(str(tmp_path / "y"), "fixed", {"nope": 1})
    with pytest.raises(guard.GuardRejected):
        loop_mod.Loop.init(str(tmp_path / "z"), "fixed", seed_source="import os\n")
    loop_mod.Loop.init(str(tmp_path / "w"), "fixed")
    with pytest.raises(FileExistsError):
        loop_mod.Loop.init(str(tmp_path / "w"), "fixed")
    with pytest.raises(FileNotFoundError):
        loop_mod.Loop(str(tmp_path / "none"))


def test_archive_without_git(tmp_path):
    arc = archive.Archive(str(tmp_path), use_git=False)
    arc.write_candidate({"id": "c1", "status": "pending"}, "x = 1\n", "p", "r")
    assert arc.read_source("c1") == "x = 1\n" and arc.commits() == 0


# --------------------------------------------------------------------------- sandbox


def test_sandbox_overrides_and_command(tmp_path):
    ov = sandbox.overrides_for(GOOD, "abc")
    assert ov["lr"] == 0.0003 and ov["terminal_valuation"] == "settlement"
    assert ov["extensions_enabled"] == ["rsi_evolved"]
    assert ov["extension_settings"]["rsi_evolved"] == {"sha256": "abc"}
    cmd = sandbox.command(0, "/r", {"agents": 4, "max_step": 512, "iters": 4}, 2, "/c.json", False)
    assert "gym_continuousDoubleAuction.train.train" in cmd and "/c.json" in cmd


def test_sandbox_train_sets_env_limits_and_strips_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "k")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    # Not on any list the sandbox knew of: the child's environment is an allowlist (#25).
    monkeypatch.setenv("GH_TOKEN", "k")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "k")
    monkeypatch.setenv("CDA_API_KEY", "k")
    monkeypatch.setenv("RAY_TMPDIR", "/tmp/r")
    src = tmp_path / "c.py"
    src.write_text(GOOD)
    seen = {}

    def runner(cmd, **kw):
        seen.update(kw)
        os.makedirs(os.path.join(kw["cwd"], "train", "chkpt", "iter_000004"), exist_ok=True)
        return _proc(0)

    res = sandbox.train(
        str(src),
        str(tmp_path / "run"),
        0,
        {"agents": 4, "max_step": 512, "iters": 4},
        runner=runner,
    )
    assert res["exit"] == 0 and res["checkpoint"].endswith("iter_000004")
    env = seen["env"]
    assert env[candidate.ENV_VAR] == str(src) and env["CDA_RSI_SANDBOX"] == "1"
    assert "DEEPSEEK_API_KEY" not in env and "ANTHROPIC_API_KEY" not in env
    assert "GH_TOKEN" not in env and "AWS_SECRET_ACCESS_KEY" not in env
    assert "CDA_API_KEY" not in env and env["RAY_TMPDIR"] == "/tmp/r" and "PATH" in env
    assert callable(seen["preexec_fn"]) and seen["timeout"] == sandbox.DEFAULT_LIMITS["wall_s"]
    cfg = json.load(open(tmp_path / "run" / "train_overrides.json"))
    assert cfg["overrides"]["extension_settings"]["rsi_evolved"]["sha256"] == candidate.sha256_file(
        str(src)
    )


@pytest.mark.skipif(
    not sandbox.limits_supported(), reason="no resource limits here: the sandbox refuses (#36)"
)
def test_sandbox_limits_apply_in_a_child_process(tmp_path):
    # A child that writes past the file-size cap is stopped by the kernel.
    proc = subprocess.run(
        ["python", "-c", "open('big','wb').write(b'x' * 3 * 2**20)"],
        cwd=tmp_path,
        preexec_fn=sandbox._limit_fn({"file_mb": 1, "cpu_s": 30, "memory_gb": 0}),
        capture_output=True,
    )
    assert proc.returncode != 0


def test_the_sandbox_refuses_to_start_where_it_has_no_limits(tmp_path, monkeypatch):
    # Windows has no resource.setrlimit / preexec_fn: a candidate must not run unlimited (#36).
    monkeypatch.setattr(sandbox.os, "name", "nt")
    assert not sandbox.limits_supported()
    src = tmp_path / "c.py"
    src.write_text(GOOD)
    ran = []
    with pytest.raises(sandbox.SandboxUnsupported):
        sandbox.train(str(src), str(tmp_path / "run"), 0, {}, runner=lambda *a, **k: ran.append(a))
    assert not ran and not (tmp_path / "run").exists()
    stopped, why = redteam._attack_cpu()
    assert stopped and "refuses to start" in why


def test_rays_object_store_is_kept_under_the_file_size_cap(tmp_path):
    # Ray backs its object store with one /dev/shm file of 30% of RAM; over RLIMIT_FSIZE the
    # raylet dies and every candidate run failed at ray.init on a 16 GB machine.
    src = tmp_path / "c.py"
    src.write_text(GOOD)
    seen = {}

    def runner(cmd, **kw):
        seen.update(kw)
        return subprocess.CompletedProcess(cmd, 1)

    sandbox.train(str(src), str(tmp_path / "run"), 0, noise_floor.TIERS["screen"], runner=runner)
    cap = int(seen["env"][sandbox.RAY_STORE_CAP])
    assert 0 < cap < sandbox.DEFAULT_LIMITS["file_mb"] * 2**20
    assert sandbox.object_store_env({"file_mb": 0}, {}) == {}
    assert sandbox.object_store_env({"file_mb": 8}, {sandbox.RAY_STORE_CAP: "100"}) == {}


@pytest.mark.skipif(
    not os.environ.get("CDA_RSI_TRAIN") or not sandbox.limits_supported(),
    reason="trains: set CDA_RSI_TRAIN=1 (POSIX only)",
)
def test_a_candidate_trains_one_iteration_under_the_default_limits(tmp_path):
    src = tmp_path / "c.py"
    src.write_text(GOOD)
    tier = {"agents": 4, "max_step": 64, "iters": 1}
    res = sandbox.train(str(src), str(tmp_path / "run"), 0, tier, limits={"wall_s": 900})
    assert res["exit"] == 0 and res["checkpoint"], (tmp_path / "run" / "train.log").read_text()


def test_a_candidate_with_crlf_line_endings_matches_its_file_hash(tmp_path):
    # Written on Windows (or checked out with autocrlf): the hash is of the bytes on disk (#36).
    path = tmp_path / "c.py"
    path.write_bytes(GOOD.replace("\n", "\r\n").encode())
    try:
        mod = candidate.load_candidate(str(path), candidate.sha256_file(str(path)))
        assert mod.TRAIN_OVERRIDES == {"lr": 0.0003}
    finally:
        candidate.unblock_network()


def test_sandbox_evaluate_fitness_and_failures(tmp_path):
    def train_ok(src, rd, seed, tier, trained, limits):
        return {"exit": 0, "checkpoint": f"/ck/{seed}"}

    def score(ck, label, workers):
        s = int(ck.rsplit("/", 1)[1])
        return [
            {"score": 0.01 * (s + 1), "status": "ok"},
            {"score": 0.01 * (s + 1), "status": "ok"},
        ]

    res = sandbox.evaluate(
        "c.py", str(tmp_path), [0, 1], "screen", score_fn=score, train_fn=train_ok
    )
    assert res["status"] == "scored" and res["fitness"] == pytest.approx(0.015)
    res = sandbox.evaluate(
        "c.py",
        str(tmp_path),
        [0],
        "screen",
        score_fn=score,
        train_fn=lambda *a: {"exit": 1, "checkpoint": None},
    )
    assert res["status"] == "failed" and res["fitness"] is None
    res = sandbox.evaluate(
        "c.py",
        str(tmp_path),
        [0],
        "screen",
        score_fn=lambda *a: [{"score": 0.1, "status": "rejected"}],
        train_fn=train_ok,
    )
    assert res["status"] == "rejected"


# --------------------------------------------------------------------------- report


def test_report_compares_arms(tmp_path):
    out = {}
    for arm in ("fixed", "self_edit"):
        root = str(tmp_path / arm)
        loop_mod.Loop.init(root, arm, dict(SMALL, islands=1, children_per_island=2))
        lp = loop_mod.Loop(
            root,
            {"mutator": climbing_llm(), "architect": climbing_llm("architect")},
            fake_evaluate(lr_score),
        )
        lp.run(2)
        out[arm] = root
    assert (
        phase4.main(
            ["report", "--runs", out["fixed"], out["self_edit"], "--out", str(tmp_path / "r")]
        )
        == 0
    )
    rep = json.load(open(tmp_path / "r" / phase4.REPORT_JSON))
    f = rep["arms"]["fixed"]
    assert f["improvement"] > 0 and f["rate_per_generation"] is not None
    assert f["accept"] is not None and rep["self_edit_vs_fixed"]["improvement"] is not None
    assert rep["noise_floor"]["provisional"] is True
    md = open(tmp_path / "r" / phase4.REPORT_MD).read()
    assert "RQ4" in md and "| fixed |" in md
    assert phase4.slope([None, 1.0, 2.0, 3.0]) == pytest.approx(1.0)
    assert phase4.slope([None, 1.0]) is None


# --------------------------------------------------------------------------- gym-CDA


def test_gym_cda_accepts_the_candidate_run_and_builds_its_wrapper(tmp_path, monkeypatch):
    """The sandbox's config through gym-CDA's own TrainConfig and extension resolution, and the
    candidate's env wrapper around a real env (no training)."""
    from gym_continuousDoubleAuction.train import extensions
    from gym_continuousDoubleAuction.train.config import TrainConfig

    from cda_rsi import noise_floor
    from cda_rsi.evaluator import play

    src = tmp_path / "c.py"
    src.write_text(GOOD)
    sha = candidate.sha256_file(str(src))
    monkeypatch.setenv(candidate.ENV_VAR, str(src))
    monkeypatch.delattr(candidate, "EXTENSION", raising=False)
    extensions.available.cache_clear()
    path = noise_floor.write_config(sandbox.overrides_for(GOOD, sha), str(tmp_path / "c.json"))
    try:
        cfg = TrainConfig.from_json(path)
        assert cfg.lr == 0.0003
        resolved = extensions.validate(cfg)
        assert resolved[candidate.NAME]["sha256"] == sha
        ext = extensions.load(candidate.NAME)
        assert ext.env_wrapper is not None and ext.learner_mixin is None
        env = play.make_env({"max_step": 8, "num_of_agents": 2})
        wrapped = extensions.wrap_env(env, [candidate.NAME], {candidate.NAME: {"sha256": sha}})
        obs, _ = wrapped.reset(seed=0)
        acts = {a: wrapped.get_action_space(a).sample() for a in wrapped.agents}
        _, rew, *_ = wrapped.step(acts)
        assert set(rew) <= set(wrapped.possible_agents)
    finally:
        candidate.unblock_network()
        monkeypatch.delattr(candidate, "EXTENSION", raising=False)


def test_the_report_takes_its_sigma_from_a_noise_floor_report(tmp_path):
    """#32: `report --noise-floor` quotes the measured sigma; without it, the labelled placeholder."""
    path = tmp_path / "noise_floor.json"
    path.write_text(json.dumps({"runs": 16, "sigma_seed": 0.0141, "regimes": ["exo_settlement"]}))
    measured = phase4.report([], floor=noise_floor.floor_from(str(path)))["noise_floor"]
    assert measured["sigma"] == 0.0141 and measured["provisional"] is False
    assert "Provisional" not in phase4.render(phase4.report([], floor=measured))
    placeholder = phase4.report([])["noise_floor"]
    assert placeholder["sigma"] == phase4.PLACEHOLDER_SIGMA and placeholder["provisional"] is True
    assert "Provisional" in phase4.render(phase4.report([]))
