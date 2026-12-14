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
REPORT = ROOT / "docs/reports/h04-original-samples.json"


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


def synthetic_w2(role):
    """Explicit original frame fixtures, NOT a recorder, ERB interpreter or VM run.

    Reuse the existing producer's watch dictionary and documented checkpoints.
    Include the current producer's second SHOW_SHOP confirmation and complete
    input envelopes. These remain synthetic, never repairs to a real capture.
    """
    from tools.ci import w2_day as w2
    from tools.compat.w1_compare import W2_STAGES, W2_UNITS, w2_fixture_sources
    initial = dict(w2.INITIAL)
    chosen = {**initial, "target": 1}
    returned = {**chosen, "time": 430, "spirit": 79, "pendingSpirit": 2, "affection1": 14}
    talked = {**returned, "spirit": 77, "pendingSpirit": 0}
    bought = {**talked, "balance": 3, "inventory": 1, "stock": 2, "time": 435}
    settled = {**bought, "trust1": 8, "scheduleDay": 1}
    gift_a = {**settled, "inventory": 0, "time": 440, "giftRecipient": 1, "trust1": 11}
    day_a = {**gift_a, "day": 2, "time": 420, "energy": 100, "spirit": 80}
    other = {**settled, "target": 2}
    gift_b = {**other, "inventory": 0, "time": 440, "giftRecipient": 2, "trust2": 8}
    day_b = {**gift_b, "day": 2, "time": 420, "energy": 100, "spirit": 80}
    # Literal expected samples only; no calculated game transition is executed.
    states = [initial, initial, initial, chosen, returned, talked, talked, bought,
              settled, settled, settled, settled, settled, settled, gift_a, gift_a,
              gift_a, day_a, day_a, initial, settled, settled, settled, other,
              gift_b, gift_b, gift_b, day_b, day_b]
    pairs = {
        "talk": ("COM300", "choose-first", chosen, returned),
        "purchase": ("COM610", "talk-settled", talked, bought),
        "refusal": ("COM610", "purchase-settled", settled, settled),
        "branch-a-gift": ("COM611", "saved-yesterday", settled, gift_a),
        "branch-a-morning": ("COM402", "branch-a-gift-settled", gift_a, day_a),
        "branch-b-gift": ("COM611", "choose-second", other, gift_b),
        "branch-b-morning": ("COM402", "branch-b-gift-settled", gift_b, day_b),
    }
    def position(state):
        return {"Area": state["area"], "Room": state["room"], "Day": state["day"],
                "Time": state["time"], "Name": "Original room"}
    def sample(state):
        return {"Position": position(state), "Energy": state["energy"], "Spirit": state["spirit"]}
    offset = 0 if role == "reference" else 7000
    request = lambda i: offset + i * 7 + 10
    frames = []
    for i, (stage, state) in enumerate(zip(W2_STAGES, states)):
        session = f"original-{role}-process-{1 if i < 19 else 2}"
        function, input_type = "SHOW_USERCOM", "IntValue"
        values = ("500", "300", "402", "600", "610", "611")
        if stage.endswith("-before-settlement"):
            function, input_type, values = "EVENTCOMEND", "EnterKey", ()
        elif stage.endswith("title"):
            function, values = "SYSTEM_TITLE", ("710", "711")
        elif stage in ("purchase-confirm", "refusal-confirm"):
            function, values = "SHOW_SHOP", ("1", "0")
        elif stage.endswith("-sleep-confirm"):
            function, values = "COM402", ("1", "0")
        elif stage.endswith("-menu"):
            function, values = "TARGET_CHANGE", ("1", "2")
        elif stage == "insufficient-funds-refusal":
            function, input_type, values = "COM610", "EnterKey", ()
        elif stage in ("native-save-slots", "native-load-slots"):
            function, values = "", ("0", "1", "19", "100")
        action = None
        for prefix, (command, entry, before, after) in pairs.items():
            if stage in (prefix + "-before-settlement", prefix + "-settled", prefix + "-returned"):
                final = not stage.endswith("-before-settlement")
                root = frames[W2_STAGES.index(entry)]["frame"]
                action = {"Function": command, "RequestId": root["RequestId"], "Before": sample(before),
                    "After": sample(after), "Progress": "function-returned", "ReturnValue": 0 if prefix == "refusal" else 1,
                    "FollowingTrainWait": sample(state) if final else None,
                    "FollowingRequestId": request(i) if final else None}
        frames.append({"stage": stage, "frame": {
            "SessionId": session, "RequestId": request(i), "Revision": request(i) + 1,
            "DecisionId": role + "-decision-" + str(i), "EngineState": "WaitInput", "FunctionName": function,
            "InputType": input_type, "Choices": [{"Value": value, "Source": {
                "File": "MAIN.ERB", "Line": 12, "Function": function}} for value in values],
            "World": {"CharacterCount": 3, "Values": [
                {**watch, "Available": True, "Value": state[watch["Key"]], "Error": None} for watch in w2.WATCHES]},
            "Region": {"Status": "observed", "ProfileId": w2.PROFILE, "Current": position(state),
                       "Action": action, "Movement": None}}})
    # Exact original route. Current producer includes all four identity fields
    # on both admitted inputs and rejected old attempts; negatives are not replayed.
    route = [(0,"710"),(1,"500"),(2,"1"),(3,"300"),(4,""),(5,"610"),(6,"1"),(7,""),
             (None,"1"),(8,"610"),(9,"1"),(10,""),(11,"600"),(12,"1"),(13,"611"),(14,""),
             (15,"402"),(16,"1"),(17,""),(19,"711"),(20,"1"),(None,"402"),(21,"500"),
             (22,"2"),(23,"611"),(24,""),(25,"402"),(26,"1"),(27,"")]
    inputs = []
    for i, value in route:
        # The two rejected attempts refer to the first shop and the pre-exit
        # morning, not the second shop or the restored session respectively.
        bound = (6 if value == "1" else 18) if i is None else i
        item = {k: frames[bound]["frame"][k] for k in ("SessionId", "RequestId", "Revision", "DecisionId")}
        item.update(value=value, queued=i is not None)
        if i is None:
            item["negative"] = "old-native-identity"
        inputs.append(item)
    report = {"sourceBaseline": w2.BASE, "sourceHashes": w2_fixture_sources(), "actualVm": False,
              "status": "passed", "observations": frames, "inputs": inputs,
              "processes": [{"number": i, "pid": offset + i, "exitCode": 0, "forced": False,
                  "verifiedClosed": True, "errorLines": 0, "shutdown": [{"nativeStopped": True,
                    "processingStopped": True, "readerReleased": True}]} for i in (1,2)],
              "comparison": {"kind": "original-synthetic", "role": role,
                  "producer": {"name": "original-" + role, "version": ("1" if role == "reference" else "2") * 40,
                               "fingerprint": ("3" if role == "reference" else "4") * 64},
                  "recording": "", "family": "original-w2", "configuration": "5" * 64,
                  "random": "no-game-rng", "units": dict(W2_UNITS)}}
    reseal_w2(report)
    return report


