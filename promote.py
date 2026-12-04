#!/usr/bin/env python3
"""
promote.py: add an approved worksheet to data/exercise_muscle.csv.

    python3 promote.py batch-02.csv            # dry run: validates, shows what would be added
    python3 promote.py batch-02.csv --apply    # appends rows, re-bakes index.html, runs _test.js

Never commits and never pushes. The worksheet must pass `validate_data.py --worksheet`
(no errors). New EM_IDs continue from the highest existing EM_ID. Rows are appended
as given, so approve the worksheet (owner review, second pass) before running with --apply.
"""
import argparse
import csv
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).parent
FACT = ROOT / "data" / "exercise_muscle.csv"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("worksheet")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    v = subprocess.run([sys.executable, str(ROOT / "validate_data.py"), "--worksheet", args.worksheet],
                       capture_output=True, text=True)
    sys.stdout.write(v.stdout)
    if v.returncode != 0:
        sys.exit("validation failed; nothing changed")

    with open(FACT, newline="", encoding="utf-8") as f:
        rd = csv.DictReader(f)
        header = rd.fieldnames
        last = max(int(r["EM_ID"]) for r in rd)
    with open(args.worksheet, newline="", encoding="utf-8") as f:
        ws = list(csv.DictReader(f))
    for r in ws:
        r["Notes"].encode("ascii")  # snapshot is read with atob: keep text ASCII

    new = []
    for i, r in enumerate(ws, start=last + 1):
        row = {"EM_ID": str(i)}
        row.update({c: r[c] for c in header if c != "EM_ID"})
        new.append(row)
    ex = sorted({r["Exercise_ID"] for r in ws})
    print(f"{len(new)} row(s) for {', '.join(ex)}: EM_ID {last + 1} to {last + len(new)}")
    if not args.apply:
        print("Dry run. Add --apply to write.")
        return

    with open(FACT, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=header, lineterminator="\n")
        w.writerows(new)
    subprocess.run([sys.executable, str(ROOT / "build_preview.py")], check=True)
    subprocess.run([sys.executable, str(ROOT / "validate_data.py")], check=True)
    node = shutil.which("node") or next((p for p in ("/usr/local/opt/node@24/bin/node", "/opt/homebrew/bin/node")
                                         if pathlib.Path(p).exists()), None)
    if node:
        subprocess.run([node, str(ROOT / "_test.js")], check=True)
    else:
        print("WARNING: node not found, so _test.js did NOT run. Run it before pushing.")
    print("Applied. Review `git diff --stat`, then commit (do not push without the owner's yes).")


if __name__ == "__main__":
    main()
