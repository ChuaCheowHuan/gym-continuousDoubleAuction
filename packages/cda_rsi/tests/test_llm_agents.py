"""LLM agents (milestones M1 and M2): the external seat, transcripts, the bots and their vetting."""

from __future__ import annotations

import json
import os

import numpy as np
import pytest

from cda_rsi.curriculum import extension
from cda_rsi.curriculum import state as S
from cda_rsi.evaluator import opponents, panel as P, play, score as score_mod
from cda_rsi.llm_agents import (
    __main__ as cli,
    backends,
    botguard,
    config as C,
    curriculum as LC,
    fingerprint as F,
    harness,
    intents as I,
    prompts,
    seats,
    stance,
    transcript as T,
    transport as tp,
    view as V,
)
from cda_rsi.llm_agents.child import BotHandler, LLMHandler

SMALL_ENV = {
    "num_of_agents": 4,
    "max_step": 48,
    "episode_length_mode": "fixed",
    "init_cash": 1000000,
    "tick_size": 1,
    "initial_price_min": 50,
    "initial_price_max": 50,
    "mkt_max_size": 10,
    "limit_size_multiple": 2,
}

PASS_BOT = """
class Bot:
    def reset(self, seed):
        pass

    def act(self, view):
        return {"action": "pass"}
"""

RANDOM_BOT = """
import numpy as np


class Bot:
    def reset(self, seed):
        self.rng = np.random.default_rng(seed)

    def act(self, view):
        r = self.rng.random()
        if r < 0.4:
            return {"action": "buy", "order": "limit", "ticks": 1}
        if r < 0.8:
            return {"action": "sell", "order": "limit", "ticks": 1}
        return {"action": "buy" if r < 0.9 else "sell", "order": "market"}
"""


def _bot(tmp_path, body, name="bot"):
    path = tmp_path / f"{name}.py"
    path.write_text(body)
    return str(path), botguard.sha256(body)


def _fake(name, **kw):
    return {"kind": "fake", "fake": name, **kw}


def _panel_tasks(candidate, opponent, regimes, episodes):
    panel = P.load_panel()
    return [
        t
        for t in score_mod.tasks_for(candidate, panel, "validation")
        if t["labels"]["opponent"] == opponent
        and t["labels"]["regime"] in regimes
        and t["labels"]["episode"] < episodes
    ]


# --------------------------------------------------------------------------- settings


def test_settings_merge_validate_and_use():
    cfg = C.merged({"step": {"act_every": 4}})
    assert cfg["step"]["act_every"] == 4 and cfg["stance"]["every"] == 64
    assert cfg["backend"]["allow_api"] is False
    with pytest.raises(ValueError, match="unknown setting"):
        C.merged({"step": {"nope": 1}})
    with pytest.raises(ValueError):
        C.merged({"stance": {"use": "sometimes"}})
    with pytest.raises(ValueError):
        C.merged({"step": {"train_share": 1.5}})
    cfg = C.merged({"step": {"use": "eval"}, "stance": {"use": "train"}})
    assert C.allows(cfg, "step", "eval") and not C.allows(cfg, "step", "train")
    assert C.allows(cfg, "stance", "train") and not C.allows(cfg, "stance", "eval")
    with pytest.raises(PermissionError):
        seats.build({"name": "x", "kind": "llm_step", "params": {}}, "train", cfg)


# --------------------------------------------------------------------------- intents


def test_intents_are_parsed_strictly():
    assert I.parse_intent({"action": "pass"}) == {"action": "pass"}
    got = I.parse_intent({"action": "buy"})
    assert got == {"action": "buy", "order": "limit", "ticks": 0, "offset": "join", "size": None}
    got = I.parse_intent({"action": "sell", "order": "market", "size": 3.0})
    assert got["size"] == 3 and got["order"] == "market"
    for bad in (
        "buy",
        {"action": "hold"},
        {"action": "buy", "price": 3},
        {"action": "buy", "ticks": -1},
        {"action": "buy", "ticks": 99},
        {"action": "buy", "size": 0},
        {"action": "buy", "size": 2.5},
        {"action": "buy", "size": True},
        {"action": "buy", "order": "stop"},
        {"action": "buy", "offset": "far"},
    ):
        with pytest.raises(I.InvalidAnswer):
            I.parse_intent(bad, ticks_max=20)
    assert I.parse_stance({"bias": "long", "half_spread": 2, "max_inventory": 40})["bias"] == "long"
    for bad in (
        {"bias": "long", "half_spread": 2},
        {"bias": "up", "half_spread": 2, "max_inventory": 4},
        {"bias": "flat", "half_spread": 9, "max_inventory": 4},
        {"bias": "flat", "half_spread": 1, "max_inventory": 400},
    ):
        with pytest.raises(I.InvalidAnswer):
            I.parse_stance(bad, 60)
    schema = I.intent_schema(20, 10)
    assert schema["additionalProperties"] is False and schema["required"] == ["action"]


