#!/usr/bin/env python3
"""
scale_audit.py: check that one intensity number means one level of work, across the whole dataset.

The scale rule (AI-Repo docs/exercise-intake/PROCESS.md, decision #11): intensity is how hard a
muscle works as a share of its own maximum, in a hard working set. The same number must mean the
same level of work for every muscle and exercise. This report puts every row at each level side by
side so the owner can look at all the 9s (or 8s, 7s) and judge whether they really are equal, and
shows each newly scored muscle next to where else that muscle appears. It never edits data.

    python3 scale_audit.py                              # audit the data as it is
    python3 scale_audit.py --worksheet batch-01.csv     # include a pending worksheet, marked NEW
    python3 scale_audit.py --min-level 7 --out audit.md

Row origin: "seed" = migrated seed (EM_ID <= --seed-max-em, group-grain and provisional, redone in
Phase 8); "approved" = added from an approved batch; "NEW" = in the worksheet being reviewed.

Things to look at (flags, not errors):
  - a NEW exercise whose highest Primary row is 6 or lower
  - a NEW Stabilizer row at 8 or higher (allowed, but the reviewer should agree it is near-maximal)
  - a NEW batch whose mean Primary intensity differs from the existing mean by 1.5 or more
  - a NEW row more than 3 away from every existing value for the same muscle
"""
import argparse
import collections
import pathlib
import statistics
import sys

from validate_data import DATA, FACT_COLS, load


