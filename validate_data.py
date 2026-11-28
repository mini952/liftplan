#!/usr/bin/env python3
"""
validate_data.py: check the reference CSVs in /data (plan section 5.2, plus a few extras).

Run it after every data edit, and before promoting new analysis rows:

    python3 validate_data.py                         # check the data as it is
    python3 validate_data.py --worksheet FILE.csv    # check FILE's rows as if they were
                                                     # already appended to exercise_muscle.csv
    python3 validate_data.py -v                      # list every warning, not just examples

Exit code 0 = no errors (warnings are advice only), 1 = at least one error.

ERRORS (must fix before the data goes live):
  - foreign keys resolve (exercise_muscle -> exercises/muscles; muscles -> groups/areas;
    muscle_groups -> areas); primary keys are unique; ID formats are right
  - Intensity_Value is an integer 1-10 (never 0, R4); no duplicate (Exercise, Muscle) pair
  - enum columns hold allowed values (data_dictionary.csv)
  - every analyzed exercise has at least one Primary row
  - exercise names are unique (case and spacing ignored)
  - worksheet mode: exercises exist in exercises.csv, are not already analyzed, and the
    worksheet columns are exactly the fact-table columns (EM_ID optional)

WARNINGS (judgment calls for the reviewer):
  - EM_ID gaps; analyzed exercise with no row at intensity >= 4
  - Group-sourced row that is the only Group row for its muscle group (Group means a value
    shared by 2+ heads)
  - worksheet mode: very few or very many rows for one exercise, a row with no Notes
  - worksheet mode: two exercises with the same Primary muscles at the same intensities
  - a recognized movement pattern whose Primary rows miss the expected muscle groups

RIGHT-MUSCLE CHECK (patterns.py): in worksheet mode, a Primary row in a group the movement
pattern never works (a curl crediting the triceps, a triceps exercise crediting the biceps, a leg
extension crediting the hamstrings) is an ERROR; --no-pattern-check skips it. --audit-patterns runs
the same check over all analyzed exercises as warnings only.
"""
import argparse
import collections
import csv
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).parent
DATA = ROOT / "data"

TABLES = ["general_areas", "muscle_groups", "muscles", "exercises", "exercise_muscle"]

ENUMS = {
    "exercises": {
        "Category": {"Compound", "Isolation", "Plyometric"},
        "Equipment": {"Barbell", "Dumbbell", "Cables", "Machine", "Body weight", "Other"},
        "Tracking_Mode": {"Reps", "Time"},
        "Movement_Type": {"Unilateral", "Bilateral", "Contralateral", "Ipsilateral"},
        "Rotational": {"True", "False"},
        "Active": {"True", "False"},
    },
    "muscles": {"Function": {"Propulsion", "Stability"}},
    "exercise_muscle": {
        "Muscle_Role": {"Primary", "Secondary", "Stabilizer"},
        "Intensity_Source": {"Group", "Specific"},
        "Contraction_Type": {"Isotonic", "Isometric"},
    },
}

ID_FORMAT = {
    "general_areas": ("Area_ID", r"MA\d{4}"),
    "muscle_groups": ("Group_ID", r"MG\d{4}"),
    "muscles": ("Muscle_ID", r"MU\d{4}"),
    "exercises": ("Exercise_ID", r"EX\d{4}"),
}

FACT_COLS = ["EM_ID", "Exercise_ID", "Muscle_ID", "Muscle_Role", "Intensity_Value",
             "Intensity_Source", "Contraction_Type", "Notes"]

WORKSHEET_MIN_ROWS = 3    # fewer rows than this for one exercise is suspicious
WORKSHEET_MAX_ROWS = 35   # more than this is drifting back toward the dense seed (R4)


class Report:
    def __init__(self):
        self.errors = []
        self.warnings = []

    def error(self, msg):
        self.errors.append(msg)

    def warn(self, kind, msg):
        self.warnings.append((kind, msg))


