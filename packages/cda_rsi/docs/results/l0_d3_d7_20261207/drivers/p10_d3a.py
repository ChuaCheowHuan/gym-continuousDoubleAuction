"""Option A (Huan, 2026-12-06): score D3 only. D3's curve + look 1, then `l0 report` over D2
and D3 with control D2 into report_d3. Does not train D3s. Run with p10_d3a.cmd."""

import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p10_d3 as d3  # noqa: E402

d3.ARMS = ["D3"]


def main():
    d3.base.log("start option A: D3 curve + look 1 + report (no D3s)")
    d3.p9_dial.score_curve("D3")
    d3.base.look1("D3")
    d3.report()
    d3.base.log("END option A")


if __name__ == "__main__":
    main()
