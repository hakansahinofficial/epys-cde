"""Compare two JSON summaries: which objects were added, removed or changed.

Example: python scripts/compare_summaries.py old.summary.json new.summary.json --out reports/diff.json
"""
import argparse
import json
import sys
from pathlib import Path

from common import use_utf8_output, write_json


def load(path):
    """Index objects by GlobalId. Repeated GlobalIds get a suffix so none is lost."""
    index = {}
    for o in json.loads(Path(path).read_text(encoding="utf-8"))["objects"]:
        key, n = o["GlobalId"], 2
        while key in index:
            key, n = f"{o['GlobalId']}#{n}", n + 1
        index[key] = o
    return index


def flatten(o):
    """{'Name': .., 'Pset_DoorCommon.FireRating': ..}"""
    flat = {k: v for k, v in o.items() if k not in ("GlobalId", "psets")}
    for pset, props in o["psets"].items():
        for name, value in props.items():
            flat[f"{pset}.{name}"] = value
    return flat


def compare(old, new):
    def brief(o):
        return {k: o[k] for k in ("GlobalId", "class", "Name", "storey")}

    changed = []
    for key in sorted(old.keys() & new.keys()):
        a, b = flatten(old[key]), flatten(new[key])
        fields = {f: {"old": a.get(f), "new": b.get(f)} for f in sorted(a.keys() | b.keys()) if a.get(f) != b.get(f)}
        if fields:
            changed.append(brief(new[key]) | {"changes": fields})
    return {
        "added": [brief(new[k]) for k in sorted(new.keys() - old.keys())],
        "removed": [brief(old[k]) for k in sorted(old.keys() - new.keys())],
        "changed": changed,
    }


def main():
    use_utf8_output()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("--out", type=Path, help="also write the full result as JSON")
    parser.add_argument("--limit", type=int, default=20, help="objects printed per group")
    args = parser.parse_args()

    result = compare(load(args.old), load(args.new))
    print(", ".join(f"{group}: {len(items)}" for group, items in result.items()))
    for group, items in result.items():
        for o in items[: args.limit]:
            print(f"  {group:8}{o['GlobalId']}  {o['class']}  {o['Name']}")
            for field, v in o.get("changes", {}).items():
                print(f"            {field}: {v['old']!r} -> {v['new']!r}")
        if len(items) > args.limit:
            print(f"  ... {len(items) - args.limit} more {group}")
    if args.out:
        write_json(args.out, result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