def load(path):
    """Read a CSV into a list of dicts with stripped strings. Returns (header, rows, ragged)."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        rows, ragged = [], 0
        for row in reader:
            if None in row:  # more fields than header
                ragged += 1
                row.pop(None)
            rows.append({k: (v or "").strip() for k, v in row.items()})
        return reader.fieldnames or [], rows, ragged


def norm_name(s):
    return re.sub(r"\s+", " ", s).strip().lower()


def check_tables(T, rep):
    # --- primary keys: format and uniqueness
    for table, (col, pattern) in ID_FORMAT.items():
        seen = set()
        for r in T[table]:
            v = r.get(col, "")
            if not re.fullmatch(pattern, v):
                rep.error(f"{table}: {col} '{v}' does not match {pattern}")
            if v in seen:
                rep.error(f"{table}: duplicate {col} {v}")
            seen.add(v)

    em = T["exercise_muscle"]
    em_ids = []
    for r in em:
        if not re.fullmatch(r"\d+", r.get("EM_ID", "")):
            rep.error(f"exercise_muscle: EM_ID '{r.get('EM_ID', '')}' is not an integer")
        else:
            em_ids.append(int(r["EM_ID"]))
    if len(em_ids) != len(set(em_ids)):
        dup = [k for k, n in collections.Counter(em_ids).items() if n > 1]
        rep.error(f"exercise_muscle: duplicate EM_ID values {dup[:10]}")
    if em_ids and sorted(em_ids) != list(range(min(em_ids), max(em_ids) + 1)):
        rep.warn("EM_ID gap", "exercise_muscle: EM_ID values are not a contiguous run")

    # --- foreign keys
    area_ids = {r["Area_ID"] for r in T["general_areas"]}
    group_ids = {r["Group_ID"] for r in T["muscle_groups"]}
    muscle_ids = {r["Muscle_ID"] for r in T["muscles"]}
    ex_ids = {r["Exercise_ID"] for r in T["exercises"]}
    for r in T["muscle_groups"]:
        if r["Default_Area_ID"] not in area_ids:
            rep.error(f"muscle_groups: {r['Group_ID']} Default_Area_ID {r['Default_Area_ID']} not found")
    for r in T["muscles"]:
        if r["Group_ID"] not in group_ids:
            rep.error(f"muscles: {r['Muscle_ID']} Group_ID {r['Group_ID']} not found")
        if r["Area_ID"] not in area_ids:
            rep.error(f"muscles: {r['Muscle_ID']} Area_ID {r['Area_ID']} not found")
    for r in em:
        tag = f"exercise_muscle EM_ID {r.get('EM_ID', '?')}"
        if not r["Exercise_ID"]:
            rep.error(f"{tag}: Exercise_ID is empty (must be filled on every row)")
        elif r["Exercise_ID"] not in ex_ids:
            rep.error(f"{tag}: Exercise_ID {r['Exercise_ID']} not in exercises.csv")
        if r["Muscle_ID"] not in muscle_ids:
            rep.error(f"{tag}: Muscle_ID {r['Muscle_ID']} not in muscles.csv")

    # --- intensity
    for r in em:
        v = r["Intensity_Value"]
        if not re.fullmatch(r"\d+", v) or not 1 <= int(v) <= 10:
            rep.error(f"exercise_muscle EM_ID {r['EM_ID']}: Intensity_Value '{v}' is not an integer 1-10")

    # --- enums
    for table, cols in ENUMS.items():
        for r in T[table]:
            for col, allowed in cols.items():
                if r.get(col, "") not in allowed:
                    key = r.get("EM_ID") or r.get("Exercise_ID") or r.get("Muscle_ID")
                    rep.error(f"{table} {key}: {col} '{r.get(col, '')}' not in {sorted(allowed)}")

    # --- duplicate (exercise, muscle) pairs
    seen = set()
    for r in em:
        k = (r["Exercise_ID"], r["Muscle_ID"])
        if k in seen:
            rep.error(f"exercise_muscle: duplicate pair {k[0]} / {k[1]}")
        seen.add(k)

    # --- unique exercise names
    names = collections.defaultdict(list)
    for r in T["exercises"]:
        names[norm_name(r["Exercise_Name"])].append(r["Exercise_ID"])
    for n, ids in names.items():
        if len(ids) > 1:
            rep.error(f"exercises: name '{n}' used by {', '.join(ids)}")

    # --- per-exercise checks on analyzed exercises
    group_of = {r["Muscle_ID"]: r["Group_ID"] for r in T["muscles"]}
    by_ex = collections.defaultdict(list)
    for r in em:
        by_ex[r["Exercise_ID"]].append(r)
    for ex, rows in sorted(by_ex.items()):
        if not any(r["Muscle_Role"] == "Primary" for r in rows):
            rep.error(f"{ex}: analyzed but has no Primary row")
        ints = [int(r["Intensity_Value"]) for r in rows if r["Intensity_Value"].isdigit()]
        if ints and max(ints) < 4:
            rep.warn("no row at intensity >= 4", f"{ex}: highest intensity is {max(ints)}")
        grp = collections.Counter(group_of.get(r["Muscle_ID"]) for r in rows
                                  if r["Intensity_Source"] == "Group")
        for g, n in grp.items():
            if n == 1:
                rep.warn("lone Group-sourced row",
                         f"{ex}: only one Group-sourced row for group {g} (Group means 2+ heads share a value)")


def check_patterns(T, ex_ids, rep, strict):
    """Right-muscle check: each recognized movement pattern must credit the muscle groups it should
    (warning) and must not credit groups it never works as a Primary (error when strict, else a
    warning). See patterns.py for the table."""
    from patterns import EXPECT, tags_of
    group_of = {r["Muscle_ID"]: r["Group_ID"] for r in T["muscles"]}
    group_name = {r["Group_ID"]: r["Group_Name"] for r in T["muscle_groups"]}
    name_of = {r["Exercise_ID"]: r["Exercise_Name"] for r in T["exercises"]}
    prim = collections.defaultdict(set)
    for r in T["exercise_muscle"]:
        if r["Muscle_Role"] == "Primary":
            prim[r["Exercise_ID"]].add(group_of.get(r["Muscle_ID"]))
    for ex in sorted(ex_ids):
        for tag in sorted(tags_of(name_of.get(ex, ""))):
            rule = EXPECT.get(tag)
            if not rule:
                continue
            groups = prim.get(ex, set())
            bad = groups & rule.get("forbid", set())
            if bad:
                msg = (f"{ex} {name_of[ex]}: pattern '{tag}' but a Primary row is in "
                       f"{', '.join(group_name.get(g, g) for g in sorted(bad))} (wrong muscle? see patterns.py)")
                if strict:
                    rep.error(msg)
                else:
                    rep.warn("wrong-muscle check", msg)
            if "any" in rule and not (groups & rule["any"]):
                rep.warn("expected muscle group missing",
                         f"{ex} {name_of[ex]}: pattern '{tag}' expects a Primary in "
                         f"{' / '.join(group_name.get(g, g) for g in sorted(rule['any']))}")


def check_identical_primary(T, ex_ids, rep):
    """Smell check: two different exercises in a worksheet with the same Primary muscles at the
    same intensities were probably copied from each other or from an anchor."""
    name_of = {r["Exercise_ID"]: r["Exercise_Name"] for r in T["exercises"]}
    profile = {}
    for ex in ex_ids:
        profile[ex] = frozenset((r["Muscle_ID"], r["Intensity_Value"]) for r in T["exercise_muscle"]
                                if r["Exercise_ID"] == ex and r["Muscle_Role"] == "Primary")
    ids = sorted(ex_ids)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if len(profile[a]) >= 2 and profile[a] == profile[b]:
                rep.warn("identical Primary profile",
                         f"{a} {name_of.get(a, '')} and {b} {name_of.get(b, '')} have the same Primary "
                         f"muscles at the same intensities: check that the movements really load them "
                         f"equally (joint position changes which part of a muscle works)")


def check_worksheet(path, T, rep):
    """Validate a worksheet. Returns (combined tables with the worksheet rows appended, the set of
    exercises in the worksheet)."""
    header, rows, ragged = load(path)
    if ragged:
        rep.error(f"worksheet: {ragged} row(s) have more fields than the header")
    expected = [c for c in FACT_COLS if c != "EM_ID"]
    if [c for c in header if c != "EM_ID"] != expected:
        rep.error(f"worksheet columns must be {expected} (EM_ID optional), got {header}")
        return T, set()
    if not rows:
        rep.error("worksheet has no rows")
        return T, set()

    ex_ids = {r["Exercise_ID"] for r in T["exercises"]}
    analyzed = {r["Exercise_ID"] for r in T["exercise_muscle"]}
    per_ex = collections.Counter(r["Exercise_ID"] for r in rows)
    for ex in per_ex:
        if ex not in ex_ids:
            rep.error(f"worksheet: {ex} is not in exercises.csv (merge the exercise first)")
        if ex in analyzed:
            rep.error(f"worksheet: {ex} already has rows in exercise_muscle.csv (re-analysis is Phase 8, not this)")
    for ex, n in sorted(per_ex.items()):
        if n < WORKSHEET_MIN_ROWS:
            rep.warn("worksheet: very few rows", f"{ex}: only {n} row(s)")
        if n > WORKSHEET_MAX_ROWS:
            rep.warn("worksheet: very many rows", f"{ex}: {n} rows (R4: only genuinely involved muscles)")
    for i, r in enumerate(rows, start=2):  # line 2 = first data row
        if not r.get("Notes", ""):
            rep.warn("worksheet: row without Notes", f"line {i} ({r['Exercise_ID']} / {r['Muscle_ID']})")

    next_id = max([int(r["EM_ID"]) for r in T["exercise_muscle"] if r["EM_ID"].isdigit()] or [0]) + 1
    combined = list(T["exercise_muscle"])
    for r in rows:
        combined.append({**{c: r.get(c, "") for c in FACT_COLS}, "EM_ID": str(next_id)})
        next_id += 1
    return {**T, "exercise_muscle": combined}, set(per_ex)


def main():
    ap = argparse.ArgumentParser(description="Validate the LiftPlan reference CSVs.")
    ap.add_argument("--worksheet", help="CSV of new exercise_muscle rows to check before promoting")
    ap.add_argument("--no-pattern-check", action="store_true",
                    help="worksheet mode: skip the right-muscle and identical-profile checks")
    ap.add_argument("--audit-patterns", action="store_true",
                    help="also run the right-muscle check over every analyzed exercise (warnings only)")
    ap.add_argument("-v", "--verbose", action="store_true", help="list every warning")
    args = ap.parse_args()

    rep = Report()
    T = {}
    for t in TABLES:
        p = DATA / f"{t}.csv"
        if not p.exists():
            sys.exit(f"missing {p}")
        _, T[t], ragged = load(p)
        if ragged:
            rep.error(f"{t}: {ragged} row(s) have more fields than the header")

    ws_ex = set()
    if args.worksheet:
        T, ws_ex = check_worksheet(pathlib.Path(args.worksheet), T, rep)
    check_tables(T, rep)
    if args.worksheet and not args.no_pattern_check:
        check_patterns(T, ws_ex, rep, strict=True)
        check_identical_primary(T, ws_ex, rep)
    elif args.audit_patterns:
        check_patterns(T, {r["Exercise_ID"] for r in T["exercise_muscle"]}, rep, strict=False)

    n_ex = len({r["Exercise_ID"] for r in T["exercise_muscle"]})
    print(f"Checked {len(T['exercises'])} exercises, {len(T['muscles'])} muscles, "
          f"{len(T['exercise_muscle'])} fact rows ({n_ex} exercises analyzed)"
          + (f", including worksheet {args.worksheet}" if args.worksheet else ""))

    if rep.warnings:
        grouped = collections.defaultdict(list)
        for kind, msg in rep.warnings:
            grouped[kind].append(msg)
        print(f"\n{len(rep.warnings)} warning(s):")
        for kind, msgs in grouped.items():
            print(f"  [{kind}] x{len(msgs)}")
            for m in (msgs if args.verbose else msgs[:3]):
                print(f"      {m}")
            if not args.verbose and len(msgs) > 3:
                print(f"      ... {len(msgs) - 3} more (use -v)")

    if rep.errors:
        print(f"\n{len(rep.errors)} ERROR(S):")
        for m in rep.errors:
            print(f"  {m}")
        sys.exit(1)
    print("\nOK: no errors.")


if __name__ == "__main__":
    main()