def test_sizes_are_drawn_like_noise_traders_and_inventory_is_bounded():
    env = play.make_env(dict(SMALL_ENV))
    env.reset(seed=1)
    caps = V.size_caps(env)
    # At the panel's sizes a seat's market order is at most 5 contracts, a limit order 11:
    # both under the noise traders' 10 and 20.
    assert caps == {"market": 5, "limit": 11}
    from cda_rsi.evaluator.baselines import size_to_contracts

    rng = np.random.default_rng(0)
    drawn = {"market": [], "limit": []}
    for order in ("market", "limit"):
        for _ in range(400):
            a, info = I.to_action(
                env, {"action": "buy", "order": order, "size": 1}, 0, 60, caps, "noise", rng
            )
            assert size_to_contracts(env, float(a["size"][0]), order) == info["contracts"]
            drawn[order].append(info["contracts"])
    assert sorted(set(drawn["market"])) == [1, 2, 3, 4, 5]
    assert sorted(set(drawn["limit"])) == list(range(1, 12))
    # Asked sizes are clipped to the cap; the inventory limit cuts or passes.
    a, info = I.to_action(
        env, {"action": "sell", "order": "market", "size": 9}, 0, 60, caps, "asked", rng
    )
    assert info["contracts"] == 5 and int(a["category"]) == opponents.SELL_MARKET
    a, info = I.to_action(
        env, {"action": "buy", "order": "limit", "size": 9}, 57, 60, caps, "asked", rng
    )
    assert info["contracts"] == 3 and info["clamped"]
    a, info = I.to_action(env, {"action": "buy", "order": "market"}, 60, 60, caps, "asked", rng)
    assert int(a["category"]) == opponents.PASS and info["clamped"]
    a, _ = I.to_action(env, {"action": "cancel_sells"}, 0, 60, caps, "noise", rng)
    assert int(a["category"]) == opponents.SELL_CANCEL


# --------------------------------------------------------------------------- the view

PUBLIC = {
    "LOB",
    "min_tick",
    "traders",
    "t_step",
    "episode_horizon",
    "mkt_size_mul",
    "limit_size_mul",
    "min_size",
    "mark_price",
    "last_price",
    "action_spaces",
    "possible_agents",
}


class _OwnOnly:
    def __init__(self, traders, index):
        self._t, self._i = traders, index

    def __getitem__(self, i):
        if i != self._i:
            raise PermissionError("another trader's account")
        return self._t[i]


class _PublicEnv:
    def __init__(self, env, index):
        object.__setattr__(self, "_env", env)
        object.__setattr__(self, "_index", index)

    def __getattr__(self, name):
        if name not in PUBLIC:
            raise PermissionError(f"the view read env.{name}")
        if name == "traders":
            return _OwnOnly(self._env.traders, self._index)
        return getattr(self._env, name)


class _Public(opponents.Policy):
    def __init__(self, inner):
        self.inner = inner
        self.kind = inner.kind

    def reset(self, seed):
        self.inner.reset(seed)

    def act(self, env, index, obs):
        return self.inner.act(_PublicEnv(env, index), index, obs)


