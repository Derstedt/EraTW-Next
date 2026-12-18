"""Offline tests over the existing original H04 snapshots, not live VM runs."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tools.compat.w1_compare import MAX_BYTES, compare_documents

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools/compat/w1_compare.py"
REPORT = ROOT / "tests/fixtures/h04-original-samples.json"


def edit(document, path, value):
    parts = path.split(".")
    obj = document
    for key in parts[:-1]:
        obj = obj[int(key)] if isinstance(obj, list) else obj[key]
    key = int(parts[-1]) if isinstance(obj, list) else parts[-1]
    obj[key] = value


def walk(value):
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from walk(item)


class W1CompareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = json.loads(REPORT.read_text(encoding="utf-8"))

    def test_existing_self_and_minimal_observe_adapter(self):
        before = deepcopy(self.original)
        variants = [deepcopy(before), json.loads(json.dumps(before, sort_keys=True))]
        wrapped = deepcopy(before)
        for stage, frame in wrapped["examples"].items():
            for person in frame["Region"]["People"]:
                person["Fields"].reverse()  # Attributes, not narrative order.
            wrapped["examples"][stage] = {"ok": True, "frame": frame}
        variants.append(wrapped)
        portable = deepcopy(before)
        portable["base_commit"] = portable["base_commit"].upper()
        for obj in walk(portable):
            if set(obj) == {"File", "Line", "Function", "Revision"}:
                obj["File"] = obj["File"].replace("/", "\\")
                obj["Revision"] = obj["Revision"].lower()
        variants.append(portable)
        for candidate in variants:
            with self.subTest(adapter="frame" in candidate["examples"]["map"]):
                self.assertEqual(compare_documents(before, candidate)["exit_code"], 0)
        self.assertEqual(before, self.original)  # Neither input is modified.
        # Original sample omits these fields. This explicit synthetic addition
        # tests a full-frame adapter, NOT an alleged old-engine observation.
        rich = deepcopy(before)
        rich["examples"]["journey"].update(InputType="EnterKey", EngineState="WaitInput",
            FunctionName="SKIP_MOVE", TimeoutMs=-1, Ended=False, Error=None)
        self.assertEqual(compare_documents(before, rich)["exit_code"], 2)
        self.assertEqual(compare_documents(rich, rich)["exit_code"], 0)
        changed = deepcopy(rich)
        changed["examples"]["journey"]["InputType"] = "IntValue"
        result = compare_documents(rich, changed)
        self.assertEqual(result["exit_code"], 1)
        self.assertTrue(result["first_difference"]["path"].endswith(".InputType"))
        del changed["examples"]["journey"]["EngineState"]
        self.assertEqual(compare_documents(rich, changed)["exit_code"], 2)

    def test_opaque_identity_and_request_offset_are_not_game_differences(self):
        candidate = deepcopy(self.original)
        for stage, frame in candidate["examples"].items():
            frame["SessionId"] = "independent-session"
            frame["RequestId"] += 100
            frame["Revision"] += 2000
            frame["DecisionId"] = "unrelated-decision-" + stage
            ids = {}
            for person in frame["Region"]["People"]:
                ids[person["Id"]] = "opaque-person-" + str(person["Index"])
                person["Id"] = ids[person["Id"]]
            for row in frame["Region"]["Presentation"]:
                if row["PersonId"] is not None:
                    row["PersonId"] = ids[row["PersonId"]]
            for action in (frame["Region"]["Movement"], frame["Region"]["Action"]):
                if action is not None:
                    action["RequestId"] += 100
                    if action["FollowingRequestId"] is not None:
                        action["FollowingRequestId"] += 100
            for choice in frame["Region"]["Candidates"]:
                choice["Id"] = "opaque-choice-" + str(choice["ChoiceIndex"])
        self.assertEqual(compare_documents(self.original, candidate)["exit_code"], 0)
        # Linkage is still necessary; ignoring absolute IDs is not ignoring causality.
        candidate["examples"]["settled"]["Region"]["Action"]["FollowingRequestId"] -= 1
        result = compare_documents(self.original, candidate)
        self.assertEqual(result["exit_code"], 2)
        self.assertTrue(result["first_difference"]["path"].endswith("FollowingRequestId"))

    def test_parameterized_differences_and_incomparable_inputs(self):
        # Every mutation starts with the actual historical original snapshot.
        cases = [
            ("journey.Region.Movement.Progress", "arrived", 1, ".Movement.Progress"),
            ("settled.Region.Action.FollowingTrainWait",
             self.original["examples"]["settled"]["Region"]["Action"]["After"],
             1, ".FollowingTrainWait.Spirit"),
            ("settled.Region.Current.Time", 445, 1, ".Current.Time"),
            ("settled.Region.People.1.IsTarget", False, 1, ".People[1].IsTarget"),
            ("settled.Region.People.1.Number", 0, 1, ".People[1].Number"),
            ("settled.Region.People.0.Fields.1.Value", 78, 1, ".Fields[1].Value"),
            ("map.Region.Candidates.2.Unambiguous", True, 1, ".Candidates[2].Unambiguous"),
            ("map.Region.Candidates.1.Availability", "advertised", 1, ".Candidates[1].Availability"),
            ("map.Region.Candidates.1.Source.Line", 999, 1, ".Candidates[1].Source.Line"),
            ("map.Region.Current.Room", 54, 1, ".Current.Room"),
            ("journey.Region.Movement.Destination", 99, 2, ".Movement.Destination"),
            ("settled.Region.Action.Function", "COM301", 2, ".Action.Function"),
            ("journey.Region.Movement.Before.Position.Time", 422, 2, ".Before.Position.Time"),
            ("settled.Region.Action.After", None, 2, ".Action.After"),
            ("settled.Region.Action.FollowingTrainWait.Spirit", None, 2, ".FollowingTrainWait.Spirit"),
            ("settled.Region.People.0.Fields.0.Value", None, 2, ".Fields[0].Value"),
            ("settled.Region.People.0.Fields.0.Unknown", "not observed", 2, ".Fields[0]"),
            ("settled.Region.Current.Time", True, 2, ".Current.Time"),
            ("map.Region.Status", "unavailable", 2, ".Status"),
            ("map.Region.People", [], 2, ".People"),
            ("map.Region.Candidates", [], 2, ".Region"),
            ("map.Region.Presentation.1.PersonId", "not-in-roster", 2, ".PersonId"),
            ("map.Region.Action.Source.Revision", "0" * 64, 2, ".Source.Revision"),
        ]
        for path, value, code, suffix in cases:
            with self.subTest(path=path, value=value):
                candidate = deepcopy(self.original)
                edit(candidate, "examples." + path, deepcopy(value))
                result = compare_documents(self.original, candidate)
                self.assertEqual(result["exit_code"], code, result)
                self.assertTrue(result["first_difference"]["path"].endswith(suffix), result)
        candidate = deepcopy(self.original)
        candidate["examples"]["settled"]["Region"]["Action"]["FollowingTrainWait"] = deepcopy(
            candidate["examples"]["settled"]["Region"]["Action"]["After"])
        difference = compare_documents(self.original, candidate)["first_difference"]
        self.assertEqual((difference["expected"], difference["actual"]), (76, 78))

    def test_visibility_order_and_recovery_remain_significant(self):
        for kind in ("people", "candidate", "presentation", "future"):
            with self.subTest(kind=kind):
                candidate = deepcopy(self.original)
                r = candidate["examples"]["map"]["Region"]
                if kind == "people":
                    r["People"].reverse()
                elif kind == "candidate":
                    r["Candidates"].pop()  # Duplicate value 99 is still a separate choice.
                elif kind == "presentation":
                    r["Presentation"].reverse()
                else:
                    # A settled future must not reappear in the earlier restored point.
                    a = deepcopy(candidate["examples"]["settled"]["Region"]["Action"])
                    a["RequestId"] = 20
                    a["FollowingRequestId"] = 24
                    candidate["examples"]["restored"]["Region"]["Action"] = a
                self.assertEqual(compare_documents(self.original, candidate)["exit_code"], 1)

    def test_missing_baselines_and_both_sides_missing_cannot_pass(self):
        variants = [{}, [], {"examples": {}}, deepcopy(self.original), deepcopy(self.original)]
        del variants[3]["examples"]["settled"]["Region"]["Action"]["FollowingTrainWait"]
        del variants[4]["examples"]["journey"]
        for candidate in variants:
            with self.subTest(candidate=type(candidate).__name__):
                self.assertEqual(compare_documents(candidate, candidate)["exit_code"], 2)
        for kind in ("base", "profile", "source", "extra", "unpaired", "both-incomplete"):
            with self.subTest(kind=kind):
                candidate = deepcopy(self.original)
                if kind == "base":
                    candidate["base_commit"] = "0" * 40
                elif kind == "profile":
                    for frame in candidate["examples"].values():
                        frame["Region"]["ProfileId"] = "incompatible-profile"
                elif kind == "source":
                    for obj in walk(candidate):
                        if set(obj) == {"File", "Line", "Function", "Revision"}:
                            obj["Revision"] = "0" * 64
                elif kind == "extra":
                    candidate["examples"]["map"]["Region"]["new_unreviewed_field"] = 1
                elif kind == "unpaired":
                    candidate["examples"]["settled"]["Region"]["Action"]["FollowingRequestId"] = None
                else:
                    candidate["examples"]["journey"]["Region"]["Movement"]["Progress"] = "arrived"
                reference = candidate if kind == "both-incomplete" else self.original
                result = compare_documents(reference, candidate)
                self.assertEqual(result["exit_code"], 2, result)
                if kind == "profile":
                    self.assertTrue(result["first_difference"]["path"].endswith("ProfileId"))

    def test_cli_exit_codes_read_only_and_private_diagnostics(self):
        secret = "PRIVATE_ORIGINAL_TEXT https://private.invalid/token /home/person/save C:\\private\\save"
        with tempfile.TemporaryDirectory(prefix="w1 compare 中文 ") as tmp:
            folder = Path(tmp)
            ref, cand = folder / "reference.json", folder / "candidate.json"
            ref.write_text(json.dumps(self.original), encoding="utf-8")
            ref_bytes = ref.read_bytes()
            cases = [(deepcopy(self.original), 0), (deepcopy(self.original), 1)]
            cases[1][0]["examples"]["settled"]["Region"]["Action"]["FollowingTrainWait"]["Spirit"] = 78
            private = deepcopy(self.original)
            private["examples"]["map"]["Region"]["Presentation"][0]["Lines"][0] = secret
            cases += [(private, 1), ({}, 2)]
            for doc, code in cases:
                cand.write_text(json.dumps(doc), encoding="utf-8")
                before = cand.read_bytes()
                run = subprocess.run([sys.executable, str(SCRIPT), str(ref), str(cand)],
                                     capture_output=True, text=True, check=False)
                self.assertEqual(run.returncode, code, run.stderr + run.stdout)
                output = json.loads(run.stdout)
                self.assertEqual(output["exit_code"], code)
                self.assertEqual(run.stderr, "")
                self.assertNotIn(secret, run.stdout)
                self.assertNotIn(str(folder), run.stdout)
                self.assertEqual(before, cand.read_bytes())
                self.assertEqual(ref_bytes, ref.read_bytes())
            for path in ("examples.map.Region.Action.Source.File", "examples.map.Region.Current.Name"):
                candidate = deepcopy(self.original)
                edit(candidate, path, secret)
                serialized = json.dumps(compare_documents(self.original, candidate))
                self.assertNotIn(secret, serialized)
                self.assertNotIn("private.invalid", serialized)
            for payload in (b"", b'{"secret":', b'{"x":1,"x":2}', b'{"x":NaN}',
                            b'\xff', b'[' * 1100 + b']' * 1100, b' ' * (MAX_BYTES + 1)):
                cand.write_bytes(payload)
                run = subprocess.run([sys.executable, str(SCRIPT), str(ref), str(cand)],
                                     capture_output=True, text=True, check=False)
                self.assertEqual(run.returncode, 2, run.stderr)
                self.assertEqual(json.loads(run.stdout)["exit_code"], 2)
                self.assertEqual(run.stderr, "")
            for args in ([str(ref), str(folder / "private-missing.json")], ["--private.invalid"]):
                run = subprocess.run([sys.executable, str(SCRIPT), *args],
                                     capture_output=True, text=True, check=False)
                self.assertEqual(run.returncode, 2)
                self.assertNotIn("private", run.stdout)
                self.assertEqual(run.stderr, "")


if __name__ == "__main__":
    unittest.main()
