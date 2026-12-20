"""Check every model against its IDS file and against the other models.

Per model:    IDS requirements, IFC schema, missing and repeated GlobalIds
Cross-model:  same IfcProject attributes, same georeferencing, same storey names and
              elevations, no object GlobalId used in two models
Lengths are converted to metres first, because models may use different units.
A discipline prefix in storey names (MM-BNK-K01) is ignored in the comparison.

Reports in <reports>/<milestone>/: one JSON, HTML and BCF per model, cross_model.json
and .bcf, index.html (overview), summary.json and summary.md (pull request comment).

Example: python scripts/run_checks.py --milestone M1-permit
Exit code: 0 = all passed, 1 = errors found, 2 = nothing to check. Warnings do not fail.
"""
import argparse
import html
import os
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import ifcopenshell
import ifcopenshell.util.element as element_util
import ifcopenshell.util.geolocation as geo_util
import ifcopenshell.util.placement as placement_util
import ifcopenshell.util.unit as unit_util
from bcf.v2.bcfxml import BcfXml
from ifctester import ids, reporter

from common import DISCIPLINES, FOLDERS, IFC_SCHEMA, MILESTONES, ROOT, find_models, use_utf8_output, write_json

LISTED_GUIDS = 50  # GlobalIds listed per issue in the reports


def issue(check, severity, models, message, guids=()):
    guids = list(guids)
    return {"check": check, "severity": severity, "models": models, "message": message,
            "object_count": len(guids), "global_ids": guids[:LISTED_GUIDS]}


# ---------- one model ----------

def read_facts(model):
    """Collect what the cross-model checks need, in comparable form (metres, degrees)."""
    scale = unit_util.calculate_unit_scale(model)

    def metres(value):
        return round((value or 0.0) * scale, 3) + 0.0

    project = model.by_type("IfcProject")[0]
    georef = {}
    for site in model.by_type("IfcSite")[:1]:
        for name in ("RefLatitude", "RefLongitude"):
            dms = getattr(site, name)
            georef[name] = round(geo_util.dms2dd(*dms), 6) if dms else None
        georef["RefElevation (m)"] = metres(site.RefElevation)
        if site.ObjectPlacement:
            matrix = placement_util.get_local_placement(site.ObjectPlacement)
            georef["Site origin (m)"] = [metres(float(v)) for v in matrix[:3, 3]]
        for name, value in (element_util.get_pset(site, "ProjectGlobalPositioning") or {}).items():
            if name != "id":
                georef[f"ProjectGlobalPositioning.{name}"] = value
    for context in model.by_type("IfcGeometricRepresentationContext", include_subtypes=False):
        if context.ContextType == "Model" and context.TrueNorth:
            georef["True north"] = [round(v, 6) + 0.0 for v in context.TrueNorth.DirectionRatios]
    for conversion in model.by_type("IfcMapConversion"):
        for name in ("Eastings", "Northings", "OrthogonalHeight", "XAxisAbscissa", "XAxisOrdinate", "Scale"):
            georef[f"IfcMapConversion.{name}"] = getattr(conversion, name)
        georef["IfcProjectedCRS.Name"] = conversion.TargetCRS.Name

    return {
        "project": {a: getattr(project, a) for a in ("Name", "LongName", "Phase", "Description", "ObjectType")},
        "georef": georef,
        "has_map_conversion": bool(model.by_type("IfcMapConversion")),
        "storeys": {s.Name or "(no name)": metres(s.Elevation) for s in model.by_type("IfcBuildingStorey")},
        "unit_scale": scale,
        "guids": [e.GlobalId for e in model.by_type("IfcElement") + model.by_type("IfcSpace")],
    }


def own_checks(model, label):
    issues = []
    if model.schema_identifier != IFC_SCHEMA:
        issues.append(issue("schema", "error", [label], f"Schema is {model.schema_identifier}, expected {IFC_SCHEMA}"))
    by_guid = defaultdict(list)
    for e in model.by_type("IfcRoot"):
        by_guid[e.GlobalId].append(e)
    for guid, entities in by_guid.items():
        classes = ", ".join(f"{n} {c}" for c, n in Counter(e.is_a() for e in entities).items())
        if not guid:  # GlobalId is mandatory in IFC
            issues.append(issue("missing_guid", "error", [label], f"{len(entities)} object(s) have no GlobalId: {classes}"))
        elif len(entities) > 1:
            issues.append(issue("duplicate_guid", "error", [label], f"GlobalId used {len(entities)} times: {classes}", [guid]))
    return issues