def test_the_view_reads_only_public_state(tmp_path):
    path, sha = _bot(tmp_path, RANDOM_BOT)
    seat = seats.BotSeat("b", path, sha, transport=None)
    seat.trace_on = True
    env = dict(P.env_for(P.load_panel(), F.training_regime(P.load_panel())), max_step=64)
    rec = play.play_episode(
        env,
        [_Public(seat), opponents.Random(), opponents.Random(), opponents.Random()],
        seed=11,
    )
    seat.close()
    assert not any(rec["invariants"].hits.values()) and seat.stats()["calls"] == 64
    # One view, checked: plain numbers only, nothing named after the hidden value.
    e = play.make_env(dict(env, num_of_agents=4))
    e.reset(seed=3)
    for _ in range(5):
        e.step({a: e.action_spaces[a].sample() for a in e.agents})
    v = V.build(_PublicEnv(e, 0), 0, V.PrintTracker(), 5, 60)
    text = json.dumps(v)
    assert "fundamental" not in text and "exogenous" not in text
    assert set(v) >= {"bids", "asks", "prints", "orders", "position", "mid", "steps_left"}
    assert len(v["bids"]) <= V.LEVELS and len(v["prints"]) <= V.PRINTS
    assert all(d >= 0 for d, _ in v["bids"] + v["asks"])
    assert all(len(p) == 4 and p[3] in (0, 1) for p in v["prints"])
    # The prompt shows the same numbers as text.
    assert "bids" in prompts.render(v) and "my orders" in prompts.render(v)


# --------------------------------------------------------------------------- transcripts


def test_transcripts_record_then_replay_and_refuse_misses(tmp_path):
    path = str(tmp_path / "t.jsonl")
    rec = T.Transcript(path, "record", "v1", "step")
    rec.bind("model@abc")
    k = rec.key("sys", "prompt 1")
    assert rec.get(k) is None
    rec.put(k, '{"action": "pass"}', None)
    rec.put(rec.key("sys", "prompt 2"), None, "timeout")
    assert rec.get(k)["answer"] == '{"action": "pass"}'
    rep = T.Transcript(path, "replay", "v1", "step")
    assert rep.model_digest == "model@abc" and rep.digest() == rec.digest()
    assert rep.get(k)["answer"] == '{"action": "pass"}'
    with pytest.raises(T.TranscriptMiss):
        rep.get(rep.key("sys", "a prompt never asked"))
    with pytest.raises(T.TranscriptMismatch):
        T.Transcript(path, "replay", "v2", "step")
    with pytest.raises(T.TranscriptMismatch):
        T.Transcript(path, "replay", "v1", "stance")
    with pytest.raises(T.TranscriptMismatch):
        T.Transcript(path, "replay", "v1", "step", model_digest="other@1")
    with pytest.raises(FileNotFoundError):
        T.Transcript(str(tmp_path / "none.jsonl"), "replay", "v1", "step")
    # The key covers the model, the prompt version and the prompt.
    assert len({T.key("a", "v1", "s", "p"), T.key("b", "v1", "s", "p")}) == 2
    assert T.key("a", "v1", "s", "p") != T.key("a", "v2", "s", "p")


# --------------------------------------------------------------------------- backends


class _Resp:
    def __init__(self, obj):
        self.body = json.dumps(obj).encode()

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_backends_local_only_and_no_api_without_permission():
    with pytest.raises(backends.ApiNotAllowed):
        backends.build({"kind": "deepseek"})
    with pytest.raises(backends.ApiNotAllowed):
        backends.build({"kind": "claude", "allow_api": False})
    with pytest.raises(NotImplementedError):
        backends.build({"kind": "openai", "allow_api": True})
    with pytest.raises(ValueError, match="loopback"):
        backends.OllamaBackend("http://example.com:11434", "m")
    with pytest.raises(ValueError, match="backend.model"):
        backends.build({"kind": "ollama", "url": "http://127.0.0.1:11434", "model": ""})
    sent = []

    def opener(req, timeout):
        sent.append((req.full_url, None if req.data is None else json.loads(req.data)))
        if req.full_url.endswith("/api/tags"):
            return _Resp({"models": [{"name": "small:4b", "digest": "d1"}]})
        return _Resp({"message": {"content": '{"action": "pass"}'}})

    b = backends.OllamaBackend("http://localhost:11434", "small:4b", opener=opener)
    assert b.identity() == {"model": "small:4b", "digest": "ollama:small:4b@d1"}
    schema = I.intent_schema()
    assert b.complete("S", "P", schema, 7) == '{"action": "pass"}'
    body = sent[-1][1]
    assert body["format"] == schema and body["stream"] is False
    assert body["options"] == {"temperature": 0, "seed": 7}
    assert [m["role"] for m in body["messages"]] == ["system", "user"]

    def down(req, timeout):
        raise ConnectionRefusedError("no server")

    with pytest.raises(backends.BackendDown):
        backends.OllamaBackend("http://127.0.0.1:1", "m", opener=down).identity()