def reseal_w2(report):
    # Only for synthetic test mutations; never a trust-signing or native helper.
    from tools.compat.w1_compare import w2_capture_digest
    report["comparison"]["recording"] = w2_capture_digest(report)


def double_charge(report):
    # One erroneous extra debit at refusal, persisting through the saved fork.
    for row in report["observations"][10:]:
        for field in row["frame"]["World"]["Values"]:
            if field["Key"] == "balance": field["Value"] = -4
    reseal_w2(report)


class W2CompareTests(unittest.TestCase):
    def setUp(self):
        self.reference, self.candidate = synthetic_w2("reference"), synthetic_w2("candidate")

    def test_original_frames_zero_and_first_double_charge_one(self):
        before = deepcopy(self.candidate)
        self.assertEqual(compare_documents(self.reference, self.candidate)["exit_code"], 0)
        self.assertEqual(self.candidate, before)
        # Absolute gaps/revisions are irrelevant; all action/input links remain.
        shifted = deepcopy(self.candidate)
        for row in shifted["observations"]:
            frame = row["frame"]
            frame["RequestId"] = frame["RequestId"] ** 2
            action = frame["Region"]["Action"]
            if action is not None:
                action["RequestId"] = action["RequestId"] ** 2
                if action["FollowingRequestId"] is not None:
                    action["FollowingRequestId"] = action["FollowingRequestId"] ** 2
        for item in shifted["inputs"]:
            if "RequestId" in item: item["RequestId"] = item["RequestId"] ** 2
        reseal_w2(shifted)
        self.assertEqual(compare_documents(self.reference, shifted)["exit_code"], 0)
        # A second debit after refusal is an observed difference, not a guessed
        # success from queued. The original waited state has sufficient evidence.
        double_charge(self.candidate)
        result = compare_documents(self.reference, self.candidate)
        self.assertEqual(result["exit_code"], 1, result)
        self.assertEqual(result["context"]["stage"], "insufficient-funds-refusal")
        self.assertEqual(result["first_difference"], {"path": "$.observations[10].frame.World.balance", "expected": 3, "actual": -4})
        for index, key, value in ((18,"day",3),(21,"giftRecipient",1),(28,"trust1",11)):
            candidate = synthetic_w2("candidate")
            frame = candidate["observations"][index]["frame"]
            for field in frame["World"]["Values"]:
                if field["Key"] == key: field["Value"] = value
            if key == "day":
                frame["Region"]["Current"]["Day"] = value
                frame["Region"]["Action"]["FollowingTrainWait"]["Position"]["Day"] = value
            reseal_w2(candidate)
            with self.subTest(index=index, key=key):
                self.assertEqual(compare_documents(self.reference, candidate)["exit_code"], 1)

    def test_provenance_wait_units_order_and_both_missing_fail_closed(self):
        mutations = [
            lambda d: d.pop("comparison"),
            lambda d: d["comparison"].update(producer="a nonempty string is not provenance"),
            lambda d: d["comparison"]["producer"].update(version="unknown"),
            lambda d: d["comparison"]["producer"].update(fingerprint="3" * 64),
            lambda d: d["comparison"].update(family="B"),
            lambda d: d["comparison"].update(random="unknown"),
            lambda d: d["comparison"]["units"].update(balance="unknown"),
            lambda d: d["sourceHashes"].clear(),
            lambda d: d["observations"].pop(9),  # Current producer's unobserved refusal confirmation.
            lambda d: d["observations"][5]["frame"]["Region"]["Action"].update(FollowingTrainWait=None, FollowingRequestId=None),
            lambda d: d["observations"][5]["frame"].pop("InputType"),
            lambda d: d["observations"][5]["frame"]["Region"]["Action"].update(FollowingTrainWait=deepcopy(d["observations"][5]["frame"]["Region"]["Action"]["After"])),
            lambda d: d["observations"][5]["frame"]["Choices"].clear(),
            lambda d: d["observations"][10]["frame"]["World"]["Values"].pop(),
            lambda d: d["observations"][10]["frame"]["World"]["Values"][0].update(Value=None),
            lambda d: d["observations"][20]["frame"].update(SessionId="original-candidate-process-1"),
            lambda d: d["inputs"].pop(),
            lambda d: d["inputs"][6].update(value="0"),
            lambda d: d["inputs"][6].update(RequestId=1),
            lambda d: d["processes"][0].update(forced=True),
            lambda d: d["processes"][0]["shutdown"][0].update(readerReleased=False),
        ]
        for i, mutation in enumerate(mutations):
            with self.subTest(case=i):
                candidate = deepcopy(self.candidate)
                mutation(candidate)
                if "comparison" in candidate: reseal_w2(candidate)
                self.assertEqual(compare_documents(self.reference, candidate)["exit_code"], 2)
                # Symmetric lack of evidence is still missing, not agreement.
                reference = deepcopy(candidate)
                if "comparison" in reference: reference["comparison"]["role"] = "reference"
                self.assertEqual(compare_documents(reference, candidate)["exit_code"], 2)
        copied = deepcopy(self.reference)
        copied["comparison"]["role"] = "candidate"
        copied["comparison"]["producer"] = deepcopy(self.candidate["comparison"]["producer"])
        self.assertEqual(compare_documents(self.reference, copied)["exit_code"], 2)
        for path in ("comparison.configuration", "sourceBaseline"):
            candidate = deepcopy(self.candidate)
            edit(candidate, path, "6" * (40 if path == "sourceBaseline" else 64))
            self.assertEqual(compare_documents(self.reference, candidate)["exit_code"], 2)

    def test_each_record_semantics_precede_pairwise_comparison(self):
        # Independent identities on both sides: do not let self-copy rejection
        # mask a common-invalid-evidence defect. Select by stage/identity, not
        # the historical ninth/twenty-second input positions.
        def frame(doc, stage):
            return next(row["frame"] for row in doc["observations"] if row["stage"] == stage)

        def submission(doc, stage):
            f = frame(doc, stage)
            return next(item for item in doc["inputs"]
                        if (item.get("SessionId"), item.get("RequestId")) == (f["SessionId"], f["RequestId"]))

        def queued_old(doc, value):
            next(item for item in doc["inputs"]
                 if item.get("negative") == "old-native-identity" and item["value"] == value)["queued"] = True

        def wrong_shop(doc):
            f = frame(doc, "refusal-confirm")
            f["FunctionName"] = "SHOW_USERCOM"
            for c in f["Choices"]:
                c["Source"]["Function"] = "SHOW_USERCOM"

        def rebind(doc, stage, other):
            item, f = submission(doc, stage), frame(doc, other)
            item.update(SessionId=f["SessionId"], RequestId=f["RequestId"])

        def wrong_root(doc, stage, other):
            frame(doc, stage)["Region"]["Action"]["RequestId"] = frame(doc, other)["RequestId"]

        cases = (
            ("title-as-root", lambda d: wrong_root(d, "refusal-returned", "new-title"),
             "action-command-root-mismatch", "refusal-returned"),
            ("first-610-as-root", lambda d: wrong_root(d, "refusal-returned", "talk-settled"),
             "action-command-root-mismatch", "refusal-returned"),
            ("wrong-command", lambda d: frame(d, "refusal-returned")["Region"]["Action"].update(Function="COM300"),
             "action-command-function-mismatch", "refusal-returned"),
            ("shop-child", lambda d: wrong_root(d, "purchase-before-settlement", "purchase-confirm"),
             "action-command-root-mismatch", "purchase-before-settlement"),
            ("sleep-child", lambda d: wrong_root(d, "branch-b-morning-settled", "branch-b-sleep-confirm"),
             "action-command-root-mismatch", "branch-b-morning-settled"),
            ("old-purchase-accepted", lambda d: queued_old(d, "1"), "stale-input-was-accepted", "purchase-settled"),
            ("old-process-accepted", lambda d: queued_old(d, "402"), "stale-input-was-accepted", "restored-yesterday"),
            ("wrong-menu", wrong_shop, "shop-confirmation-unverified", "refusal-confirm"),
            ("missing-source", lambda d: frame(d, "refusal-confirm")["Choices"][0].update(Source=None),
             "shop-confirmation-unverified", "refusal-confirm"),
            ("wrong-source", lambda d: frame(d, "refusal-confirm")["Choices"][0]["Source"].update(Function="SHOW_USERCOM"),
             "shop-confirmation-unverified", "refusal-confirm"),
            ("first-wait-submitted", lambda d: rebind(d, "refusal-confirm", "purchase-confirm"),
             "submission-not-bound-to-semantic-wait", "refusal-confirm"),
            ("first-decision-reused", lambda d: frame(d, "refusal-confirm").update(DecisionId=frame(d, "purchase-confirm")["DecisionId"]),
             "purchase-decision-reused", "refusal-confirm"),
            ("cross-process-submitted", lambda d: rebind(d, "restored-yesterday", "new-day"),
             "submission-not-bound-to-semantic-wait", "restored-yesterday"),
            ("submission-not-queued", lambda d: submission(d, "refusal-confirm").update(queued=False),
             "submission-not-accepted", "refusal-confirm"),
            ("submission-missing", lambda d: d["inputs"].remove(submission(d, "refusal-confirm")),
             "required-input-coverage-missing", None),
            ("old-28-frame-report", lambda d: d["observations"].remove(next(r for r in d["observations"] if r["stage"] == "refusal-confirm")),
             "required-stage-coverage-missing", None),
        )
        with tempfile.TemporaryDirectory(prefix="h06 semantic 中文 ") as tmp:
            ref, cand = Path(tmp) / "reference.json", Path(tmp) / "candidate.json"
            for name, mutate, reason, stage in cases:
                a, b = synthetic_w2("reference"), synthetic_w2("candidate")
                for doc in (a, b):
                    mutate(doc)
                    reseal_w2(doc)  # Synthetic record binding only, NOT trusted native evidence.
                with self.subTest(case=name):
                    outcome = compare_documents(a, b)
                    self.assertEqual(outcome["exit_code"], 2, outcome)
                    self.assertEqual(outcome["reason"], reason)
                    self.assertIsNone(outcome["first_difference"])
                    self.assertFalse(outcome["context"]["comparison_performed"])
                    self.assertEqual([(e["input"], e["reason"], e["stage"]) for e in outcome["evidence_errors"]],
                                     [("reference", reason, stage), ("candidate", reason, stage)])
                    for left, right, side in ((a, self.candidate, "reference"), (self.reference, b, "candidate")):
                        single = compare_documents(left, right)
                        self.assertEqual(single["exit_code"], 2)
                        self.assertEqual([e["input"] for e in single["evidence_errors"]], [side])
                    ref.write_text(json.dumps(a), encoding="utf-8")
                    cand.write_text("ERATW_W2:PASS " + json.dumps(b), encoding="utf-8")
                    before = ref.read_bytes(), cand.read_bytes()
                    run = subprocess.run([sys.executable, str(SCRIPT), str(ref), str(cand)], capture_output=True, text=True)
                    self.assertEqual(run.returncode, 2, run.stdout + run.stderr)
                    self.assertEqual(json.loads(run.stdout), outcome)
                    self.assertEqual(run.stderr, "")
                    self.assertEqual(before, (ref.read_bytes(), cand.read_bytes()))
            # Report both sides even if they violate different invariants.
            a, b = synthetic_w2("reference"), synthetic_w2("candidate")
            queued_old(a, "402"); wrong_shop(b)
            reseal_w2(a); reseal_w2(b)
            outcome = compare_documents(a, b)
            self.assertEqual([e["reason"] for e in outcome["evidence_errors"]],
                             ["stale-input-was-accepted", "shop-confirmation-unverified"])

    def test_full_input_identity_is_required_and_bound_within_each_record(self):
        from tools.compat.w1_compare import W2Projection, W2_REJECTIONS

        def attempt(doc, stage, negative):
            frames = {row["stage"]: row["frame"] for row in doc["observations"]}
            bound = frames[W2_REJECTIONS[stage][0] if negative else stage]
            return next(item for item in doc["inputs"]
                        if bool(item.get("negative")) == negative and
                        (item["SessionId"], item["RequestId"]) ==
                        (bound["SessionId"], bound["RequestId"]))

        # Both existing original-synthetic audit contexts reach projection. The
        # candidate has different local revisions/decisions, not shared tokens.
        for side, doc in (("reference", self.reference), ("candidate", self.candidate)):
            self.assertEqual(len(W2Projection(doc, side).inputs), len(doc["inputs"]))
        self.assertEqual(compare_documents(self.reference, self.candidate)["exit_code"], 0)
        cases = []
        for stage, negative in (("refusal-confirm", False), ("restored-yesterday", False),
                                ("purchase-settled", True), ("restored-yesterday", True)):
            for key in ("Revision", "DecisionId"):
                for mode in ("wrong", "missing"):
                    cases.append((stage, negative, key, mode))
        cases.extend((stage, True, "identity", "missing")
                     for stage in ("purchase-settled", "restored-yesterday"))
        cases += [("refusal-confirm", False, "Revision", "float"),
                  ("restored-yesterday", True, "Revision", "bool")]

        with tempfile.TemporaryDirectory(prefix="h06 envelope 中文 ") as tmp:
            ref, cand = Path(tmp) / "reference.json", Path(tmp) / "candidate.json"
            for stage, negative, key, mode in cases:
                a, b = deepcopy(self.reference), deepcopy(self.candidate)
                expected_reason = ("stale-trial-identity-mismatch" if negative else
                                   "submission-not-bound-to-semantic-wait")
                for doc in (a, b):
                    item = attempt(doc, stage, negative)
                    if mode == "missing":
                        for field in (("SessionId", "RequestId", "Revision", "DecisionId")
                                      if key == "identity" else (key,)):
                            item.pop(field)
                        expected_reason = "required-field-missing"
                    elif mode == "float":
                        item[key] = float(item[key])  # Equal numerically, wrong JSON type.
                        expected_reason = "value-type-or-evidence-missing"
                    elif mode == "bool":
                        item[key] = True
                        expected_reason = "value-type-or-evidence-missing"
                    else:
                        item[key] = item[key] + 100 if key == "Revision" else "wrong PRIVATE decision"
                with self.subTest(stage=stage, negative=negative, key=key, mode=mode):
                    # A stale digest is a different boundary. Rebind only the
                    # explicit SYNTHETIC mutations to reach semantic validation;
                    # this is not a native trust-signing or audit helper.
                    digest_error = compare_documents(a, b)
                    self.assertEqual(digest_error["exit_code"], 2)
                    self.assertEqual(digest_error["reason"], "recording-binding-mismatch")
                    reseal_w2(a); reseal_w2(b)
                    for left, right, sides in ((a, b, ["reference", "candidate"]),
                            (a, self.candidate, ["reference"]), (self.reference, b, ["candidate"])):
                        outcome = compare_documents(left, right)
                        self.assertEqual(outcome["exit_code"], 2, outcome)
                        self.assertIsNone(outcome["first_difference"])
                        self.assertFalse(outcome["context"]["comparison_performed"])
                        self.assertEqual([(e["input"], e["stage"], e["reason"])
                                          for e in outcome["evidence_errors"]],
                                         [(side, stage, expected_reason) for side in sides])
                        suffix = "SessionId" if key == "identity" else key
                        self.assertTrue(all(e["path"].endswith("." + suffix)
                                            for e in outcome["evidence_errors"]))
                    # Four representative actual two-file invocations; the rest
                    # share the parameterized API path, not a new test framework.
                    if key == "Revision" and mode in ("wrong", "missing") and (
                            (stage == "refusal-confirm" and not negative) or
                            (stage == "restored-yesterday" and negative)):
                        ref.write_text(json.dumps(a), encoding="utf-8")
                        cand.write_text("ERATW_W2:PASS " + json.dumps(b), encoding="utf-8")
                        before = ref.read_bytes(), cand.read_bytes()
                        run = subprocess.run([sys.executable, str(SCRIPT), str(ref), str(cand)],
                                             capture_output=True, text=True)
                        self.assertEqual(run.returncode, 2, run.stdout + run.stderr)
                        self.assertEqual(json.loads(run.stdout), compare_documents(a, b))
                        self.assertEqual(run.stderr, "")
                        self.assertNotIn("PRIVATE", run.stdout)
                        self.assertEqual(before, (ref.read_bytes(), cand.read_bytes()))

    def test_runtime_requires_external_pin_and_valid_capture_binding(self):
        from tools.compat.w1_compare import document_digest
        for doc in (self.reference, self.candidate):
            doc["actualVm"] = True  # NEGATIVE/control inputs, not actual runtime evidence.
            doc["comparison"]["kind"] = "runtime"
        self.assertEqual(compare_documents(self.reference, self.candidate)["exit_code"], 2)
        pin, candidate_pin = document_digest(self.reference), document_digest(self.candidate)
        self.assertEqual(compare_documents(self.reference, self.candidate, trusted_reference_sha256=pin)["exit_code"], 2)
        # This only checks the explicit trust-input boundary. It does not make
        # these synthetic documents into a trusted real old-engine recording.
        self.assertEqual(compare_documents(self.reference, self.candidate, trusted_reference_sha256=pin,
                                           trusted_candidate_sha256=candidate_pin)["exit_code"], 0)
        self.reference["comparison"]["producer"]["name"] = "changed-after-review"
        self.assertEqual(compare_documents(self.reference, self.candidate, trusted_reference_sha256=pin)["exit_code"], 2)
        self.candidate["observations"][10]["frame"]["World"]["Values"][0]["Value"] = 9
        self.assertEqual(compare_documents(self.reference, self.candidate)["exit_code"], 2)

    def test_w2_cli_two_inputs_markers_privacy_and_read_only(self):
        with tempfile.TemporaryDirectory(prefix="h06 中文 ") as tmp:
            folder = Path(tmp)
            ref, cand = folder / "reference.json", folder / "candidate.json"
            ref.write_text(json.dumps(self.reference), encoding="utf-8")
            original = ref.read_bytes()
            for case in ("same", "different", "missing", "marker", "private"):
                candidate = deepcopy(self.candidate)
                code, prefix = 0, ""
                if case == "different":
                    double_charge(candidate); code = 1
                elif case == "missing":
                    del candidate["comparison"]; code = 2
                elif case == "marker":
                    prefix = "ERATW_W2:PASS "
                elif case == "private":
                    candidate["observations"][0]["stage"] = "PRIVATE /home/user/key https://secret.invalid"
                    reseal_w2(candidate); code = 2
                cand.write_text(prefix + json.dumps(candidate), encoding="utf-8")
                before = cand.read_bytes()
                run = subprocess.run([sys.executable, str(SCRIPT), str(ref), str(cand)], capture_output=True, text=True)
                with self.subTest(case=case):
                    self.assertEqual(run.returncode, code, run.stdout + run.stderr)
                    self.assertEqual(json.loads(run.stdout)["exit_code"], code)
                    self.assertNotIn("PRIVATE", run.stdout)
                    self.assertNotIn("secret.invalid", run.stdout)
                    self.assertNotIn(str(folder), run.stdout)
                    self.assertEqual(run.stderr, "")
                    self.assertEqual(ref.read_bytes(), original)
                    self.assertEqual(cand.read_bytes(), before)



if __name__ == "__main__":
    unittest.main()
