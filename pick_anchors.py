#!/usr/bin/env python3
"""
pick_anchors.py: build the input pack for one batch of exercises to analyze.

For each exercise in the batch, picks the closest already-analyzed exercises ("anchors") by
movement pattern, equipment and name, then prints them (meaningful rows only) so a scoring AI
can calibrate its intensity numbers to the existing data. Also adds one high-intensity and one
low-intensity exercise to set the scale. Output is Markdown, printed or written with --out.

    python3 pick_anchors.py EX0044 EX0040 EX0068
    python3 pick_anchors.py EX0044 EX0040 EX0068 --batch "Arms (pilot)" --out pack-anchors.md

Rules (plan process: AI-Repo docs/exercise-intake/PROCESS.md):
  - An anchor shows only its meaningful rows: intensity >= 4, or role Primary/Secondary. The 1-3
    stabilizer filler rows of the migrated seed are NOT shown and must not be copied.
  - Anchors set the intensity SCALE, not the number of rows to write.
  - Rows added after the migrated seed (EM_ID above --seed-max-em) come from approved batches;
    they are preferred over seed rows.
  - If no analyzed exercise shares the exercise's movement pattern, it is flagged
    "NO CLOSE ANCHOR": give it extra review, and it anchors the rest once approved.

Movement patterns come from the keyword table PATTERNS below. Edit it when a new kind of exercise
appears; an exercise that matches nothing is flagged "pattern not recognized".
"""
import argparse
import collections
import pathlib
import re
import sys

from validate_data import DATA, load

# (tag, regex on the lower-cased exercise name). An exercise can match several tags.
PATTERNS = [
    ("curl", r"^(?!.*(nordic|leg curl|hamstring)).*curl"),
    ("triceps", r"tricep|pushdown|skull"),
    ("dip", r"\bdips?\b"),
    ("pushup", r"push[ -]?ups?"),
    ("hpush", r"bench press|chest press|push[ -]?ups?|\bdips?\b|crossover|(?<!reverse )\bfly\b"),
    ("overhead_press", r"overhead press|shoulder press|push press|pike"),
    ("lateral_raise", r"lateral raise"),
    ("squat", r"squat"),
    ("lunge", r"lunge|split squat"),
    ("hinge", r"deadlift|hyperextension|good morning|romanian"),
    ("hip_thrust", r"hip thrust|glute bridge"),
    ("nordic", r"nordic|leg curl|hamstring curl"),
    ("leg_extension", r"leg extension"),
    ("row", r"\brow\b"),
    ("vertical_pull", r"pull[ -]?ups?|pulldown|chin[ -]?ups?"),
    ("rear_delt_upper_back", r"face pull|reverse fly|shrug|kelso|rear delt"),
    ("calf", r"calf"),
    ("tibialis", r"tibia"),
    ("balance", r"bosu|balance"),
    ("core", r"crunch|leg lifts?|knee raise|knee tuck|dragon|plank|hanging|sit[ -]?up"),
]

STOP = {"both", "single", "side", "and", "the", "with", "to", "of", "barbell", "dumbbell",
        "machine", "cable", "cables", "body", "weight", "bar", "ball"}


def tags_of(name):
    n = name.lower()
    return {t for t, rx in PATTERNS if re.search(rx, n)}


def tokens_of(name):
    toks = {w[:-1] if w.endswith("s") and len(w) > 3 else w
            for w in re.findall(r"[a-z]+", name.lower())}
    return toks - STOP


def similarity(a, b):
    """Score how close analyzed exercise b is to the exercise a being analyzed."""
    overlap = len(tags_of(a["Exercise_Name"]) & tags_of(b["Exercise_Name"]))
    ta, tb = tokens_of(a["Exercise_Name"]), tokens_of(b["Exercise_Name"])
    jacc = len(ta & tb) / len(ta | tb) if ta | tb else 0
    return (10 * overlap
            + 3 * (a["Equipment"] == b["Equipment"])
            + 2 * (a["Category"] == b["Category"])
            + 1 * (a["Movement_Type"] == b["Movement_Type"])
            + 4 * jacc), overlap


def md_escape(s):
    return s.replace("|", "\\|")