# --------------------------------------------------------------------------- mode 1


def test_a_fake_llm_echoing_mm_tight_scores_exactly_like_mm_tight():
    """M1's go check, through the real child process and the evaluator's own play loop."""
    spec = {
        "name": "echo",
        "kind": "llm_step",
        "params": {"backend": _fake("mm_echo"), "max_position": 100000},
    }
    rec = harness.score_unofficial(
        spec, opponents=["momentum_fast"], regimes=["dial_settlement", "base"], episodes=2
    )
    assert rec["official"] is False and rec["partial"] and rec["valid"]
    assert rec["seat"]["fallbacks"] == 0 and rec["invariant_hits"] == 0
    mm = next(o for o in P.load_panel()["opponents"] if o["name"] == "mm_tight")
    ref = []
    for t in _panel_tasks(mm, "momentum_fast", ("dial_settlement", "base"), 2):
        out = P._run_task(t)
        ref.append(out["seats"][t["labels"]["candidate_seat"]]["nav_return"])
    assert [x for c in rec["cells"] for x in c["returns"]] == ref


def test_a_replayed_run_reproduces_its_score_without_the_model(tmp_path):
    path = str(tmp_path / "step.jsonl")
    params = {"backend": _fake("hashy"), "transcript": path, "transcript_mode": "record"}
    spec = {"name": "h", "kind": "llm_step", "params": params}
    cut = {"opponents": ["mm_tight"], "regimes": ["dial_settlement"], "episodes": 2}
    first = harness.score_unofficial(spec, **cut)
    assert first["seat"]["calls"] == 2 * 512 and first["seat"]["fallbacks"] == 0
    assert first["identity"]["transcript_mode"] == "record"
    # Replay with a model server that is down: no child is started, every prompt is found.
    params = {"backend": _fake("hashy", down=True), "transcript": path, "transcript_mode": "replay"}
    again = harness.score_unofficial({"name": "h", "kind": "llm_step", "params": params}, **cut)
    assert again["cells"][0]["returns"] == first["cells"][0]["returns"]
    assert again["identity"]["transcript_sha256"] == first["identity"]["transcript_sha256"]
    # Another opponent asks prompts the transcript never saw: the replay refuses.
    with pytest.raises(T.TranscriptMiss):
        harness.score_unofficial(
            {"name": "h", "kind": "llm_step", "params": params},
            opponents=["momentum_fast"],
            regimes=["dial_settlement"],
            episodes=1,
        )


def _small_play(seat, steps=24):
    env = dict(SMALL_ENV, max_step=steps)
    others = [opponents.Random(), opponents.Random(), opponents.Random()]
    return play.play_episode(env, [seat] + others, seed=5)


def test_fallbacks_timeouts_and_a_server_that_is_down(tmp_path):
    garbage = seats.StepSeat("g", _fake("garbage"), transport=None)
    _small_play(garbage)
    garbage.close()
    st = garbage.stats()
    assert st["fallbacks"] == st["calls"] == 24 and st["invalid"] and st["pass"] == 24
    # A model slower than the timeout: each call falls back to pass and is recorded as such.
    path = str(tmp_path / "slow.jsonl")
    slow = seats.StepSeat(
        "s",
        _fake("pass", delay_s=0.3),
        timeout_s=0.05,
        transcript=path,
        transcript_mode="record",
    )
    _small_play(slow, steps=4)
    slow.close()
    assert slow.timeouts == 4 and slow.stats()["fallbacks"] == 4
    rows = [json.loads(x) for x in open(path)][1:]
    assert {r["fallback"] for r in rows} == {"timeout"}
    with pytest.raises(backends.BackendDown):
        _small_play(seats.StepSeat("d", _fake("pass", down=True)), steps=2)