def check_model(job):
    """Runs in its own process: opening, IDS check and reports of one model."""
    label, code, path, ids_path, out_dir = job
    model = ifcopenshell.open(str(path))
    document = ids.open(str(ids_path))
    document.validate(model, filepath=str(path))

    specifications = []
    for s in document.specifications:
        failures = [{"GlobalId": getattr(f["element"], "GlobalId", None), "class": f["element"].is_a(),
                     "Name": getattr(f["element"], "Name", None), "reason": f["reason"]}
                    for facet in s.requirements for f in facet.failures]
        applicable = len(s.applicable_entities)
        status = "fail" if not s.status else ("pass" if applicable else "not applicable")
        if status == "fail" and not failures:
            failures = [{"GlobalId": None, "class": None, "Name": None, "reason": "No such object in the model"}]
        specifications.append({"req_id": s.name.split(" ")[0], "name": s.name, "status": status,
                               "applicable": applicable, "failed": len(failures), "failures": failures})

    report = reporter.Html(document)
    report.report()
    report.to_file(str(out_dir / f"{label}.html"))
    if any(s["status"] == "fail" for s in specifications):
        report = reporter.Bcf(document)
        report.report()
        report.to_file(str(out_dir / f"{label}.bcf"))

    return {"model": label, "discipline": code, "file": path.name, "ids": ids_path.name,
            "specifications": specifications, "issues": own_checks(model, label)}, read_facts(model)


# ---------- all models together ----------

def compare(check, values):
    """values: {model: {field: value}}. One issue per field that is not equal everywhere.

    The value shared by most models is taken as correct; with a tie all models are named.
    """
    issues = []
    for field in sorted({f for v in values.values() for f in v}):
        groups = defaultdict(list)
        for label, fields in values.items():
            groups[str(fields.get(field, "(missing)"))].append(label)
        if len(groups) == 1:
            continue
        ranked = sorted(groups.values(), key=len, reverse=True)
        tie = len(ranked[0]) == len(ranked[1])
        blamed = [m for g in (ranked if tie else ranked[1:]) for m in g]
        text = "; ".join(f"{value} in {', '.join(labels)}" for value, labels in groups.items())
        issues.append(issue(check, "error", blamed, f"{field}: {text}"))
    return issues


def cross_checks(facts, codes):
    if len(facts) < 2:
        return []

    def without_prefix(label):
        prefix = re.compile(rf"^{codes[label]}[-_ ]")
        return {prefix.sub("", name): elevation for name, elevation in facts[label]["storeys"].items()}

    issues = compare("project_attributes", {m: f["project"] for m, f in facts.items()})
    issues += compare("georeferencing", {m: f["georef"] for m, f in facts.items()})
    issues += compare("storeys", {m: without_prefix(m) for m in facts})

    missing = [m for m, f in facts.items() if not f["has_map_conversion"]]
    if missing:
        issues.append(issue("georeferencing", "warning", missing, "No IfcMapConversion: map coordinates are not in the IFC 4.3 standard place"))
    units = compare("units", {m: {"Length unit in metres": f["unit_scale"]} for m, f in facts.items()})
    issues += [u | {"severity": "warning"} for u in units]

    used_in = defaultdict(set)
    for label, f in facts.items():
        for guid in f["guids"]:
            used_in[guid].add(label)
    shared = defaultdict(list)  # group by the set of models, one issue per group
    for guid, labels in used_in.items():
        if len(labels) > 1:
            shared[tuple(sorted(labels))].append(guid)
    for labels, guids in shared.items():
        issues.append(issue("duplicate_guid", "error", list(labels), f"{len(guids)} object(s) have the same GlobalId in {', '.join(labels)}", sorted(guids)))
    return issues


# ---------- reports ----------

def write_cross_bcf(path, issues):
    bcf = BcfXml.create_new("Cross-model checks")
    for i in issues:
        text = i["message"] + ("\nGlobalIds: " + ", ".join(i["global_ids"]) if i["global_ids"] else "")
        bcf.add_topic(f"{i['check']} - {', '.join(i['models'])}", text, "run_checks.py")
    bcf.save_project(str(path))


def build_summary(milestone, results, cross):
    rows = []
    for r in results:
        own = [i for i in r["issues"] + [c for c in cross if r["model"] in c["models"]] if i["severity"] == "error"]
        ids_issues = sum(s["failed"] for s in r["specifications"])
        rows.append({
            "model": r["model"], "discipline": DISCIPLINES[r["discipline"]], "file": r["file"],
            "status": "pass" if not ids_issues and not own else "fail",
            "ids_passed": sum(s["status"] != "fail" for s in r["specifications"]), "ids_total": len(r["specifications"]),
            "ids_issues": ids_issues, "model_issues": len(own),
            "failed_requirements": [s["req_id"] for s in r["specifications"] if s["status"] == "fail"],
            "failed_checks": sorted({i["check"] for i in own}),
        })
    problems = [i for r in results for i in r["issues"]] + cross
    errors = [i for i in problems if i["severity"] == "error"]
    return {"milestone": milestone, "status": "fail" if any(r["status"] == "fail" for r in rows) else "pass",
            "issue_count": sum(r["ids_issues"] for r in rows) + len(errors),
            "models": rows, "errors": errors, "warnings": [i for i in problems if i["severity"] == "warning"]}


