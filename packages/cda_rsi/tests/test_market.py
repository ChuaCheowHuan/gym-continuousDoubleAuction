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


class TestAnyVenue:
    def _kraken(self, typ, bids=(), asks=()):
        lv = lambda xs: [{"price": p, "qty": q} for p, q in xs]  # noqa: E731
        return {"channel": "book", "type": typ, "data": [{"bids": lv(bids), "asks": lv(asks)}]}

    def test_kraken_and_coinbase_recordings_convert_with_gaps_left_out(self, tmp_path):
        root = str(tmp_path)
        feed = _record(
            root,
            [
                ("ws", 1 * S, self._kraken("snapshot", [(100, 1)], [(101, 2)])),
                ("ws", 2 * S, self._kraken("update", [(100.5, 3)])),
                ("ws", 3 * S, self._kraken("update", asks=[(100.2, 1)])),  # crossed: skipped
                ("disconnect", 4 * S, {}),
                ("ws", 5 * S, self._kraken("update", [(99, 1)])),  # unknown until a snapshot
                ("ws", 7 * S, self._kraken("snapshot", [(90, 1)], [(91, 1)])),
            ],
            feed="kraken.TEST",
        )
        snaps = list(convert.from_recording(root, feed, interval_s=1, levels=2))
        assert [s.t for s in snaps] == [str(1 * S), str(2 * S), str(7 * S)]
        assert snaps[1].bids == [(100.5, 3.0), (100.0, 1.0)] and snaps[1].asks == [(101.0, 2.0)]
        assert snaps[2].bids == [(90.0, 1.0)]

        cb = _record(
            root,
            [
                ("ws", 1 * S, {"type": "snapshot", "bids": [["10", "1"]], "asks": [["11", "1"]]}),
                ("ws", 3 * S, {"type": "l2update", "changes": [["buy", "10.5", "2"]]}),
            ],
            feed="coinbase.TEST",
        )
        snaps = list(convert.from_recording(root, cb, interval_s=1))
        # 1 s from the snapshot; 2 s and 3 s both sampled at the update that arrives at 3 s.
        assert [s.bids[0] for s in snaps] == [(10.0, 1.0), (10.5, 2.0), (10.5, 2.0)]

    def test_a_binance_recording_converts_as_the_binance_converter_does(self, tmp_path):
        # The same rows, plus one at each snapshot (a known book), where the Binance
        # converter waits for the first diff.
        feed = _record(
            str(tmp_path),
            [
                ("snapshot", 0, SNAP),
                ("ws", 1 * S, _diff(11, 11)),
                ("ws", 2 * S, _diff(15, 16)),
                ("snapshot", 4 * S, {**SNAP, "lastUpdateId": 20}),
                ("ws", 5 * S, _diff(21, 21, a=[["100.5", "1"]])),
            ],
        )
        a = list(convert.from_recording(str(tmp_path), feed, interval_s=1))
        b = list(convert.from_binance_recording(str(tmp_path), feed, interval_s=1))
        rows = {s.t: (s.bids, s.asks) for s in a}
        assert {s.t: (s.bids, s.asks) for s in b}.items() <= rows.items()
        assert sorted(rows, key=int) == [str(t * S) for t in (0, 1, 4, 5)]

    def test_the_command_line(self, tmp_path, capsys):
        root = str(tmp_path / "rec")
        lv = [{"price": 1.0, "qty": 1.0}]
        msg = {"channel": "book", "type": "snapshot", "data": [{"bids": lv, "asks": []}]}
        feed = _record(root, [("ws", S, msg)], feed="kraken.TEST")
        out = tmp_path / "o.csv"
        args = ["recording", root, str(out), "--feed", feed, "--kraken-checksum", "strict"]
        assert convert.main(args) == 0
        assert "wrote 1 rows" in capsys.readouterr().out
        assert out.read_text().splitlines()[1].startswith(str(S) + ",1.0")


