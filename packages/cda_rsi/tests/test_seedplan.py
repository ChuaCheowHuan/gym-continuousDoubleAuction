"""Priority 4: the pre-set stopping rule for seed counts, and the power table."""

import json

import numpy as np
import pytest

from cda_rsi import seedplan as sp


def _recs(scores, passed):
    return [
        {"seed": i, "score": s, "gate_passed": p} for i, (s, p) in enumerate(zip(scores, passed))
    ]


def test_three_seeds_never_pass_however_good():
    res = sp.decide(_recs([5.0, 5.1, 5.2], [True] * 3))
    assert res["decision"] == "incomplete" and res["seeds_needed"] == 5
    assert res["looks"][0]["decision"] == "more" and res["looks"][0]["alpha"] == 0.0


def test_futility_stops_early():
    assert sp.decide(_recs([1.0, 2.0, 3.0], [False] * 3))["decision"] == "fail"
    assert sp.decide(_recs([-1.0, 0.5, -0.2], [True] * 3))["decision"] == "fail"


def test_a_clear_win_passes_at_five_and_needs_the_gate_share():
    scores = [1.0, 1.2, 0.9, 1.1, 1.05]
    res = sp.decide(_recs(scores, [True, False, True, True, False]))
    assert res["decision"] == "pass" and res["seeds_used"] == 5
    # Two of five passing the gate is below ceil(0.6 * 5) = 3: keep going.
    res = sp.decide(_recs(scores, [True, False, False, True, False]))
    assert res["decision"] == "incomplete" and res["seeds_needed"] == 8


def test_one_lucky_seed_does_not_carry_eight():
    scores = [9.0, -0.1, 0.05, -0.2, 0.1, -0.05, 0.0, 0.1]
    res = sp.decide(_recs(scores, [True] * 8))
    assert res["decision"] == "fail" and res["seeds_used"] == 8
    last = res["looks"][-1]
    assert last["p_t"] > sp.alpha_per_look() and last["p_wilcoxon"] > 0.05


def test_family_wise_error_stays_under_alpha_with_no_effect():
    rng = np.random.default_rng(0)
    wins = sum(
        sp.decide(_recs(rng.standard_t(3, size=8).tolist(), [True] * 8))["decision"] == "pass"
        for _ in range(2000)
    )
    assert wins / 2000 <= sp.ALPHA


def test_the_robust_tests_on_known_answers():
    assert sp.wilcoxon_greater([1, 2, 3, 4, 5]) == pytest.approx(1 / 32)
    assert sp.bootstrap_greater([1.0, 1.1, 0.9, 1.0]) < 0.01
    assert sp.bootstrap_greater([-1.0, 1.0, -1.0, 1.0]) > 0.3
    assert sp.t_greater([2.0, 2.0, 2.0]) == 0.0


def test_the_table_matches_the_plan_at_sd_1_41():
    rows = {r["gap"]: r for r in sp.table(1.41, [2.0, 1.0, 0.5])}
    assert (rows[2.0]["seeds_vs_passive"], rows[2.0]["seeds_per_arm"]) == (4, 8)
    assert (rows[1.0]["seeds_vs_passive"], rows[1.0]["seeds_per_arm"]) == (16, 32)
    assert (rows[0.5]["seeds_vs_passive"], rows[0.5]["seeds_per_arm"]) == (63, 125)


def test_looks_are_only_at_the_planned_counts_and_the_cli_decides(tmp_path, capsys):
    with pytest.raises(ValueError):
        sp.look([1.0] * 4, [True] * 4)
    path = tmp_path / "s.json"
    path.write_text(json.dumps(_recs([1.0, 1.2, 0.9, 1.1, 1.05], [True] * 5)))
    assert sp.main(["decide", "--scores", str(path)]) == 0
    assert '"pass"' in capsys.readouterr().out
    assert sp.main(["table", "--sd", "1.41"]) == 0
