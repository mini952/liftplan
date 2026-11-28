#!/usr/bin/env python3
"""
compare_passes.py: compare two independent scoring passes of the same batch.

Takes two worksheets (the exact exercise_muscle columns, EM_ID optional) and reports, per
exercise, where the passes disagree. It never edits either file. Output is Markdown, the base of
the owner's review packet; printed, or written with --out.

    python3 compare_passes.py first-pass.csv second-pass.csv
    python3 compare_passes.py first-pass.csv second-pass.csv --out diff.md

Flags raised (per exercise):
  ROLE         same muscle, different Muscle_Role
  GAP          same muscle, intensities differ by 3 or more
  ONLY-A/ONLY-B  muscle in one pass only, at intensity 3 or higher (the pass that has it)
  TOP-PRIMARY  the two passes' highest-intensity Primary muscles do not overlap
  EXERCISE     an exercise appears in one pass only
Minor differences (a muscle in one pass only at intensity 1-2, or gaps of 1-2) are counted in the
agreement figure and listed only with -v.

Agreement = muscles in both passes, same role and intensity within 1, divided by all muscles in
either pass. Treat it as a smell test, not a score: low agreement means look closer.
"""
import argparse
import collections
import pathlib
import sys

from validate_data import DATA, FACT_COLS, load

GAP_FLAG = 3        # intensity difference that raises a GAP flag
ONLY_FLAG_MIN = 3   # a muscle in one pass only is flagged when its intensity is at least this


def load_pass(path):
    header, rows, ragged = load(path)
    expected = [c for c in FACT_COLS if c != "EM_ID"]
    if [c for c in header if c != "EM_ID"] != expected:
        sys.exit(f"{path}: columns must be {expected} (EM_ID optional), got {header}")
    if ragged:
        sys.exit(f"{path}: {ragged} row(s) have more fields than the header")
    by_ex = collections.defaultdict(dict)
    for i, r in enumerate(rows, start=2):
        key = r["Muscle_ID"]
        if key in by_ex[r["Exercise_ID"]]:
            sys.exit(f"{path} line {i}: duplicate {r['Exercise_ID']} / {key}")
        if not r["Intensity_Value"].isdigit():
            sys.exit(f"{path} line {i}: Intensity_Value '{r['Intensity_Value']}' is not an integer")
        by_ex[r["Exercise_ID"]][key] = r
    return by_ex


def top_primary(rows):
    prim = {m: int(r["Intensity_Value"]) for m, r in rows.items() if r["Muscle_Role"] == "Primary"}
    if not prim:
        return set()
    top = max(prim.values())
    return {m for m, v in prim.items() if v == top}


def short(s, n=90):
    return s if len(s) <= n else s[:n - 3] + "..."


