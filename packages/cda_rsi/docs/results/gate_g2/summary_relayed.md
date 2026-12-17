# summary.json (relayed, not the PC's file)

The PC's `summary.json` (8,781 bytes, sha256 `d6fbf627…d5e7b7`) was relayed in compacted form: the
same values, with whitespace removed and the fields repeated in every replication row moved to
`rows_common`. The numbers it holds are in [report.md](report.md) and in the ledger
([arms_ledger.json](../arms_ledger.json): `gate_g2` and its five replications). Other PC hashes:
`report.md` `c9cc7e6d…8517a` (the copy here, LF; with CRLF line ends it reproduces this hash),
`evals.jsonl` `908b6150…c3c897` (on the PC only, `rsi_runs\out\gate_g2`).

Run: started 2026-12-12 02:01 UTC, all done 07:01:44 UTC (5 h 1 min, including 1 h 26 min at the
sign-in screen after a 0x13A bugcheck at about 04:51 UTC; the runner resumed from `evals.jsonl`
at sign-in, no evaluation lost, no tracebacks).
