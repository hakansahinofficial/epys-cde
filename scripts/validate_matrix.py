"""Validate the four CSV instruments before anything is generated from them.

Checks: columns and allowed values (JSON Schemas), unique IDs, references between
the files, and that IFC entities, predefined types and data types exist in IFC 4.3.

Example: python scripts/validate_matrix.py
Exit code: 0 = valid, 1 = errors found.
"""
import argparse
import json
import sys
from pathlib import Path

import ifcopenshell
from jsonschema import Draft202012Validator

from common import IFC_SCHEMA, ROOT, read_csv, use_utf8_output

# file name -> columns that together must be unique
TABLES = {
    "requirements_matrix": ["req_id"],
    "responsibility_matrix": ["item_id", "milestone"],
    "annex9_checklist": ["item_id"],
    "error_catalogue": ["error_id"],
}


def check_table(folder, name, key):
    """Return (rows, errors) for one CSV file."""
    path = folder / f"{name}.csv"
    if not path.exists():
        return [], [f"{name}.csv: file is missing"]
    rows = read_csv(path)
    schema = json.loads((folder / "schemas" / f"{name}.schema.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    errors, seen = [], {}
    for number, row in enumerate(rows, start=2):  # row 1 is the header
        where = f"{name}.csv row {number}"
        if None in row or None in row.values():
            errors.append(f"{where}: wrong number of columns (is a comma missing its quotes?)")
            continue
        for e in validator.iter_errors(row):
            errors.append(f"{where}: {'.'.join(map(str, e.path)) or 'row'}: {e.message}")
        value = tuple(row.get(k) for k in key)
        if value in seen:
            errors.append(f"{where}: duplicate {' + '.join(key)} {value}, first used in row {seen[value]}")
        seen.setdefault(value, number)
    return rows, errors


def check_ifc_names(rows):
    """Typing errors in IFC names would silently make a requirement untestable."""
    schema = ifcopenshell.schema_by_name(IFC_SCHEMA)
    errors = []
    for number, row in enumerate(rows, start=2):
        where = f"requirements_matrix.csv row {number}"
        try:
            entity = schema.declaration_by_name(row["ifc_entity"]).as_entity()
        except RuntimeError:
            entity = None
        if entity is None:
            errors.append(f"{where}: {row['ifc_entity']} is not an entity in {IFC_SCHEMA}")
            continue
        if row["predefined_type"]:
            allowed = []
            for a in entity.all_attributes():
                if a.name() == "PredefinedType":
                    allowed = a.type_of_attribute().declared_type().as_enumeration_type().enumeration_items()
            # A value outside the list is legal IFC only as a user-defined type, so ask for a fix
            if row["predefined_type"] not in allowed:
                errors.append(f"{where}: {row['predefined_type']} is not a predefined type of {row['ifc_entity']}")
        if row["data_type"]:
            try:
                schema.declaration_by_name(row["data_type"])
            except RuntimeError:
                errors.append(f"{where}: {row['data_type']} is not a data type in {IFC_SCHEMA}")
        if row["pset"] and not row["property"]:
            errors.append(f"{where}: pset is given but property is empty")
        if row["pset"] and not row["data_type"]:
            errors.append(f"{where}: a property needs a data_type (IDS 1.0)")
        if not row["req_id"].startswith(row["discipline"] + "-"):
            errors.append(f"{where}: req_id {row['req_id']} does not match discipline {row['discipline']}")
    return errors


def check_references(tables):
    reqs = {r["req_id"] for r in tables["requirements_matrix"]}
    items = {r["item_id"] for r in tables["annex9_checklist"]}
    errors = []
    for n, r in enumerate(tables["responsibility_matrix"], start=2):
        if r["item_id"] not in reqs | items:
            errors.append(f"responsibility_matrix.csv row {n}: unknown item_id {r['item_id']}")
    for n, r in enumerate(tables["error_catalogue"], start=2):
        if r["annex9_item"] and r["annex9_item"] not in items:
            errors.append(f"error_catalogue.csv row {n}: unknown annex9_item {r['annex9_item']}")
        kind, _, target = r["expected_detector"].partition(":")
        if kind == "IDS" and target not in reqs:
            errors.append(f"error_catalogue.csv row {n}: unknown requirement {target} in expected_detector")
    return errors


def main():
    use_utf8_output()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--requirements", type=Path, default=ROOT / "requirements", help="folder with the CSV files")
    args = parser.parse_args()

    tables, errors = {}, []
    for name, key in TABLES.items():
        tables[name], found = check_table(args.requirements, name, key)
        errors += found
    if not errors:  # the next checks assume well-formed rows
        errors = check_ifc_names(tables["requirements_matrix"]) + check_references(tables)

    for e in errors:
        print("ERROR", e)
    if not errors:
        print("OK  " + ", ".join(f"{name}: {len(rows)} rows" for name, rows in tables.items()))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