class TestOrderflowRec:
    """IBKR depth saved by orderflow_rec: its reader's book states, sampled on a grid."""

    B, A = [(100.0, 1.0)], [(101.0, 2.0)]

    def _rows(self, states, bucket=1.0, levels=10):
        return [(s.t, s.bids, s.asks) for s in convert.sample_book_states(states, bucket, levels)]

    def test_a_book_is_labelled_at_its_bucket_end_and_held_while_unchanged(self):
        # Buckets 10 and 13 carried updates; 11 to 13 had none, so the bucket-10 book holds.
        states = [(10.0, self.B, self.A), (13.0, [(99.0, 1.0)], self.A)]
        rows = self._rows(states)
        assert [t for t, _, _ in rows] == [str(k * S) for k in (11, 12, 13, 14)]
        assert [b for _, b, _ in rows] == [self.B, self.B, self.B, [(99.0, 1.0)]]

    def test_a_reset_leaves_a_gap_until_the_next_book(self):
        states = [(10.0, self.B, self.A), (12.5, (), ()), (15.0, self.B, self.A)]
        # 11 and 12 known; 13 to 15 unknown (the reset at 12.5); 16 from the bucket-15 book.
        assert [t for t, _, _ in self._rows(states)] == [str(k * S) for k in (11, 12, 16)]

    def test_a_reset_inside_the_open_bucket_drops_that_bucket(self):
        # orderflow_rec yields the open bucket's book first, then the reset inside it: at the
        # bucket's end (11) the book was already unknown.
        states = [(9.0, self.B, self.A), (10.0, self.B, self.A), (10.4, (), ())]
        assert [t for t, _, _ in self._rows(states)] == [str(10 * S)]

    def test_a_crossed_book_is_not_sampled_and_levels_are_cut(self):
        deep = [(100.0, 1.0), (99.0, 1.0), (98.0, 1.0)]
        states = [(10.0, deep, self.A), (11.0, [(101.5, 1.0)], self.A), (12.0, deep, self.A)]
        rows = self._rows(states, levels=2)
        assert [t for t, _, _ in rows] == [str(11 * S), str(13 * S)]
        assert rows[0][1] == deep[:2]

    def test_a_sub_second_grid(self):
        states = [(1.5, self.B, self.A), (2.0, self.B, [(100.5, 1.0)])]
        rows = self._rows(states, bucket=0.5)
        assert [t for t, _, _ in rows] == [str(2 * S), str(int(2.5 * S))]

    def test_a_session_saved_by_orderflow_rec_converts(self, tmp_path, capsys):
        pytest.importorskip("orderflow_rec")
        pytest.importorskip("ib_async")  # orderflow_rec's replay writes through its IBKR types
        import subprocess
        import sys

        root = tmp_path / "ofr"
        subprocess.run(
            [sys.executable, "-m", "orderflow_rec", "replay", "--rate", "2000",
             "--duration", "2", "--root", str(root)],
            cwd=tmp_path, check=True, capture_output=True, timeout=120,
        )  # fmt: skip
        (session,) = [p.parent for p in root.rglob("session.json")]
        out = tmp_path / "o.csv"
        assert convert.main(["orderflow", str(session), str(out), "--interval", "0.5"]) == 0
        n = int(capsys.readouterr().out.split()[1])
        assert n >= 2

        import pandas as pd
        from orderflow_rec.reader import load_session

        df = pd.read_csv(out)
        ts = df["timestamp"].astype("int64")
        assert (ts.diff().dropna() > 0).all() and (ts % int(0.5 * S) == 0).all()
        assert (df["bid_px_1"] < df["ask_px_1"]).all()
        depth = load_session(session).depth["recv_ns"]
        assert ts.iloc[0] > depth.min() and ts.iloc[-1] <= depth.max() + int(0.5 * S)

    def test_an_unrecovered_session_is_refused(self, tmp_path):
        pytest.importorskip("orderflow_rec")
        session = tmp_path / "2026-12-18" / "MES"
        session.mkdir(parents=True)
        (session / ".depth.journal.jsonl").write_text('{"seq": 1}\n')
        with pytest.raises(ValueError, match="recover"):
            convert.from_orderflow_session(str(session))