def main():
    ap = argparse.ArgumentParser(description="Audit the intensity scale across all exercises.")
    ap.add_argument("--worksheet", help="pending worksheet CSV to include, marked NEW")
    ap.add_argument("--min-level", type=int, default=7, help="list rows at this level and above (default 7)")
    ap.add_argument("--seed-max-em", type=int, default=1250, help="highest EM_ID of the migrated seed")
    ap.add_argument("--out", help="write Markdown here instead of printing")
    args = ap.parse_args()

    _, muscles, _ = load(DATA / "muscles.csv")
    _, groups, _ = load(DATA / "muscle_groups.csv")
    _, exercises, _ = load(DATA / "exercises.csv")
    _, em, _ = load(DATA / "exercise_muscle.csv")
    mu = {m["Muscle_ID"]: m for m in muscles}
    grp = {g["Group_ID"]: g["Group_Name"] for g in groups}
    exn = {e["Exercise_ID"]: e["Exercise_Name"] for e in exercises}

    rows = []  # dicts: ex, mu, role, level, origin
    for r in em:
        origin = "seed" if int(r["EM_ID"]) <= args.seed_max_em else "approved"
        rows.append({"ex": r["Exercise_ID"], "mu": r["Muscle_ID"], "role": r["Muscle_Role"],
                     "level": int(r["Intensity_Value"]), "origin": origin})
    if args.worksheet:
        header, ws, _ = load(args.worksheet)
        expected = [c for c in FACT_COLS if c != "EM_ID"]
        if [c for c in header if c != "EM_ID"] != expected:
            sys.exit(f"worksheet columns must be {expected}")
        for r in ws:
            rows.append({"ex": r["Exercise_ID"], "mu": r["Muscle_ID"], "role": r["Muscle_Role"],
                         "level": int(r["Intensity_Value"]), "origin": "NEW"})

    new = [r for r in rows if r["origin"] == "NEW"]
    old = [r for r in rows if r["origin"] != "NEW"]
    out = ["# Intensity scale audit\n",
           "Rule: the same number means the same level of work for every muscle and exercise "
           "(how hard the muscle works as a share of its own maximum, in a hard working set).\n"]

    # 1. distribution
    out.append("## How many rows at each level\n")
    out.append("| Level | Existing rows | Existing % | NEW rows | NEW % |")
    out.append("|---|---|---|---|---|")
    for lvl in range(10, 0, -1):
        eo = sum(1 for r in old if r["level"] == lvl)
        en = sum(1 for r in new if r["level"] == lvl)
        out.append(f"| {lvl} | {eo} | {round(100 * eo / len(old)) if old else 0}% | {en} | "
                   f"{round(100 * en / len(new)) if new else 0}% |")
    out.append("")

    # 2. flags
    flags = []
    by_ex = collections.defaultdict(list)
    for r in new:
        by_ex[r["ex"]].append(r)
    for ex, rs in sorted(by_ex.items()):
        prim = [r["level"] for r in rs if r["role"] == "Primary"]
        if prim and max(prim) <= 6:
            flags.append(f"{ex} {exn.get(ex, '')}: highest Primary row is only {max(prim)}")
        for r in rs:
            if r["role"] == "Stabilizer" and r["level"] >= 8:
                flags.append(f"{ex} {exn.get(ex, '')}: Stabilizer {mu[r['mu']]['Specific_Muscle']} at {r['level']}: "
                             f"agree it is near-maximal?")
    old_prim = [r["level"] for r in old if r["role"] == "Primary"]
    new_prim = [r["level"] for r in new if r["role"] == "Primary"]
    if old_prim and new_prim and abs(statistics.mean(new_prim) - statistics.mean(old_prim)) >= 1.5:
        flags.append(f"mean Primary intensity: NEW {statistics.mean(new_prim):.1f} vs existing "
                     f"{statistics.mean(old_prim):.1f}")
    by_mu_old = collections.defaultdict(list)
    for r in old:
        by_mu_old[r["mu"]].append(r["level"])
    for r in new:
        vals = by_mu_old.get(r["mu"], [])
        if vals and min(abs(r["level"] - v) for v in vals) > 3:
            flags.append(f"{r['ex']} {mu[r['mu']]['Specific_Muscle']} at {r['level']}: every existing value "
                         f"for this muscle is more than 3 away ({min(vals)} to {max(vals)})")
    if args.worksheet:
        out.append("## Things to look at in the NEW rows\n")
        out.extend([f"- {f}" for f in flags] or ["- none"])
        out.append("")

    # 3. same muscle elsewhere
    if new:
        out.append("## Each newly scored muscle next to the rest of the data\n")
        out.append("| Muscle | NEW | Existing values for this muscle (exercise: level) |")
        out.append("|---|---|---|")
        seen = set()
        for r in sorted(new, key=lambda r: (mu[r["mu"]]["Group_ID"], mu[r["mu"]]["Specific_Muscle"], r["ex"])):
            if r["level"] < 3:
                continue
            others = sorted((o for o in old if o["mu"] == r["mu"] and o["level"] >= 3),
                            key=lambda o: -o["level"])[:8]
            txt = ", ".join(f"{exn.get(o['ex'], o['ex'])[:28]}: {o['level']}" for o in others) or "(none at 3+)"
            out.append(f"| {mu[r['mu']]['Specific_Muscle']} | {r['ex']} {r['level']} ({r['role']}) | {txt} |")
        out.append("")

    # 4. every row at each high level
    out.append(f"## Every row at level {args.min_level} and above\n")
    out.append("Look down each level: do all of these muscles work equally hard in these exercises?\n")
    for lvl in range(10, args.min_level - 1, -1):
        at = [r for r in rows if r["level"] == lvl]
        out.append(f"### Level {lvl} ({len(at)} rows)\n")
        if not at:
            out.append("(none)\n")
            continue
        out.append("| Muscle group | Muscle | Exercise | Role | Origin |")
        out.append("|---|---|---|---|---|")
        for r in sorted(at, key=lambda r: (mu[r["mu"]]["Group_ID"], mu[r["mu"]]["Specific_Muscle"], r["ex"])):
            tag = f"**{r['origin']}**" if r["origin"] == "NEW" else r["origin"]
            out.append(f"| {grp.get(mu[r['mu']]['Group_ID'], '')} | {mu[r['mu']]['Specific_Muscle']} | "
                       f"{r['ex']} {exn.get(r['ex'], '')} | {r['role']} | {tag} |")
        out.append("")

    text = "\n".join(out) + "\n"
    if args.out:
        pathlib.Path(args.out).write_text(text, encoding="utf-8")
        print(f"Wrote {args.out}: {len(rows)} rows ({len(new)} NEW), {len(flags) if args.worksheet else 0} flag(s)")
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
