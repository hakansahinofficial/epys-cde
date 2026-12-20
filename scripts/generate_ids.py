"""Generate IDS 1.0 files from the requirements matrix, one per discipline per milestone.

How a matrix row becomes an IDS specification:
  - applicability: ifc_entity (+ predefined_type)
  - requirement:   property in pset; an empty pset means an IFC attribute
  - required=yes:  at least one such entity must exist and each must carry the value
  - required=no:   absence passes; a value with the wrong data type fails
Rows with discipline ALL go into every file.

Example: python scripts/generate_ids.py
"""
import argparse
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from ifctester import ids

from common import DISCIPLINES, IFC_SCHEMA, MILESTONES, ROOT, read_csv, use_utf8_output


def make_specification(row):
    required = row["required"] == "yes"
    cardinality = "required" if required else "optional"
    spec = ids.Specification(
        name=f"{row['req_id']} {row['information_item']}",
        minOccurs=1 if required else 0,
        maxOccurs="unbounded",
        ifcVersion=[IFC_SCHEMA],
        identifier=row["req_id"],
        description=f"Source ({row['source_type']}): {row['source_ref']}",
    )
    spec.applicability.append(
        ids.Entity(name=row["ifc_entity"].upper(), predefinedType=row["predefined_type"] or None)
    )
    if row["pset"]:
        spec.requirements.append(
            ids.Property(propertySet=row["pset"], baseName=row["property"],
                         dataType=row["data_type"].upper(), cardinality=cardinality)
        )
    elif row["property"]:
        spec.requirements.append(ids.Attribute(name=row["property"], cardinality=cardinality))
    return spec


def write_ids(document, path):
    """Write indented XML (readable Git diffs) and check it against the IDS 1.0 schema."""
    ET.register_namespace("", "http://standards.buildingsmart.org/IDS")
    ET.register_namespace("xs", "http://www.w3.org/2001/XMLSchema")
    root = ET.fromstring(document.to_string())
    ET.indent(root)
    text = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")
    ids.open(str(path), validate=True)


def main():
    use_utf8_output()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--matrix", type=Path, default=ROOT / "requirements" / "requirements_matrix.csv")
    parser.add_argument("--out", type=Path, default=ROOT / "ids")
    args = parser.parse_args()

    rows = read_csv(args.matrix)
    args.out.mkdir(parents=True, exist_ok=True)
    written = 0
    for code, discipline in DISCIPLINES.items():
        for milestone, stage in MILESTONES.items():
            selected = [r for r in rows if r["discipline"] in ("ALL", code) and stage in r["stages"].split("|")]
            path = args.out / f"{code}_{milestone}.ids"
            if not selected:
                path.unlink(missing_ok=True)  # do not leave an outdated file behind
                print(f"SKIP {path.name}: no requirements for this milestone")
                continue
            document = ids.Ids(title=f"{code} {discipline} - {milestone}",
                               description="Generated from requirements_matrix.csv. Do not edit by hand.",
                               purpose="e-PYS information requirements", milestone=milestone)
            document.specifications = [make_specification(r) for r in selected]
            write_ids(document, path)
            written += 1
    print(f"OK  {written} IDS files written to {args.out}")


if __name__ == "__main__":
    sys.exit(main())
