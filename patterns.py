"""
patterns.py: movement patterns and the muscles each pattern must (or must not) work.

Shared by pick_anchors.py (finds anchors by pattern) and validate_data.py (right-muscle check).
Edit this table when a new kind of exercise appears. An exercise that matches no pattern is
flagged "pattern not recognized" by pick_anchors.py and skipped by the right-muscle check.

PATTERNS: (tag, regex on the lower-cased exercise name). An exercise can match several tags.

EXPECT: per tag, which muscle groups (muscle_groups.csv Group_IDs) the analysis must reflect.
  "any"    at least one Primary row must belong to one of these groups, or the check warns.
  "forbid" no Primary row may belong to these groups, or the check ERRORS (a curl crediting the
           triceps, or a triceps exercise crediting the biceps, is a wrong-muscle mistake).
Group IDs: MG0001 Tibialis, 02 Peroneals, 03 Calves, 04 Quadriceps, 05 Hamstring, 06 Gluteus,
07 Adductors, 08 Hip Flexor, 09 Abdominals (also Erector Spinae, QL), 10 Trapezius, 11 Latissimus
Dorsi, 12 Rhomboids, 13 Levator Scapulae, 14 Rotator Cuff, 15 Deltoids, 16 Pectorals, 17 Serratus
Anterior, 18 Subclavius, 19 Triceps, 20 Biceps, 21 Brachialis, 22 Forearms.
"""
import re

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

EXPECT = {
    "curl": {"any": {"MG0020", "MG0021"}, "forbid": {"MG0019"}},
    "triceps": {"any": {"MG0019"}, "forbid": {"MG0020", "MG0021"}},
    "dip": {"any": {"MG0016", "MG0019"}},
    "pushup": {"any": {"MG0016", "MG0019", "MG0015"}},
    "hpush": {"any": {"MG0016", "MG0019", "MG0015"}},
    "overhead_press": {"any": {"MG0015"}},
    "lateral_raise": {"any": {"MG0015"}},
    "squat": {"any": {"MG0004", "MG0006"}},
    "lunge": {"any": {"MG0004", "MG0006"}},
    "hinge": {"any": {"MG0005", "MG0006", "MG0009"}},
    "hip_thrust": {"any": {"MG0006"}},
    "nordic": {"any": {"MG0005"}},
    "leg_extension": {"any": {"MG0004"}, "forbid": {"MG0005"}},
    "row": {"any": {"MG0010", "MG0011", "MG0012"}},
    "vertical_pull": {"any": {"MG0011"}},
    "rear_delt_upper_back": {"any": {"MG0015", "MG0010", "MG0012"}},
    "calf": {"any": {"MG0003"}},
    "tibialis": {"any": {"MG0001"}},
    "core": {"any": {"MG0009", "MG0008"}},
}


def tags_of(name):
    n = name.lower()
    return {t for t, rx in PATTERNS if re.search(rx, n)}
