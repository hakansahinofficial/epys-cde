# CDE workflow

```mermaid
flowchart LR
    A[Export IFC 4.3 from Revit] --> B["wip/MM, wip/ST, ...<br>Work in progress"]
    B -- "pull request + automated checks" --> C["shared<br>Shared"]
    C -- "pull request + approvals" --> D["main<br>Published"]
    D -- "tag and release" --> E["M1-permit, M2-asbuilt,<br>M3-occupancy, M4-handover<br>Archive"]
```

## 1. Work in progress

Each discipline works on its own branch, created from `shared`:

```
git switch shared
git switch -c wip/MM
```

Copy the IFC export into `permit/MM/`. Keep the same file name for every export: Git stores
the versions, so a revision number in the name would hide the history. Then:

```
python scripts/summarize_ifc.py
python scripts/run_checks.py --milestone M1-permit
git add permit/MM
git commit -m "MM: export for permit"
```

Commit the `.summary.json` file together with the IFC file. It is the readable part of the change.

## 2. Shared

Open a pull request from `wip/MM` to `shared`. GitHub validates the matrix, regenerates the
IDS, checks all models together and writes a comment with pass/fail per discipline. Full
reports (JSON, HTML, BCF) are attached to the run. The BCF files can be opened in a BCF viewer.

## 3. Published

When `shared` is ready for a milestone, open a pull request from `shared` to `main`. The roles in
`responsibility_matrix.csv` check and accept it.

## 4. Milestones

| Tag | Stage in the matrix | Folder | Meaning |
|---|---|---|---|
| `M1-permit` | permit | `permit/` | Building permit application |
| `M2-asbuilt` | asbuilt | `permit-occupancy/` | As-built information |
| `M3-occupancy` | occupancy | `permit-occupancy/` | Occupancy permit |
| `M4-handover` | handover | `operations/` | Handover to the building manager |

`run_checks.py` reads the folder that belongs to the chosen milestone.

After the merge, tag `main` and create a GitHub release. Attach the reports of that check to the
release, because workflow artifacts are deleted after a retention period. Then change
`MILESTONE` in `.github/workflows/cde-checks.yml` to the next milestone.

## What is checked

| Check | Level | Meaning |
|---|---|---|
| IDS requirements | error | Generated from `requirements_matrix.csv` |
| `schema` | error | The file is IFC4X3_ADD2 |
| `missing_guid` | error | An object has no GlobalId, which IFC requires |
| `duplicate_guid` | error | A GlobalId is used twice in a model, or by objects in two models |
| `project_attributes` | error | IfcProject attributes are the same in all models |
| `georeferencing` | error | Site latitude, longitude, elevation, origin, north and map system are the same |
| `storeys` | error | Storey names (without discipline prefix) and elevations in metres are the same |
| `georeferencing` | warning | IfcMapConversion is missing |
| `units` | warning | Models use different length units |

In cross-model checks the value used by most models is taken as correct. This is a convention,
not proof: the majority can be wrong.

IDS checks that a value exists and has the right type. A placeholder such as "TBD" passes.
