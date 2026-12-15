#!/usr/bin/env python3
"""Turn a `claude plugin eval --json` result into a Markdown summary.

Usage: summarize.py results.json [--baseline previous.json]

Prints a table per case (score, pass rate, cost, and the with-minus-without delta when the run
had a baseline arm) and lists every failed grader with its explanation. CI appends the output
to $GITHUB_STEP_SUMMARY. With --baseline, also shows how each case's score moved since an
earlier run, which is how a wording change is judged (README, "Develop").
"""
import argparse
import json
import sys


def arm_score(runs):
    return sum(r["score"] for r in runs) / len(runs) if runs else None


def fmt(x, pct=False):
    if x is None:
        return "–"
    return "%d%%" % round(x * 100) if pct else "%.2f" % x


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("results")
    ap.add_argument("--baseline", help="an earlier results.json to compare against")
    a = ap.parse_args(argv)
    d = json.load(open(a.results, encoding="utf-8"))
    prev = {}
    if a.baseline:
        for c in json.load(open(a.baseline, encoding="utf-8")).get("cases", []):
            prev[c["name"]] = arm_score(c["arms"].get("with", []))

    has_without = any(c["arms"].get("without") for c in d.get("cases", []))
    head = ["Case", "Score", "Pass", "Runs", "Cost"]
    if has_without:
        head += ["Without skill", "Delta"]
    if prev:
        head += ["Before", "Change"]
    L = ["## SDD evals", "",
         "Claude Code %s · %d case(s) · $%.2f · %ds%s" % (
             d.get("claudeVersion", "?"), len(d.get("cases", [])), d.get("costUsd") or 0,
             d.get("durationSeconds") or 0, " · **partial run**" if d.get("partial") else ""), "",
         "| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    failures = []
    for c in d.get("cases", []):
        w = c["arms"].get("with", [])
        s = arm_score(w)
        cost = sum(r.get("costUsd") or 0 for arm in c["arms"].values() for r in arm)
        row = [c["name"], fmt(s), fmt(c.get("aggregates", {}).get("passRate"), True), str(len(w)), "$%.2f" % cost]
        if has_without:
            wo = arm_score(c["arms"].get("without", []))
            row += [fmt(wo), ("%+.2f" % (s - wo)) if s is not None and wo is not None else "–"]
        if prev:
            p = prev.get(c["name"])
            row += [fmt(p), ("%+.2f" % (s - p)) if s is not None and p is not None else "new"]
        L.append("| " + " | ".join(row) + " |")
        for i, r in enumerate(w, 1):
            if r.get("error"):
                failures.append("- **%s** run %d: error: %s" % (c["name"], i, r["error"]))
            for g in r.get("graders", []):
                if g.get("scored", True) and not g.get("passed"):
                    failures.append("- **%s** run %d: `%s`: %s" % (c["name"], i, g["name"],
                                                                  (g.get("explanation") or "")[:240]))
    agg = d.get("aggregates", {})
    L += ["", "Overall: score %s, %s of cases passed." % (fmt(agg.get("overallScore")),
                                                          fmt(agg.get("overallPassRate"), True))]
    if failures:
        L += ["", "### Failed graders", ""] + failures
    print("\n".join(L))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
