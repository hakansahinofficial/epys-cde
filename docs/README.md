# Git-based CDE for the e-PYS pilot

A Common Data Environment (CDE) for one mixed-use building, kept in a Git repository. It is a
research prototype for a master's thesis on Turkey's digital building permit (e-PYS).

Three tables drive it:

1. **What** is needed: `requirements/requirements_matrix.csv`
2. **Who** produces, checks and accepts it: `requirements/responsibility_matrix.csv`
3. **When** it is delivered: the `stages` and `milestone` columns, and Git tags M1 to M4

## ISO 19650 in this repository

| ISO 19650 concept | Here | In plain language |
|---|---|---|
| Information requirements | `requirements/`, `ids/` | The questions every model must answer, for people (CSV) and for software (IDS) |
| Information container | an IFC file in `permit/<CODE>/04_BIM Models/` (later `permit-occupancy/`, `operations/`) | One discipline, one model |
| Work in progress | branches `permit/wip/MM`, `permit/wip/ST`, ... | A team's own desk |
| Shared | branch `permit/shared` | Checked by software, usable by the other teams |
| Published | branch `main` | Approved by people |
| Archive | Git history and the tags `M1-permit` ... `M4-handover` | What was delivered, when and by whom |
| Check, review, approve | pull request | Nobody changes a `shared` branch or `main` without a visible request |
| Responsibility matrix | `responsibility_matrix.csv`, CODEOWNERS | Who does what |
| Status and revision | branch and commit | The place tells the status, the commit tells the revision |

The stages `permit-occupancy` and `operations` have their own work and shared branches. The folder
or branch prefix tells the stage, `wip`, `shared` or `main` tells the status.

See [cde_workflow.md](cde_workflow.md) for the daily steps and
[branch_protection.md](branch_protection.md) for settings that are not enabled yet.

## Folders

| Folder | Content |
|---|---|
| `requirements/` | The CSV tables and their JSON Schemas |
| `ids/` | Generated IDS 1.0 files, one per discipline per milestone. Do not edit |
| `permit/<CODE>/` | 16 folders for the building permit (M1). `04_BIM Models` holds the IFC 4.3 file (Git LFS) and its JSON summary |
| `permit-occupancy/<CODE>/` | The same for as-built and occupancy permit (M2, M3) |
| `operations/<CODE>/` | The same for handover and operation (M4) |
| `scripts/` | Python tools |
| `reports/` | Local check results, not stored in Git |
| `tests/` | Synthetic models and an end-to-end test |

Disciplines: MM architecture, IM interior, ST structure, EE electrical, MK mechanical, HR survey,
AL infrastructure, PY landscape, ZE geotechnical, YN fire, GS solar, AK acoustics.

## Install

Python 3.13, Git and Git LFS are needed.

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Scripts

Run them from the repository folder. Every script explains its options with `--help`.

| Command | What it does |
|---|---|
| `python scripts/validate_matrix.py` | Finds mistakes in the CSV tables |
| `python scripts/generate_ids.py` | Writes the IDS files from the requirements matrix |
| `python scripts/run_checks.py --milestone M1-permit` | Checks all models, writes `reports/M1-permit/index.html` |
| `python scripts/summarize_ifc.py` | Writes a readable JSON summary next to each IFC file |
| `python scripts/compare_summaries.py old.json new.json` | Lists added, removed and changed objects |
| `python scripts/seed_errors.py` | Writes copies of the models with known errors to `seeded/` |
| `python scripts/run_checks.py --overlay seeded/E-MM-001 --reports reports/E-MM-001` | Tests if a seeded error is found |
| `python -m unittest discover tests` | Tests all scripts on the synthetic models |

## Editing the tables

- The rows are **examples**. Cells with `TO CONFIRM` or `EXAMPLE` need your source text.
- Separate several stages with `|`: `permit|asbuilt`.
- Leave `pset` empty to require an IFC attribute (for example `Name`) instead of a property.
- `required = yes`: at least one such object must exist and each one must carry the value.
  `required = no`: the value may be absent, but its data type must be right.
- Discipline `ALL` applies to every model.
- Excel with Turkish settings saves `;` instead of `,`. The scripts read both.
- Run `validate_matrix.py` and `generate_ids.py` after each change, then commit the CSV and IDS files.

## Versions

Pinned in `requirements.txt`: IfcOpenShell 0.9.0.post1 reads and writes IFC4X3_ADD2, ifctester 0.9.0
writes and validates IDS 1.0 for that schema.