def test_act_every_repeats_the_last_intent():
    seat = seats.StepSeat(
        "e", _fake("mm_echo"), act_every=4, transport=tp.InProcess(LLMHandler(_fake("mm_echo")))
    )
    _small_play(seat, steps=24)
    assert seat.stats()["calls"] == 6


# --------------------------------------------------------------------------- mode 2


def test_a_stance_takes_effect_exactly_delay_steps_later():
    handler = LLMHandler(_fake("stance_cycle"))
    seat = seats.StanceSeat(
        "st", _fake("stance_cycle"), every=16, delay=8, transport=tp.InProcess(handler)
    )
    _small_play(seat, steps=48)
    assert seat.stats()["calls"] == 3 and seat.stats()["fallbacks"] == 0
    assert [t for t, _ in seat.history] == [8, 24, 40]
    assert [s["bias"] for _, s in seat.history] == ["long", "long", "long"]
    # A garbage answer keeps the stance in force.
    bad = seats.StanceSeat(
        "b",
        _fake("garbage"),
        every=8,
        delay=2,
        transport=tp.InProcess(LLMHandler(_fake("garbage"))),
    )
    _small_play(bad, steps=24)
    assert bad.history == [] and bad.stance == dict(stance.DEFAULT_STANCE)
    assert bad.stats()["fallbacks"] == 3


def test_the_stance_rule_leans_and_bands():
    rule = stance.StanceRule(refresh_every=8)
    long = {"bias": "long", "half_spread": 2, "max_inventory": 40}
    assert rule.intent(long, 0, 1) == {
        "action": "buy",
        "order": "limit",
        "ticks": 1,
        "offset": "join",
    }
    assert rule.intent(long, 0, 2)["ticks"] == 3
    assert rule.intent(long, 45, 3)["action"] == "sell"  # past the band's top (20 + 20)
    assert rule.intent(long, -5, 4)["action"] == "buy"  # below its bottom (20 - 20)
    assert rule.intent(long, 0, 8)["action"].startswith("cancel")


# --------------------------------------------------------------------------- mode 3


def test_the_bot_guard():
    assert botguard.check(PASS_BOT)
    for bad, why in (
        ("import torch\n" + PASS_BOT, "may import only"),
        ("import random\n" + PASS_BOT, "not allowed"),
        ("import itertools\n" + PASS_BOT, "may import only"),
        ("import os\n" + PASS_BOT, "not allowed"),
        ("print('hi')\n" + PASS_BOT, "top level"),
        ("X = [i for i in range(9)]\n" + PASS_BOT, "top level"),
        (PASS_BOT.replace("class Bot", "class Other"), "class Bot"),
        (PASS_BOT.replace("def act", "def other"), "lacks"),
        (PASS_BOT.replace('{"action": "pass"}', "open('x')"), "open"),
        # numpy.testing.runstring is a plain exec that hands back full builtins (#432).
        ("from numpy.testing import runstring\n" + PASS_BOT, "not allowed"),
    ):
        with pytest.raises(botguard.BotRejected, match=why):
            botguard.check(bad)
    with pytest.raises(botguard.BotRejected, match="sha256"):
        botguard.load(PASS_BOT, "0" * 64)
    assert botguard.load("import math\n" + PASS_BOT).act({}) == {"action": "pass"}


def test_a_bot_in_its_sandboxed_child(tmp_path):
    path, sha = _bot(tmp_path, RANDOM_BOT)
    seat = seats.BotSeat("r", path, sha)
    rec = _small_play(seat)
    seat.close()
    st = seat.stats()
    assert st["disqualified"] is None and st["fallbacks"] == 0 and rec["seats"][0]["trades"] > 0
    assert st["limit"] + st["market"] == 24 and st["mean_compute_ms"] < 1.0
    # A file changed after vetting does not load.
    wrong = seats.BotSeat("w", path, "0" * 64)
    _small_play(wrong, steps=4)
    assert "refused" in wrong.stats()["disqualified"] and wrong.stats()["pass"] == 4
    # A bot that raises falls back; an in-process bot is for tests only.
    boom = PASS_BOT.replace('return {"action": "pass"}', "return 1 / 0")
    bp, bs = _bot(tmp_path, boom, "boom")
    err = seats.BotSeat("e", bp, bs)
    _small_play(err, steps=4)
    err.close()
    assert err.stats()["fallbacks"] == 4 and "ZeroDivisionError" in err.stats()["errors"][0]
    with pytest.raises(ValueError, match="in-process"):
        seats.BotSeat("i", path, sha, transport=tp.InProcess(BotHandler(RANDOM_BOT, sha)))


