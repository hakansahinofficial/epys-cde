"""Write seeded copies of the reference models with known errors (ground truth).

Each row of error_catalogue.csv produces one folder with one changed model:
  seeded/<error_id>/<CODE>/<file>.ifc    the changed copy
  seeded/manifest.json                   which objects were changed in each copy

The originals are only read. The same models, catalogue and --seed give
byte-identical copies. Check a seeded copy together with the other models:
  python scripts/run_checks.py --overlay seeded/E-MM-001 --reports reports/E-MM-001

injection_method is "method|key=value|key=value":
  delete_property  entity, pset, property, share (0-1, default 1)
  set_property     entity, pset, property, value, share
  set_attribute    entity, attribute, value, share
  shift_storey     delta_m, name (default: a random storey)
  duplicate_guid   entity

Example: python scripts/seed_errors.py --seed 42
"""
import argparse
import hashlib
import math
import random
import sys
from pathlib import Path

import ifcopenshell
import ifcopenshell.util.element as element_util
import ifcopenshell.util.unit as unit_util

from common import ROOT, find_models, read_csv, use_utf8_output, write_json


def choose(candidates, args, rng, total=None):
    """Pick a reproducible random share of the candidates (at least one).

    total: number the share refers to, when only some of the objects can be edited.
    """
    candidates = sorted(candidates, key=lambda e: e.GlobalId)
    if not candidates:
        raise ValueError("no object in the model matches this injection method")
    count = min(len(candidates), max(1, math.ceil((total or len(candidates)) * float(args.get("share", 1)))))
    return rng.sample(candidates, count)


def own_psets(element, name):
    """Property sets assigned to the object itself (not inherited from its type)."""
    return [r.RelatingPropertyDefinition for r in element.IsDefinedBy
            if r.is_a("IfcRelDefinesByProperties") and r.RelatingPropertyDefinition.is_a("IfcPropertySet")
            and r.RelatingPropertyDefinition.Name == name]


def type_has_property(element, pset_name, prop_name):
    element_type = element_util.get_type(element)
    return element_type is not None and prop_name in (element_util.get_pset(element_type, pset_name) or {})


def edit_property(model, args, rng, new_value=None):
    """Delete a property, or replace its value when new_value is given."""
    pset_name, prop_name = args["pset"], args["property"]
    elements = model.by_type(args["entity"])
    before = {e: (element_util.get_pset(e, pset_name) or {}).get(prop_name) for e in elements}
    candidates = [e for e in elements if before[e] is not None
                  and any(p.Name == prop_name for s in own_psets(e, pset_name) for p in s.HasProperties)]
    if new_value is None:
        # If the type carries the property too, the object would inherit it and nothing would be missing
        candidates = [e for e in candidates if not type_has_property(e, pset_name, prop_name)]
    chosen = choose(candidates, args, rng, total=sum(v is not None for v in before.values()))
    for e in chosen:
        for pset in own_psets(e, pset_name):
            kept = [p for p in pset.HasProperties if p.Name != prop_name]
            if new_value is not None:
                # A new property is created because Revit may share one between several sets
                for p in pset.HasProperties:
                    if p.Name == prop_name:
                        value = model.create_entity(p.NominalValue.is_a(), type(p.NominalValue.wrappedValue)(new_value))
                        kept.append(model.create_entity("IfcPropertySingleValue", Name=prop_name, NominalValue=value))
            pset.HasProperties = kept
    # Compare with the state before: a shared property set changes more objects than chosen
    return [e for e in elements if (element_util.get_pset(e, pset_name) or {}).get(prop_name) != before[e]]


def set_attribute(model, args, rng):
    chosen = choose(model.by_type(args["entity"]), args, rng)
    for e in chosen:
        setattr(e, args["attribute"], args["value"])
    return chosen


def shift_storey(model, args, rng):
    storeys = [s for s in model.by_type("IfcBuildingStorey") if args.get("name") in (None, s.Name)]
    storey = choose(storeys, {"share": 0}, rng)[0]
    delta = float(args["delta_m"]) / unit_util.calculate_unit_scale(model)
    storey.Elevation = (storey.Elevation or 0.0) + delta
    point = storey.ObjectPlacement.RelativePlacement.Location
    x, y, z = point.Coordinates
    # A new point is created because the old one may be shared with other placements
    storey.ObjectPlacement.RelativePlacement.Location = model.create_entity("IfcCartesianPoint", (x, y, z + delta))
    return [storey]


def duplicate_guid(model, args, rng):
    candidates = sorted(model.by_type(args["entity"]), key=lambda e: e.GlobalId)
    if len(candidates) < 2:
        raise ValueError("duplicate_guid needs at least two objects")
    first, second = rng.sample(candidates, 2)
    second.GlobalId = first.GlobalId
    return [first, second]


METHODS = {
    "delete_property": edit_property,
    "set_property": lambda model, args, rng: edit_property(model, args, rng, new_value=args["value"]),
    "set_attribute": set_attribute,
    "shift_storey": shift_storey,
    "duplicate_guid": duplicate_guid,
}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    use_utf8_output()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--catalogue", type=Path, default=ROOT / "requirements" / "error_catalogue.csv")
    parser.add_argument("--models", type=Path, default=ROOT / "models")
    parser.add_argument("--out", type=Path, default=ROOT / "seeded")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--only", nargs="*", help="error_ids to seed; default: all")
    args = parser.parse_args()

    if args.out.resolve() == args.models.resolve():
        parser.error("--out must not be the folder of the reference models")
    models = {}
    for _, code, path in find_models(args.models):
        models.setdefault(code, path)  # the first file of a discipline is the reference model

    manifest, failed = [], 0
    for row in read_csv(args.catalogue):
        error_id, source = row["error_id"], models.get(row["discipline"])
        if args.only and error_id not in args.only:
            continue
        if source is None:
            print(f"SKIP {error_id}: no {row['discipline']} model in {args.models}")
            continue
        method, *pairs = row["injection_method"].split("|")
        method_args = dict(p.split("=", 1) for p in pairs)
        model = ifcopenshell.open(str(source))
        try:
            affected = METHODS[method](model, method_args, random.Random(f"{args.seed}:{error_id}"))
        except (ValueError, KeyError) as e:
            print(f"ERROR {error_id}: {e}")
            failed += 1
            continue
        target = args.out / error_id / row["discipline"] / source.name
        target.parent.mkdir(parents=True, exist_ok=True)
        model.write(str(target))
        manifest.append({
            "error_id": error_id, "discipline": row["discipline"], "description": row["description"],
            "injection_method": row["injection_method"], "expected_detector": row["expected_detector"],
            "seed": args.seed, "source": source.name, "source_sha256": sha256(source), "seeded_sha256": sha256(target),
            "affected": [{"GlobalId": e.GlobalId, "class": e.is_a(), "Name": e.Name}
                         for e in sorted(affected, key=lambda e: (e.GlobalId, e.id()))],
        })
        print(f"OK  {error_id}: {len(affected)} object(s) changed -> {target}")
    write_json(args.out / "manifest.json", manifest)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
