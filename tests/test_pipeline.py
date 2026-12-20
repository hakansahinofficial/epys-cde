"""End-to-end test of all scripts on the synthetic models.

Example: python -m unittest discover tests -v
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run(script, *args):
    return subprocess.run([sys.executable, str(ROOT / script), *map(str, args)], capture_output=True, text=True, encoding="utf-8")


class Pipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.temp.name)
        cls.models, cls.ids, cls.seeded = cls.dir / "models", cls.dir / "ids", cls.dir / "seeded"
        for step in (run("tests/make_test_models.py", "--out", cls.models),
                     run("scripts/generate_ids.py", "--out", cls.ids)):
            assert step.returncode == 0, step.stderr
        cls.before = {p: p.read_bytes() for p in cls.models.rglob("*.ifc")}
        cls.seed_run = run("scripts/seed_errors.py", "--models", cls.models, "--out", cls.seeded)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def check(self, name, *extra):
        result = run("scripts/run_checks.py", "--models", self.models, "--ids", self.ids, "--reports", self.dir / name, "--jobs", 1, *extra)
        folder = next((self.dir / name).iterdir())
        return result, json.loads((folder / "summary.json").read_text(encoding="utf-8")), folder

    def test_matrix_templates_are_valid(self):
        result = run("scripts/validate_matrix.py")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_matrix_mistakes_are_found(self):
        folder = self.dir / "bad"
        shutil.copytree(ROOT / "requirements", folder)
        path = folder / "requirements_matrix.csv"
        good = path.read_text(encoding="utf-8")
        mistakes = {"unknown discipline": (",MM,permit", ",XX,permit"), "unknown stage": ("permit|asbuilt,yes", "permit|demolition,yes"),
                    "duplicate id": ("MM-002", "MM-001"), "unknown entity": ("IfcDoor", "IfcDor"),
                    "unknown predefined type": ("PARTITIONING", "PARTITION"), "unknown data type": ("IFCAREAMEASURE", "IFCAREA")}
        for name, (old, new) in mistakes.items():
            with self.subTest(name):
                self.assertIn(old, good)
                path.write_text(good.replace(old, new), encoding="utf-8")
                self.assertEqual(run("scripts/validate_matrix.py", "--requirements", folder).returncode, 1)

    def test_every_milestone_has_all_folders(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        from common import DISCIPLINES, FOLDERS, MILESTONES, SUBFOLDERS
        self.assertEqual(FOLDERS.keys(), MILESTONES.keys())
        for folder in FOLDERS.values():
            for code in DISCIPLINES:
                for sub in SUBFOLDERS:
                    self.assertTrue((ROOT / folder / code / sub).is_dir(), f"{folder}/{code}/{sub}")

    def test_only_the_model_folder_is_checked(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        from common import MODEL_FOLDER, find_models
        with tempfile.TemporaryDirectory() as tmp:
            for sub in (MODEL_FOLDER, "06_Draft_Package"):
                (Path(tmp) / "MM" / sub).mkdir(parents=True)
                (Path(tmp) / "MM" / sub / "x.ifc").touch()
            self.assertEqual(find_models(tmp), [("MM", "MM", Path(tmp) / "MM" / MODEL_FOLDER / "x.ifc")])

    def test_semicolon_csv_from_turkish_excel(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        from common import read_csv
        path = self.dir / "semicolon.csv"
        path.write_text("item_id;table\nA9.1-01;9.1\n", encoding="utf-8-sig")
        self.assertEqual(read_csv(path), [{"item_id": "A9.1-01", "table": "9.1"}])

    def test_ids_files(self):
        self.assertEqual(len(list(self.ids.glob("*.ids"))), 12 * 4)
        permit = (self.ids / "MM_M1-permit.ids").read_text(encoding="utf-8")
        handover = (self.ids / "MM_M4-handover.ids").read_text(encoding="utf-8")
        structure = (self.ids / "ST_M1-permit.ids").read_text(encoding="utf-8")
        self.assertIn("MM-002", permit)
        self.assertNotIn("MM-002", handover)
        self.assertIn("MM-003", handover)
        self.assertIn("ALL-001", structure)
        self.assertNotIn("MM-001", structure)

    def test_clean_models_pass(self):
        result, summary, folder = self.check("clean")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(summary["issue_count"], 0)
        for name in ("MM.json", "MM.html", "ST.json", "cross_model.json", "index.html", "summary.md"):
            self.assertTrue((folder / name).exists(), name)

    def test_every_seeded_error_is_found_by_its_detector(self):
        self.assertEqual(self.seed_run.returncode, 0, self.seed_run.stdout + self.seed_run.stderr)
        manifest = json.loads((self.seeded / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(len(manifest), 5)
        self.assertEqual(len(manifest[0]["affected"]), 2)  # 20% of 9 doors, although 6 inherit the value from their type
        names = [error["error_id"] for error in manifest]
        with ThreadPoolExecutor(3) as pool:  # independent checks, each writes to its own folder
            checked = dict(zip(names, pool.map(lambda n: self.check(n, "--overlay", self.seeded / n), names)))
        for error in manifest:
            with self.subTest(error["error_id"]):
                result, summary, folder = checked[error["error_id"]]
                self.assertEqual(result.returncode, 1, result.stderr)
                mm = next(m for m in summary["models"] if m["model"] == "MM")
                self.assertEqual(mm["failed_requirements"] + mm["failed_checks"], [error["expected_detector"].split(":")[1]])
                if error["expected_detector"].startswith("IDS:"):  # exactly the seeded objects, no others
                    report = json.loads((folder / "MM.json").read_text(encoding="utf-8"))
                    found = {f["GlobalId"] for s in report["specifications"] for f in s["failures"]}
                    self.assertEqual(found, {a["GlobalId"] for a in error["affected"]})
                    self.assertTrue((folder / "MM.bcf").exists())

    def test_missing_globalid_is_not_reported_as_duplicate(self):
        import ifcopenshell
        path = self.dir / "no_guid" / "MM" / "MM_test.ifc"
        path.parent.mkdir(parents=True)
        guid = ifcopenshell.open(str(self.models / "MM/MM_test.ifc")).by_type("IfcDoorType")[0].GlobalId
        path.write_text((self.models / "MM/MM_test.ifc").read_text(encoding="utf-8").replace(f"'{guid}'", "$"), encoding="utf-8")
        _, summary, _ = self.check("no_guid_report", "--overlay", self.dir / "no_guid")
        self.assertEqual([e["check"] for e in summary["errors"]], ["missing_guid"])

    def test_seeding_is_reproducible_and_keeps_originals(self):
        again = self.dir / "seeded2"
        run("scripts/seed_errors.py", "--models", self.models, "--out", again)
        files = sorted(p.relative_to(self.seeded) for p in self.seeded.rglob("*.*") if p.is_file())
        self.assertEqual(len(files), 6)
        for f in files:
            self.assertEqual((self.seeded / f).read_bytes(), (again / f).read_bytes(), f)
        self.assertEqual(self.before, {p: p.read_bytes() for p in self.models.rglob("*.ifc")})

    def test_compare_summaries(self):
        a, b = self.dir / "a", self.dir / "b"
        run("scripts/summarize_ifc.py", self.models / "MM/MM_test.ifc", "--out", a)
        run("scripts/summarize_ifc.py", self.seeded / "E-MM-001/MM/MM_test.ifc", "--out", b)
        out = self.dir / "diff.json"
        result = run("scripts/compare_summaries.py", a / "MM_test.summary.json", b / "MM_test.summary.json", "--out", out)
        self.assertEqual(result.returncode, 0, result.stderr)
        diff = json.loads(out.read_text(encoding="utf-8"))
        affected = json.loads((self.seeded / "manifest.json").read_text(encoding="utf-8"))[0]["affected"]
        self.assertEqual((diff["added"], diff["removed"]), ([], []))
        self.assertEqual({c["GlobalId"] for c in diff["changed"]}, {x["GlobalId"] for x in affected})
        self.assertEqual(set(diff["changed"][0]["changes"]), {"Pset_DoorCommon.FireRating"})
        ids = [o["GlobalId"] for o in json.loads((a / "MM_test.summary.json").read_text(encoding="utf-8"))["objects"]]
        self.assertEqual(ids, sorted(ids))


if __name__ == "__main__":
    unittest.main()