def test_a_bot_over_its_time_budget_is_disqualified(tmp_path):
    handler = BotHandler(RANDOM_BOT, botguard.sha256(RANDOM_BOT))
    seat = seats.BotSeat(
        "slow",
        "unused",
        handler.sha256,
        budget_max_ms=-1.0,
        max_overruns=3,
        transport=tp.InProcess(handler),
        allow_inprocess=True,
    )
    _small_play(seat, steps=10)
    st = seat.stats()
    assert st["overruns"] == 3 and "over" in st["disqualified"]
    assert st["pass"] == 10  # an overrun step passes; then disqualified for the rest


def test_every_shipped_bot_passes_the_guard_and_the_manifest_matches():
    files = F.bot_files(LC.BOTS_DIR)
    assert len(files) >= 20
    for f in files:
        botguard.check(open(f).read())
    doc = json.load(open(LC.MANIFEST))
    by_file = {b["file"]: b for b in doc["bots"]}
    assert set(by_file) == {os.path.basename(f) for f in files}
    for f in files:
        assert by_file[os.path.basename(f)]["sha256"] == botguard.sha256(open(f).read())
    accepted = [b for b in doc["bots"] if b["status"] == "accepted"]
    # M2's go check: at least 12 of 20 pass the guard and are distinct by fingerprint.
    assert len(accepted) >= 12
    assert len({b["family"] for b in accepted}) >= 5
    for b in accepted:
        assert b["episodes"] == F.EPISODES and b["trades"] > 0
    members = LC.vetted_bots()
    assert [m["name"] for m in members] == [b["name"] for b in accepted]


def test_vetting_rejects_idle_and_duplicate_bots(tmp_path):
    folder = tmp_path / "bots"
    folder.mkdir()
    (folder / "a_random.py").write_text('"""Family: noise."""\n' + RANDOM_BOT)
    (folder / "b_same.py").write_text('"""Family: noise."""\n' + RANDOM_BOT)
    (folder / "c_idle.py").write_text(PASS_BOT)
    (folder / "d_bad.py").write_text("import os\n" + PASS_BOT)
    doc = F.vet(F.bot_files(str(folder)), episodes=2, max_step=64)
    status = {b["name"]: (b["status"], b.get("reason", "")) for b in doc["bots"]}
    assert status["a_random"][0] == "accepted"
    assert status["b_same"][0] == "rejected" and "duplicate of a_random" in status["b_same"][1]
    assert status["c_idle"] == ("rejected", "never trades")
    assert status["d_bad"][0] == "rejected" and status["d_bad"][1].startswith("guard")
    assert doc["bots"][0]["family"] == "noise"
    fp = doc["bots"][0]["fingerprint"]
    assert set(fp) == set(F.FEATURES) and F.distance(fp, fp) == 0.0


# --------------------------------------------------------------------------- training


def test_members_join_the_curriculum_by_share(tmp_path):
    path, sha = _bot(tmp_path, RANDOM_BOT)
    st = S.initial("x")
    st["population"] = [S.scripted_member({"name": "still", "kind": "idle"})]
    st["opponent_mix"] = [{"member": "league", "weight": 1.0}, {"member": "still", "weight": 3.0}]
    bots = [
        {"name": f"b{i}", "kind": "llm_bot", "params": {"path": path, "sha256": sha}}
        for i in range(2)
    ]
    LC.add_members(st, bots, share=0.5)
    w = dict(zip([e["member"] for e in st["opponent_mix"]], S.weights(st["opponent_mix"])))
    assert w == pytest.approx({"league": 0.125, "still": 0.375, "b0": 0.25, "b1": 0.25})
    with pytest.raises(ValueError, match="already"):
        LC.add_members(st, bots[:1])
    with pytest.raises(ValueError, match="sha256"):
        LC.member({"name": "z", "kind": "llm_bot", "params": {"path": path, "sha256": "0" * 64}})
    step = {"name": "s", "kind": "llm_step", "params": {"transcript_mode": "replay"}}
    with pytest.raises(ValueError, match="never replay"):
        LC.member(step)
    with pytest.raises(PermissionError):
        LC.add_members(S.initial("y"), [dict(step, params={})], settings={"step": {"use": "eval"}})
    # The default share is the mode's train_share.
    st2 = LC.add_members(S.initial("y"), [dict(step, params={"backend": _fake("pass")})])
    assert S.weights(st2["opponent_mix"])[-1] == pytest.approx(C.DEFAULTS["step"]["train_share"])


