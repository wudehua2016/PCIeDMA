#!/usr/bin/env python3
"""Offline selftest for the repeated-read analyzer (no board, no DMA)."""
import json
import os
import sys
import tempfile

import analyze_repeat as an


def rec(trial, hot, cold):
    return {"trial": trial, "hot_rtts": hot, "cold_rtts": cold,
            "hot_pa": "0xc00021000", "cold_pa": "0xc02021000"}


def check(name, cond, detail=""):
    print("[%s] %s %s" % ("PASS" if cond else "FAIL", name, detail))
    if not cond:
        raise SystemExit(1)


def main():
    # H is hot; C all miss -> no allocation
    r1 = [rec(1, [95, 94], [101, 102, 101]),
          rec(2, [94, 94], [101, 101, 100])]
    s = an.summarize(r1)
    check("all-miss valid", s["valid_h_trials"] == 2)
    check("all-miss verdict", s["verdict"] == "no_allocation_evidence")
    check("all-miss fraction", s["consistent_cold_fraction"] == 1.0)

    # first miss then hit -> allocation evidence
    r2 = [rec(1, [95, 94], [101, 94, 94]),
          rec(2, [94, 94], [101, 94, 95])]
    s2 = an.summarize(r2)
    check("allocation verdict",
          s2["verdict"] == "allocation_or_state_change_observed")
    check("allocation count",
          s2["class_counts_valid"]["first_miss_later_hit"] == 2)

    # invalid H
    r3 = [rec(1, [101, 101], [101, 101, 101])]
    s3 = an.summarize(r3)
    check("invalid H counted", s3["invalid_h_trials"] == 1)

    # all hit -> C not cold
    r4 = [rec(1, [95, 94], [94, 94, 94])]
    s4 = an.summarize(r4)
    check("all-hit verdict", s4["verdict"] == "cold_baseline_invalid")

    # full analyze_run writes plot/summary
    with tempfile.TemporaryDirectory(prefix="repeat_selftest_") as d:
        os.makedirs(os.path.join(d, "trials"))
        for i, r in enumerate(r1, 1):
            with open(os.path.join(d, "trials", "trial_%03d.json" % i),
                      "w", encoding="utf-8") as f:
                json.dump(r, f)
        s5 = an.analyze_run(d)
        check("analyze_run verdict", s5["verdict"] == "no_allocation_evidence")
        for name in ("repeat_rtt.png", "hot_control.png",
                     "repeat_summary.json", "repeat_summary.md"):
            check("wrote " + name, os.path.exists(os.path.join(d, name)))
    print("all selftests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
