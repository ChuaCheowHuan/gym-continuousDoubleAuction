"""The replay converters: known books in, gym-CDA's replay format out."""

import gzip
import json
import os

import pytest

from cda_rsi.live.sources import RawMessage
from cda_rsi.market import convert


def _imbalance_csv(path, rows):
    cols = ["timestamp_utc", "close_price"]
    for k in (1, 2, 3):
        cols += [f"bid_volume_level_{k}", f"ask_volume_level_{k}"]
        cols += [f"bid_distance_level_{k}", f"ask_distance_level_{k}"]
    lines = [",".join(cols)]
    for r in rows:
        lines.append(",".join(str(r[c]) for c in cols))
    path.write_text("\n".join(lines) + "\n")
    return str(path)


def _row(t="t0", mid=10_000.0, bid_vol=(1, 3, 3), ask_vol=(2, 2.5, 4), dist=(1, 2, 3)):
    r = {"timestamp_utc": t, "close_price": mid}
    for k in range(3):
        r[f"bid_volume_level_{k + 1}"] = bid_vol[k]
        r[f"ask_volume_level_{k + 1}"] = ask_vol[k]
        r[f"bid_distance_level_{k + 1}"] = dist[k]
        r[f"ask_distance_level_{k + 1}"] = dist[k]
    return r


class TestImbalance:
    def test_distances_become_prices_and_cumulative_volume_becomes_size(self, tmp_path):
        path = _imbalance_csv(tmp_path / "in.csv", [_row()])
        (snap,) = list(convert.from_imbalance_csv(path, levels=3))
        # 10,000 x (1 - 1 bp) = 9,999; the second bid adds 2 (3 - 1); the third adds nothing
        # and is dropped.
        assert snap.bids == [(pytest.approx(9999.0), 1.0), (pytest.approx(9998.0), 2.0)]
        assert snap.asks == [
            (pytest.approx(10001.0), 2.0),
            (pytest.approx(10002.0), 0.5),
            (pytest.approx(10003.0), 1.5),
        ]

    def test_prices_round_to_the_venue_tick(self, tmp_path):
        path = _imbalance_csv(
            tmp_path / "in.csv", [_row(mid=69786.5, dist=(0.0716, 0.2149, 0.3582))]
        )
        (snap,) = list(convert.from_imbalance_csv(path, 3, price_tick=1.0))
        assert [p for p, _ in snap.bids] == [69786.0, 69785.0]
        assert [p for p, _ in snap.asks] == [69787.0, 69788.0, 69789.0]

    def test_the_bundled_sample_converts(self, tmp_path):
        out = tmp_path / "btc.csv"
        n = convert.write_replay(
            convert.from_imbalance_csv(convert.SAMPLE, 10, price_tick=1.0), str(out), 10
        )
        assert n == 64
        header = out.read_text().splitlines()[0].split(",")
        assert header[:3] == ["timestamp", "bid_px_1", "bid_px_2"]
        assert "ask_sz_10" in header


class TestWriteReplay:
    def test_gym_cda_reads_what_is_written(self, tmp_path):
        from gym_continuousDoubleAuction.envs.exchg.exogenous import load_frames

        snaps = [
            convert.Snapshot("a", [(99.0, 2.0), (98.0, 1.0)], [(101.0, 3.0)]),
            convert.Snapshot("b", [], []),  # skipped: an empty book
            convert.Snapshot("c", [(100.0, 1.0)], [(102.0, 1.0), (103.0, 5.0)]),
        ]
        path = str(tmp_path / "r.csv")
        assert convert.write_replay(snaps, path, levels=2) == 2
        load_frames.cache_clear()
        frames = load_frames(path, 2)
        assert len(frames) == 2
        assert frames.mid(0) == 100.0 and frames.mid(1) == 101.0
        assert frames.ask_sz[1].tolist() == [1.0, 5.0]
        assert frames.ask_px[0, 1] != frames.ask_px[0, 1]  # the missing level is NaN


def _record(root, msgs, feed="binance.TEST"):
    os.makedirs(os.path.join(root, feed, "20260101"), exist_ok=True)
    with gzip.open(os.path.join(root, feed, "20260101", "00.jsonl.gz"), "wt") as fh:
        for kind, t, data in msgs:
            fh.write(RawMessage(feed, t, kind, json.dumps(data)).to_json() + "\n")
    return feed


def _diff(U, u, b=(), a=()):
    return {"stream": "x@depth", "data": {"e": "depthUpdate", "U": U, "u": u, "b": b, "a": a}}


SNAP = {"lastUpdateId": 10, "bids": [["100", "1"], ["99", "2"]], "asks": [["101", "1"]]}
S = 1_000_000_000


class TestBinance:
    def test_a_snapshot_and_diffs_rebuild_the_book(self, tmp_path):
        feed = _record(
            str(tmp_path),
            [
                ("snapshot", 0, SNAP),
                ("ws", 1 * S, _diff(5, 10, b=[["100", "9"]])),  # already in the snapshot
                ("ws", 2 * S, _diff(11, 12, b=[["100", "0"]], a=[["102", "4"]])),
                ("ws", 3 * S, _diff(13, 13, b=[["99.5", "3"]])),
            ],
        )
        snaps = list(convert.from_binance_recording(str(tmp_path), feed, interval_s=1, levels=5))
        # Sampled at 1 s, 2 s and 3 s of receive time.
        assert [s.bids for s in snaps] == [
            [(100.0, 1.0), (99.0, 2.0)],
            [(99.0, 2.0)],
            [(99.5, 3.0), (99.0, 2.0)],
        ]
        assert snaps[-1].asks == [(101.0, 1.0), (102.0, 4.0)]

    def test_a_gap_or_disconnect_stops_sampling_until_the_next_snapshot(self, tmp_path):
        feed = _record(
            str(tmp_path),
            [
                ("snapshot", 0, SNAP),
                ("ws", 1 * S, _diff(11, 11)),
                ("ws", 2 * S, _diff(15, 16)),  # a gap: 12 to 14 are missing
                ("ws", 3 * S, _diff(17, 17)),
                ("snapshot", 4 * S, {**SNAP, "lastUpdateId": 20}),
                ("ws", 5 * S, _diff(21, 21)),
                ("disconnect", 6 * S, {}),
                ("ws", 7 * S, _diff(22, 22)),
            ],
        )
        snaps = list(convert.from_binance_recording(str(tmp_path), feed, interval_s=1))
        # 1 s, then nothing until the book is known again at 5 s; no stale rows in between.
        assert [s.t for s in snaps] == [str(1 * S), str(5 * S)]

    def test_the_command_line(self, tmp_path, capsys):
        feed = _record(str(tmp_path / "rec"), [("snapshot", 0, SNAP), ("ws", S, _diff(11, 11))])
        out = tmp_path / "o.csv"
        assert convert.main(["binance", str(tmp_path / "rec"), str(out), "--feed", feed]) == 0
        assert "wrote 1 rows" in capsys.readouterr().out