def main():
    ap = argparse.ArgumentParser(description="Build the anchors and input pack for one batch.")
    ap.add_argument("ids", nargs="+", help="Exercise_IDs in the batch, e.g. EX0044 EX0040")
    ap.add_argument("--batch", default="", help="batch name for the heading")
    ap.add_argument("--per-exercise", type=int, default=2, help="close anchors per exercise (default 2)")
    ap.add_argument("--seed-max-em", type=int, default=1250,
                    help="highest EM_ID of the migrated seed; rows above it are approved-batch rows")
    ap.add_argument("--allow-missing-description", action="store_true",
                    help="build the pack even if an exercise has no Description (tests only)")
    ap.add_argument("--out", help="write Markdown here instead of printing")
    args = ap.parse_args()

    _, exercises, _ = load(DATA / "exercises.csv")
    _, muscles, _ = load(DATA / "muscles.csv")
    _, em, _ = load(DATA / "exercise_muscle.csv")
    ex_by = {e["Exercise_ID"]: e for e in exercises}
    mu_name = {m["Muscle_ID"]: m["Specific_Muscle"] for m in muscles}
    rows_by = collections.defaultdict(list)
    for r in em:
        rows_by[r["Exercise_ID"]].append(r)
    analyzed = [ex_by[i] for i in rows_by if i in ex_by]

    missing = [i for i in args.ids if i not in ex_by]
    if missing:
        sys.exit(f"not in exercises.csv: {', '.join(missing)}")
    already = [i for i in args.ids if i in rows_by]
    if already:
        sys.exit(f"already analyzed (re-analysis is Phase 8): {', '.join(already)}")
    no_desc = [i for i in args.ids if not ex_by[i]["Description"].strip()]
    if no_desc and not args.allow_missing_description:
        sys.exit("no Description yet for: " + ", ".join(f"{i} ({ex_by[i]['Exercise_Name']})" for i in no_desc)
                 + "\nRun the setup interview first (PROCESS.md step 1a) and save the approved "
                   "Descriptions in data/exercises.csv. A scorer must not guess how an exercise is done.")

    def approved(ex_id):
        return any(int(r["EM_ID"]) > args.seed_max_em for r in rows_by[ex_id])

    chosen = collections.OrderedDict()   # anchor id -> why
    per_ex = collections.OrderedDict()   # batch exercise id -> (tags, [anchor ids], flag)
    for ex_id in args.ids:
        ex = ex_by[ex_id]
        tags = tags_of(ex["Exercise_Name"])
        scored = []
        for cand in analyzed:
            s, overlap = similarity(ex, cand)
            if tags and overlap == 0:
                continue  # a recognized pattern needs a shared pattern; names alone mislead
            s += 2 if approved(cand["Exercise_ID"]) else 0
            scored.append((s, cand["Exercise_ID"]))
        scored.sort(key=lambda x: (-x[0], x[1]))
        picks = [i for _, i in scored[:args.per_exercise]]
        flag = ""
        if not tags:
            flag = "pattern not recognized: check by hand"
        elif not picks:
            flag = "NO CLOSE ANCHOR: extra review; it anchors the rest once approved"
        else:
            uncovered = sorted(t for t in tags
                               if not any(t in tags_of(a["Exercise_Name"]) for a in analyzed))
            if uncovered:
                flag = ("partial: no analyzed exercise for " + ", ".join(uncovered)
                        + "; extra review of that aspect")
        per_ex[ex_id] = (tags, picks, flag)
        for p in picks:
            chosen.setdefault(p, f"closest to {ex_id}")

    # Scale anchors: highest and lowest mean of each exercise's top-5 intensities.
    def top5(ex_id):
        v = sorted((int(r["Intensity_Value"]) for r in rows_by[ex_id]), reverse=True)[:5]
        return sum(v) / len(v)
    pool = sorted((i for i in rows_by if i in ex_by), key=lambda i: (top5(i), i))
    for label, pick in (("scale: high", next((i for i in reversed(pool) if i not in chosen), None)),
                        ("scale: low", next((i for i in pool if i not in chosen), None))):
        if pick:
            chosen[pick] = label

    out = []
    out.append(f"# Input pack: anchors{(' for ' + args.batch) if args.batch else ''}\n")
    out.append("Anchors are already-analyzed exercises that show the intensity SCALE to use. Only each "
               "anchor's meaningful rows are shown (intensity 4 or higher, or Primary/Secondary). "
               "Do not copy an anchor's row count, and do not write filler rows at intensity 1-3.\n")
    out.append("## Exercises to analyze\n")
    out.append("| ID | Name | Category | Equipment | Movement | Pattern tags | Description |")
    out.append("|---|---|---|---|---|---|---|")
    for ex_id in args.ids:
        e = ex_by[ex_id]
        tags = ", ".join(sorted(per_ex[ex_id][0])) or "(none recognized)"
        out.append(f"| {ex_id} | {md_escape(e['Exercise_Name'])} | {e['Category']} | {e['Equipment']} | "
                   f"{e['Movement_Type']} | {tags} | {md_escape(e['Description'])} |")
    flags = [(i, f) for i, (_, _, f) in per_ex.items() if f]
    if flags:
        out.append("\n**Flags for the reviewer**\n")
        for i, f in flags:
            out.append(f"- {i} {ex_by[i]['Exercise_Name']}: {f}")
    out.append("\n## Anchors\n")
    for a_id, why in chosen.items():
        a = ex_by[a_id]
        src = "approved batch" if approved(a_id) else "migrated seed"
        out.append(f"### {a_id} {a['Exercise_Name']} ({why}; {src})\n")
        shown = [r for r in rows_by[a_id]
                 if int(r["Intensity_Value"]) >= 4 or r["Muscle_Role"] != "Stabilizer"]
        shown.sort(key=lambda r: (-int(r["Intensity_Value"]), r["Muscle_Role"], r["Muscle_ID"]))
        out.append(f"{len(shown)} of {len(rows_by[a_id])} rows shown.\n")
        out.append("| Muscle | Role | Intensity | Source | Contraction | Notes |")
        out.append("|---|---|---|---|---|---|")
        for r in shown:
            note = r["Notes"] if len(r["Notes"]) <= 110 else r["Notes"][:107] + "..."
            out.append(f"| {mu_name.get(r['Muscle_ID'], r['Muscle_ID'])} | {r['Muscle_Role']} | "
                       f"{r['Intensity_Value']} | {r['Intensity_Source']} | {r['Contraction_Type']} | "
                       f"{md_escape(note)} |")
        out.append("")
    text = "\n".join(out) + "\n"
    if args.out:
        pathlib.Path(args.out).write_text(text, encoding="utf-8")
        print(f"Wrote {args.out}: {len(args.ids)} exercises, {len(chosen)} anchors"
              + (f", {len(flags)} flag(s)" if flags else ""))
        for i, f in flags:
            print(f"  {i}: {f}")
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
