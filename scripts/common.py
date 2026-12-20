"""Shared constants and helpers for the CDE scripts."""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IFC_SCHEMA = "IFC4X3_ADD2"

DISCIPLINES = {
    "MM": "Architecture", "IM": "Interior", "ST": "Structure", "EE": "Electrical",
    "MK": "Mechanical", "HR": "Survey", "AL": "Infrastructure", "PY": "Landscape",
    "ZE": "Geotechnical", "YN": "Fire", "GS": "Solar", "AK": "Acoustics",
}

# Git tag of the milestone -> stage name used in requirements_matrix.csv
MILESTONES = {
    "M1-permit": "permit",
    "M2-asbuilt": "asbuilt",
    "M3-occupancy": "occupancy",
    "M4-handover": "handover",
}

# Git tag of the milestone -> folder that holds its models
FOLDERS = {
    "M1-permit": "permit",
    "M2-asbuilt": "permit-occupancy",
    "M3-occupancy": "permit-occupancy",
    "M4-handover": "operations",
}


def use_utf8_output():
    """Print Turkish characters correctly on Windows consoles and in CI."""
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")


def read_csv(path):
    """Read a CSV as a list of dicts. Accepts ',' and ';' (Turkish Excel saves ';')."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        header = f.readline()
        f.seek(0)
        delimiter = ";" if header.count(";") > header.count(",") else ","
        reader = csv.DictReader(f, delimiter=delimiter)
        return [{k: (v.strip() if isinstance(v, str) else v) for k, v in row.items()} for row in reader]


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=1)
    path.write_text(text + "\n", encoding="utf-8", newline="\n")


def find_models(models_dir, overlay=None):
    """Return [(label, code, path)] for <models_dir>/<CODE>/*.ifc.

    overlay: optional second folder of the same shape. Disciplines found there
    replace those in models_dir (used to check a seeded model with the others).
    """
    found = []
    for code in DISCIPLINES:
        files = sorted((Path(overlay) / code).glob("*.ifc")) if overlay else []
        files = files or sorted((Path(models_dir) / code).glob("*.ifc"))
        for path in files:
            label = code if len(files) == 1 else f"{code}_{path.stem}"
            found.append((label, code, path))
    return found