def main():
    ap = argparse.ArgumentParser(description="Compare two independent scoring passes.")
    ap.add_argument("pass_a", help="first pass worksheet CSV")
    ap.add_argument("pass_b", help="second pass worksheet CSV")
    ap.add_argument("--out", help="write Markdown here instead of printing")
    ap.add_argument("-v", "--verbose", action="store_true", help="also list minor differences")
    args = ap.parse_args()

    A, B = load_pass(args.pass_a), load_pass(args.pass_b)
    _, muscles, _ = load(DATA / "muscles.csv")
    _, exercises, _ = load(DATA / "exercises.csv")
    mu = {m["Muscle_ID"]: m["Specific_Muscle"] for m in muscles}
    ex_name = {e["Exercise_ID"]: e["Exercise_Name"] for e in exercises}

    out = ["# Second-pass comparison\n",
           f"A = `{pathlib.Path(args.pass_a).name}`, B = `{pathlib.Path(args.pass_b).name}`\n"]
    total_flags = 0
    summary_rows = []
    blocks = []

    for ex in sorted(set(A) | set(B)):
        title = f"## {ex} {ex_name.get(ex, '(not in exercises.csv)')}\n"
        if ex not in A or ex not in B:
            only = "A" if ex in A else "B"
            blocks.append(title + f"\n**EXERCISE**: scored in pass {only} only.\n")
            total_flags += 1
            summary_rows.append((ex, ex_name.get(ex, ""), "-", "-", "-", 1))
            continue
        a, b = A[ex], B[ex]
        flags, minor = [], []
        for m in sorted(set(a) | set(b)):
            if m in a and m in b:
                ia, ib = int(a[m]["Intensity_Value"]), int(b[m]["Intensity_Value"])
                if a[m]["Muscle_Role"] != b[m]["Muscle_Role"]:
                    flags.append(("ROLE", m, f"A {a[m]['Muscle_Role']} {ia} / B {b[m]['Muscle_Role']} {ib}",
                                  a[m]["Notes"], b[m]["Notes"]))
                if abs(ia - ib) >= GAP_FLAG:
                    flags.append(("GAP", m, f"A {ia} / B {ib} (difference {abs(ia - ib)})",
                                  a[m]["Notes"], b[m]["Notes"]))
                elif abs(ia - ib) >= 1 and a[m]["Muscle_Role"] == b[m]["Muscle_Role"]:
                    minor.append((m, f"A {ia} / B {ib}"))
            else:
                src, r = ("A", a[m]) if m in a else ("B", b[m])
                iv = int(r["Intensity_Value"])
                desc = f"{r['Muscle_Role']} {iv} ({r['Intensity_Source']})"
                if iv >= ONLY_FLAG_MIN:
                    flags.append((f"ONLY-{src}", m, desc,
                                  r["Notes"] if src == "A" else "", r["Notes"] if src == "B" else ""))
                else:
                    minor.append((m, f"only in {src}: {desc}"))
        ta, tb = top_primary(a), top_primary(b)
        if ta and tb and not (ta & tb):
            flags.append(("TOP-PRIMARY", "", "A top Primary: " + ", ".join(mu.get(m, m) for m in sorted(ta))
                          + " / B top Primary: " + ", ".join(mu.get(m, m) for m in sorted(tb)), "", ""))

        union = set(a) | set(b)
        agree = sum(1 for m in set(a) & set(b)
                    if a[m]["Muscle_Role"] == b[m]["Muscle_Role"]
                    and abs(int(a[m]["Intensity_Value"]) - int(b[m]["Intensity_Value"])) <= 1)
        pct = round(100 * agree / len(union)) if union else 0
        total_flags += len(flags)
        summary_rows.append((ex, ex_name.get(ex, ""), len(a), len(b), f"{pct}%", len(flags)))

        lines = [title, f"Rows: A {len(a)}, B {len(b)}; in both {len(set(a) & set(b))}; agreement {pct}%; "
                        f"flags {len(flags)}.\n"]
        prim = sorted(((int(r["Intensity_Value"]), m) for m, r in a.items() if r["Muscle_Role"] == "Primary"),
                      reverse=True)
        rest = sorted(((int(r["Intensity_Value"]), m) for m, r in a.items() if r["Muscle_Role"] != "Primary"),
                      reverse=True)[:5]
        lines.append("Pass A Primary movers: " + (", ".join(f"{mu.get(m, m)} {v}" for v, m in prim) or "none"))
        lines.append("Pass A next highest: " + (", ".join(f"{mu.get(m, m)} {v}" for v, m in rest) or "none") + "\n")
        if flags:
            lines.append("| Flag | Muscle | Detail | Notes A | Notes B |")
            lines.append("|---|---|---|---|---|")
            for kind, m, detail, na, nb in flags:
                lines.append(f"| {kind} | {mu.get(m, m)} | {detail} | {short(na).replace('|', '/')} | "
                             f"{short(nb).replace('|', '/')} |")
        else:
            lines.append("No flags.")
        if args.verbose and minor:
            lines.append("\nMinor differences:")
            for m, d in minor:
                lines.append(f"- {mu.get(m, m)}: {d}")
        blocks.append("\n".join(lines) + "\n")

    out.append("| Exercise | Name | Rows A | Rows B | Agreement | Flags |")
    out.append("|---|---|---|---|---|---|")
    for ex, name, ra, rb, pct, nf in summary_rows:
        out.append(f"| {ex} | {name} | {ra} | {rb} | {pct} | {nf} |")
    out.append("")
    out.extend(blocks)
    text = "\n".join(out) + "\n"
    if args.out:
        pathlib.Path(args.out).write_text(text, encoding="utf-8")
        print(f"Wrote {args.out}: {len(summary_rows)} exercise(s), {total_flags} flag(s)")
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