def to_markdown(summary):
    def cell(text):
        return str(text).replace("|", "\\|").replace("\n", " ")

    lines = [f"### CDE checks for {summary['milestone']}: {summary['status'].upper()}, {summary['issue_count']} issue(s)", "",
             "| Model | Result | IDS requirements | IDS issues | Other issues | Failed |", "|---|---|---|---|---|---|"]
    for r in summary["models"]:
        failed = ", ".join(r["failed_requirements"] + r["failed_checks"]) or "-"
        lines.append(f"| {cell(r['model'])} {r['discipline']} | {r['status'].upper()} | {r['ids_passed']}/{r['ids_total']} "
                     f"| {r['ids_issues']} | {r['model_issues']} | {cell(failed)} |")
    for title in ("errors", "warnings"):
        if summary[title]:
            lines += ["", f"**Model and cross-model {title}**", ""]
            lines += [f"- `{i['check']}` ({cell(', '.join(i['models']))}): {cell(i['message'])}" for i in summary[title][:20]]
            if len(summary[title]) > 20:
                lines.append(f"- ... {len(summary[title]) - 20} more in the report")
    return "\n".join(lines) + "\n"


def to_html(summary, out_dir):
    e = html.escape
    rows = ""
    for r in summary["models"]:
        links = f'<a href="{e(r["model"])}.html">report</a>'
        if (out_dir / f"{r['model']}.bcf").exists():
            links += f' <a href="{e(r["model"])}.bcf">BCF</a>'
        failed = ", ".join(r["failed_requirements"] + r["failed_checks"]) or "-"
        rows += (f'<tr class="{r["status"]}"><td>{e(r["model"])} {e(r["discipline"])}</td><td>{r["status"].upper()}</td>'
                 f'<td>{r["ids_passed"]}/{r["ids_total"]}</td><td>{r["ids_issues"]}</td><td>{r["model_issues"]}</td>'
                 f'<td>{e(failed)}</td><td>{links}</td></tr>\n')
    lists = ""
    for title in ("errors", "warnings"):
        items = "".join(f"<li><b>{e(i['check'])}</b> ({e(', '.join(i['models']))}): {e(i['message'])}</li>\n" for i in summary[title])
        lists += f"<h2>Model and cross-model {title}</h2><ul>{items or '<li>None</li>'}</ul>"
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>CDE checks {e(summary['milestone'])}</title>
<style>body{{font:15px/1.5 system-ui,sans-serif;max-width:70rem;margin:2rem auto;padding:0 1rem}}table{{border-collapse:collapse}}
td,th{{border:1px solid #bbb;padding:.3rem .7rem;text-align:left}}.fail td:nth-child(2){{color:#a11;font-weight:600}}
.pass td:nth-child(2){{color:#161;font-weight:600}}</style></head><body>
<h1>{e(summary['milestone'])}: {summary['status'].upper()}, {summary['issue_count']} issue(s)</h1>
<table><tr><th>Model</th><th>Result</th><th>IDS requirements</th><th>IDS issues</th><th>Other issues</th><th>Failed</th><th>Files</th></tr>
{rows}</table>{lists}</body></html>"""


def main():
    use_utf8_output()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--milestone", choices=MILESTONES, default="M1-permit")
    parser.add_argument("--models", type=Path, help="default: the folder of the milestone, for example permit/")
    parser.add_argument("--overlay", type=Path, help="folder whose disciplines replace those in --models (seeded copies)")
    parser.add_argument("--ids", type=Path, default=ROOT / "ids")
    parser.add_argument("--reports", type=Path, default=ROOT / "reports")
    parser.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1), help="models checked in parallel")
    args = parser.parse_args()
    args.models = args.models or ROOT / FOLDERS[args.milestone]

    out_dir = args.reports / args.milestone
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.iterdir():  # reports of models that no longer exist must not survive
        if old.suffix in (".json", ".html", ".bcf", ".md"):
            old.unlink()

    models = find_models(args.models, args.overlay)
    if not models:
        (out_dir / "summary.md").write_text(f"### CDE checks for {args.milestone}: no IFC models found\n", encoding="utf-8")
        print(f"No IFC files found in {args.models}")
        return 2
    jobs = []
    for label, code, path in models:
        ids_path = args.ids / f"{code}_{args.milestone}.ids"
        if not ids_path.exists():
            parser.error(f"{ids_path} is missing. Run generate_ids.py first.")
        jobs.append((label, code, path, ids_path, out_dir))

    results, facts = [], {}
    with ProcessPoolExecutor(args.jobs) as pool:
        for result, model_facts in pool.map(check_model, jobs):
            results.append(result)
            facts[result["model"]] = model_facts
            write_json(out_dir / f"{result['model']}.json", result)

    cross = cross_checks(facts, {label: code for label, code, _ in models})
    write_json(out_dir / "cross_model.json", {"models": list(facts), "issues": cross})
    if cross:
        write_cross_bcf(out_dir / "cross_model.bcf", cross)
    summary = build_summary(args.milestone, results, cross)
    write_json(out_dir / "summary.json", summary)
    (out_dir / "summary.md").write_text(to_markdown(summary), encoding="utf-8", newline="\n")
    (out_dir / "index.html").write_text(to_html(summary, out_dir), encoding="utf-8")
    print(to_markdown(summary))
    print(f"Reports: {out_dir}")
    return 1 if summary["status"] == "fail" else 0


if __name__ == "__main__":
    sys.exit(main())
