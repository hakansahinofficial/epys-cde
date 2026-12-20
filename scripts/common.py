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

# Folders of every discipline, the same in each stage. IFC files and their summaries are in MODEL_FOLDER.
MODEL_FOLDER = "04_BIM Models"
SUBFOLDERS = [
    "01_Calculations", "02_WIP_Mark-ups", "03_Approved_Mark-ups", MODEL_FOLDER, "05_Review",
    "06_Draft_Package", "07_Final_Package", "08_RFI", "09_PPT", "10_Report", "11_Specs",
    "12_Technical_Note", "13_TIDP", "14_QA_Checklists", "15_WIR", "16_Site_Photos",
]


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
    """Return [(label, code, path)] for the IFC files of each discipline.

    They are in <models_dir>/<CODE>/04_BIM Models/ or directly in <models_dir>/<CODE>/
    (test and seeded models). Other subfolders, such as 06_Draft_Package, are not checked.

    overlay: optional second folder of the same shape. Disciplines found there
    replace those in models_dir (used to check a seeded model with the others).
    """
    def ifc_files(folder):
        return sorted([*folder.glob("*.ifc"), *(folder / MODEL_FOLDER).glob("*.ifc")])

    found = []
    for code in DISCIPLINES:
        files = ifc_files(Path(overlay) / code) if overlay else []
        files = files or ifc_files(Path(models_dir) / code)
        for path in files:
            label = code if len(files) == 1 else f"{code}_{path.stem}"
            found.append((label, code, path))
    return found
