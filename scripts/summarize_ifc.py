"""Write a JSON summary of each IFC model so that Git can show meaningful differences.

Each object has: GlobalId, IFC class, PredefinedType, Name, storey and property set
values. Geometry is left out. Objects are sorted by GlobalId.

Examples:
  python scripts/summarize_ifc.py                      (all models in permit/, next to each IFC file)
  python scripts/summarize_ifc.py "permit/MM/04_BIM Models/x.ifc" --out reports/summaries
"""
import argparse
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import ifcopenshell
import ifcopenshell.util.element as element_util

from common import ROOT, find_models, use_utf8_output, write_json


def clean(value):
    """Make a value JSON friendly and hide floating point noise (3499.9999999999995)."""
    if isinstance(value, float):
        return round(value, 6) + 0.0
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if isinstance(value, dict):
        return {k: clean(v) for k, v in sorted(value.items()) if k != "id"}
    if isinstance(value, ifcopenshell.entity_instance):
        return str(value.is_a())
    return value


def storey_name(element):
    container = element_util.get_container(element, ifc_class="IfcBuildingStorey")
    if container is None:  # spaces are decomposed from, not contained in, a storey
        parent = element_util.get_aggregate(element)
        while parent is not None and not parent.is_a("IfcBuildingStorey"):
            parent = element_util.get_aggregate(parent)
        container = parent
    return container.Name if container else None


def summarize(path):
    model = ifcopenshell.open(str(path))
    objects = []
    for e in model.by_type("IfcProject") + model.by_type("IfcProduct"):
        objects.append({
            "GlobalId": e.GlobalId,
            "class": e.is_a(),
            "PredefinedType": element_util.get_predefined_type(e),
            "Name": e.Name,
            "storey": storey_name(e) if e.is_a("IfcProduct") else None,
            "psets": clean(element_util.get_psets(e)),
        })
    objects.sort(key=lambda o: (o["GlobalId"], o["class"], o["Name"] or ""))
    return {"file": Path(path).name, "schema": model.schema_identifier, "object_count": len(objects),
            "objects": objects}


def run(job):
    path, target = job
    data = summarize(path)
    write_json(target, data)
    return f"OK  {target} ({data['object_count']} objects)"


def main():
    use_utf8_output()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("ifc", nargs="*", type=Path, help="IFC files; default: every file in --models")
    parser.add_argument("--models", type=Path, default=ROOT / "permit", help="permit, permit-occupancy or operations")
    parser.add_argument("--out", type=Path, help="output folder; default: next to each IFC file")
    parser.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1), help="models processed in parallel")
    args = parser.parse_args()

    paths = args.ifc or [path for _, _, path in find_models(args.models)]
    if not paths:
        print(f"No IFC files found in {args.models}")
        return 0
    jobs = [(p, (args.out or p.parent) / f"{p.stem}.summary.json") for p in paths]
    with ProcessPoolExecutor(args.jobs) as pool:
        for line in pool.map(run, jobs):
            print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