def test_the_curriculum_wrapper_seats_a_bot_member(tmp_path):
    path, sha = _bot(tmp_path, RANDOM_BOT)
    st = S.initial("llm_bots")
    LC.add_members(
        st, [{"name": "rb", "kind": "llm_bot", "params": {"path": path, "sha256": sha}}], 1.0
    )
    state_path = str(tmp_path / "state.json")
    S.write(st, state_path)
    env = play.make_env(dict(SMALL_ENV))
    wrapped = extension.CurriculumEnv(env, {"state_file": state_path, "trained_seats": 2})
    obs, _ = wrapped.reset(seed=4)
    for _ in range(16):
        acts = {a: wrapped.action_spaces[a].sample() for a in wrapped.agents}
        for a in ("agent_2", "agent_3"):  # what the league sent; the bot overrides it
            acts[a] = opponents.action(opponents.PASS)
        wrapped.step(acts)
    assert wrapped.seat_members() == {"agent_2": "rb", "agent_3": "rb"}
    seats_used = list(wrapped._external.values())
    assert len(seats_used) == 2 and all(s.sizes == "noise" for s in seats_used)
    assert all(
        s.stats()["calls"] == 16 and s.stats()["limit"] + s.stats()["market"] == 16
        for s in seats_used
    )
    traded = [wrapped.env.traders[i].acc.num_trades for i in (2, 3)]
    assert sum(traded) > 0
    wrapped.reset(seed=5)  # the same seat objects (and children) are kept for the run
    assert list(wrapped._external.values()) == seats_used
    wrapped.close()
    assert all(s._transport is None for s in seats_used)


def test_the_llm_bots_part_seats_the_vetted_bots(tmp_path):
    from cda_rsi.l0 import arms, config as l0config

    assert "llm_bots" in arms.PARTS
    state_path = str(tmp_path / "state.json")
    st = l0config.curriculum_state(state_path, bots=False, llm_bots=True)
    names = {m["name"] for m in st["population"]}
    assert names == {m["name"] for m in LC.vetted_bots()}
    share = sum(
        w for e, w in zip(st["opponent_mix"], S.weights(st["opponent_mix"])) if e["member"] in names
    )
    assert share == pytest.approx(C.DEFAULTS["bot"]["train_share"])
    assert S.read(state_path)["arm"] == "llm_bots"


# --------------------------------------------------------------------------- harness and CLI


def test_the_harness_refuses_the_test_split_and_the_cli(tmp_path, capsys):
    spec = {"name": "p", "kind": "llm_step", "params": {"backend": _fake("pass")}}
    with pytest.raises(PermissionError):
        harness.score_unofficial(spec, split="test")
    path, sha = _bot(tmp_path, RANDOM_BOT)
    assert cli.main(["check-bot", path]) == 0
    bad, _ = _bot(tmp_path, "import os\n" + PASS_BOT, "bad")
    assert cli.main(["check-bot", bad]) == 1
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(json.dumps(spec))
    out = tmp_path / "rec.json"
    argv = ["score", "--spec", str(spec_path), "--opponents", "mm_tight", "--regimes", "base"]
    assert cli.main(argv + ["--episodes", "1", "--out", str(out)]) == 0
    rec = json.load(open(out))
    assert rec["official"] is False and rec["score"] == 0.0 and rec["valid"]
    assert "UNOFFICIAL" in capsys.readouterr().out
