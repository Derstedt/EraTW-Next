"""A01 protocol counterexamples. Real VM/HTTP evidence lives in ai_kojo.py."""
from __future__ import annotations

import copy
from dataclasses import replace
import hashlib
from pathlib import Path
import tempfile
import unittest

from test_ai_hybrid import GeneratorStub
from tools.ai.context import Slot, canonical, Context
from tools.ai.execution import ExecutionSelection, capture_execution
from tools.ai.library import approve
from tools.ai.runtime import HybridRuntime, Policy
from tools.authoring.document import AuthoringError
from tools.content.catalog import Catalog, build

SOURCE = """@KOJO_MESSAGE_SEND(ARGS, ARG:1, ARG:2)
CALL M_KOJO_K1
CALL M_KOJO_A_MESSAGE_COM_K1_300
RETURN 1
@M_KOJO_K1
RESULTS = _A
RETURN 1
@M_KOJO_A_MESSAGE_COM_K1_300
PRINTL A quiet river.🌿
RETURN 1
"""
MAIN = "@COM300\nRETURN 1\n@MENU\nINPUT\nRETURN\n"


class Journal:
    """Authenticated native transport double, explicitly not an interpreter."""
    def __init__(self, revision):
        self.frame = {"SessionId": "s1", "DecisionId": "d1", "RequestId": 8,
            "Revision": 8, "FunctionName": "", "SourceFile": "", "SourceLine": 0,
            "InputType": "IntValue", "Lines": ["Current action menu"], "Choices": [],
            "World": {"Values": [{"Key": "private-qa-watch", "Available": True, "Value": "DO_NOT_SEND"}]},
            "Kojo": {"Status": "observed", "Epoch": 2, "LastRootId": 10},
            "Region": {"Status": "observed", "Current": {"Name": "River"},
                "Action": {"Function": "COM300", "RequestId": 7,
                    "FollowingRequestId": 8, "FollowingTrainWait": {"Spirit": 7},
                    "Source":{"File":"ERB/MAIN.ERB", "Function":"COM300","Line":1,
                              "Revision":hashlib.sha256(MAIN.encode("utf-8")).hexdigest()}}}}
        def source(function, definition, line):
            return {"File": "ERB/KOJO.ERB", "Revision": revision.upper(),
                    "Function": function, "DefinitionLine": definition, "Line": line}
        root = source("KOJO_MESSAGE_SEND", 1, 1)
        resolver = source("M_KOJO_K1", 5, 5)
        child = source("M_KOJO_A_MESSAGE_COM_K1_300", 8, 8)
        author = {"CallId": 11, "Resolver": resolver, "Result": 1, "Prefix": "_A", "DisplayName": "Alpha"}
        def trace(phase, call, src, parent=None, disposition="unknown"):
            return {"Phase": phase, "Epoch": 2, "RootId": 10, "CallId": call,
                "ParentCallId": parent, "CommandRequestId": 7, "Source": src,
                "Target": 1, "Event": "COMMAND", "EventNumber": 300,
                "Author": author if call == 12 or phase == "return" else None,
                "Route": "author-specific" if call == 12 else "unknown",
                "Disposition": disposition, "Instruction": None, "Selected": None,
                "ReturnValue": None, "Boundary": None}
        self.records = []
        def add(kind="kojo", t=None, **extra):
            self.records.append({"SessionId": "s1", "Sequence": len(self.records)+1,
                "Kind": kind, "Text": "", "Kojo": t, **extra})
        add(t=trace("enter",10,root))
        add(t=trace("enter",11,resolver,10))
        add(t=trace("return",11,{**resolver,"Line":7},10))
        add(t=trace("enter",12,child,10))
        text = "A quiet river.🌿"
        provenance = {"Epoch":2,"RootId":10,"CallId":12,"FragmentId":1,"CommandRequestId":7,
            "Source":{**child,"Line":9},"Target":1,"Author":author,"Route":"author-specific",
            "Disposition":"supplementable","Voice":{"Kind":"narrator","CharacterNumber":None,"Evidence":"reviewed"}}
        add(kind="append",t=trace("display",12,{**child,"Line":9},10,disposition="supplementable"),
            Text=text,KojoSpans=[{"Start":0,"Length":len(text.encode("utf-16-le"))//2,
                                "OriginOffset":0,"Context":provenance}])
        add(t=trace("return",12,{**child,"Line":10},10))
        add(t=trace("return",10,{**root,"Line":4}))
        add(kind="state",t=trace("settlement",10,root),State=copy.deepcopy(self.frame))
        self.commands = []

    def observe(self):
        return {"ok":True,"frame":copy.deepcopy(self.frame),"journalCount":len(self.records)}

    def request(self, operation, **params):
        self.commands.append(operation)
        if operation != "history":
            raise AssertionError("Text evidence must never submit native actions.")
        return {"ok":True,"session":self.frame["SessionId"],
                "total":len(self.records),
                "records":copy.deepcopy(self.records[params["first"]:params["first"]+params["limit"]])}


class ExecutedContextTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        (self.folder/"game/ERB").mkdir(parents=True)
        (self.folder/"game/CSV").mkdir()
        (self.folder/"game/CSV/GameBase.csv").write_bytes("コード,1\n".encode("utf-8"))
        self.source = self.folder/"game/ERB/KOJO.ERB"
        self.source.write_bytes(SOURCE.encode("utf-8"))
        (self.folder/"game/ERB/MAIN.ERB").write_bytes(MAIN.encode("utf-8"))
        revision = hashlib.sha256(self.source.read_bytes()).hexdigest()
        db = self.folder/"catalog.sqlite"
        build(self.folder/"game",db,{})
        self.catalog = Catalog(db)
        self.addCleanup(self.catalog.close)
        self.native = Journal(revision)
        self.selection = ExecutionSelection("s1",2,10,7,0)
        self.slot = Slot("ERB/KOJO.ERB","KOJO_MESSAGE_SEND",revision,coverage="empty")
        self.generator = GeneratorStub({"text":"The breeze passes over the river.","cues":[]})
        self.library = self.folder/"approved"

    def runtime(self, mode="gaps"):
        return HybridRuntime(self.native,self.catalog,Policy(mode,network=True),
                             self.generator,self.library)

    def step(self, runtime=None, **kwargs):
        return (runtime or self.runtime()).step(self.slot,namespace="save/branch-A",
                                               execution=self.selection,**kwargs)

    def test_completed_event_native_priority_and_data_minimization(self):
        # The old current-function path correctly rejects this already returned function.
        with self.assertRaises(AuthoringError):
            Context.capture(self.catalog,self.native.frame,self.slot,namespace="save/branch-A")
        result = self.step()
        self.assertEqual(result["status"],"generated")
        self.assertEqual(result["placement"],"supplement-after-native-event")
        self.assertEqual(result["effects"],"none")
        prompt = canonical(self.generator.calls[0][0])
        self.assertIn("quiet river",prompt)
        self.assertNotIn("private-qa-watch",prompt)
        self.assertNotIn("DO_NOT_SEND",prompt)
        self.assertNotIn("Current action menu",prompt)
        self.assertEqual(set(self.native.commands),{"history"})
        for disposition,status in (("original","original_preferred"),("intentional-silence","author_silence"),
                                   ("explicit-refusal","author_refusal"),("unknown","coverage_unknown")):
            with self.subTest(disposition=disposition):
                self.native.records[4]["Kojo"]["Disposition"] = disposition
                self.native.records[4]["KojoSpans"][0]["Context"]["Disposition"] = disposition
                before = len(self.generator.calls)
                self.assertEqual(self.step(manual=True)["status"],status)
                self.assertEqual(len(self.generator.calls),before)
        # A declaration on an enclosing return cannot be bypassed by choosing its helper.
        self.native.records[4]["Kojo"]["Disposition"] = "supplementable"
        self.native.records[4]["KojoSpans"][0]["Context"]["Disposition"] = "supplementable"
        self.native.records[6]["Kojo"]["Disposition"] = "explicit-refusal"
        self.slot = replace(self.slot,function="M_KOJO_A_MESSAGE_COM_K1_300")
        self.assertEqual(self.step(manual=True)["status"],"author_refusal")
        self.native.records[6]["Kojo"]["Disposition"] = "unknown"
        self.native.records[4]["KojoSpans"] = []
        self.assertEqual(self.step(manual=True)["status"],"coverage_unknown")
        # A partial loss is not complete evidence merely because one span survives.
        self.native = Journal(self.slot.revision)
        part = self.native.records[4]["KojoSpans"][0]
        part["Start"] = 2
        part["Length"] -= 2
        self.assertEqual(self.step(manual=True)["status"],"coverage_unknown")

    def test_history_identity_byte_source_and_utf16_counterexamples(self):
        original = copy.deepcopy(self.native)
        mutations = (
            lambda n: n.frame["Kojo"].update(Epoch=3),
            lambda n: n.frame.update(DecisionId="a-later-menu"),
            lambda n: n.frame.update(InputControl={"Pending": True}),
            lambda n: n.frame["Region"]["Action"].update(FollowingTrainWait=None),
            lambda n: n.records[0].update(Sequence=99),
            lambda n: n.records[1]["Kojo"].update(ParentCallId=999),
            lambda n: n.records[6]["Kojo"].update(Phase="control"),
            lambda n: n.records[5]["Kojo"].update(CallId=10),  # return before child
            lambda n: n.records[5]["Kojo"].update(Disposition="future-required-intent"),
            lambda n: n.records[-1].update(Kojo=None),
            lambda n: n.records[4]["KojoSpans"][0].update(Length=15), # split emoji surrogate
            lambda n: n.records[4]["KojoSpans"][0].update(OriginOffset=1),
            lambda n: n.records[4]["KojoSpans"][0]["Context"]["Source"].update(Revision="0"*64),
        )
        for change in mutations:
            with self.subTest(mutation=mutations.index(change)):
                self.native = copy.deepcopy(original)
                change(self.native)
                result = self.step()
                self.assertEqual(result["status"],"fallback")
                self.assertIsNone(result["overlay"])
        self.assertFalse(self.generator.calls)
        self.native = original
        self.assertEqual(self.step(action=True)["status"],"execution_is_narration_only")
        self.assertEqual(self.step(bake=True,manual=True)["status"],"execution_is_narration_only")
        self.assertEqual(self.step(memory="Unverified future memory")["error"],"memory_scope")
        self.source.write_bytes(SOURCE.replace("quiet","noisy").encode("utf-8"))
        self.assertEqual(self.step()["error"],"conflict")

    def test_reviewed_reuse_and_late_source_or_epoch_do_not_adopt(self):
        runtime = self.runtime()
        generated = self.step(runtime)
        approve(generated["draft"],generated["draft"]["draft_id"],self.library)
        self.assertEqual(self.step(self.runtime("offline"))["status"],"library")
        self.assertEqual(len(self.generator.calls),1)
        # A longer reader prefix cannot split the same event's approval/cache identity.
        for row in self.native.records:
            row["Sequence"] += 1
        self.native.records.insert(0, {"SessionId":"s1","Sequence":1,"Kind":"clear","Text":"","Kojo":None})
        broad = capture_execution(self.native,self.catalog,self.native.frame,self.slot,self.selection,
                                  namespace="save/branch-A")
        narrow = capture_execution(self.native,self.catalog,self.native.frame,self.slot,
                                   replace(self.selection,first=1),namespace="save/branch-A")
        self.assertEqual(broad.key,narrow.key)
        self.native.records.pop(0)
        for row in self.native.records:
            row["Sequence"] -= 1
        # The same live artifact is not shared with another namespace/author or epoch.
        result = self.runtime("offline").step(self.slot,namespace="save/branch-B",execution=self.selection)
        self.assertEqual(result["status"],"offline_miss")
        self.assertEqual(self.step(self.runtime("classic"))["status"],"classic")
        self.generator.during = lambda: self.native.frame["Kojo"].update(Epoch=3)
        # Separate library avoids intentionally reusing the reviewed artifact.
        fresh = HybridRuntime(self.native,self.catalog,Policy("manual",network=True),self.generator)
        self.assertEqual(self.step(fresh,manual=True)["status"],"stale")
        self.native.frame["Kojo"]["Epoch"] = 2
        self.generator.during = lambda: self.source.write_bytes(SOURCE.replace("quiet","noisy").encode("utf-8"))
        fresh = HybridRuntime(self.native,self.catalog,Policy("manual",network=True),self.generator)
        self.assertEqual(self.step(fresh,manual=True)["error"],"conflict")


if __name__ == "__main__":
    unittest.main()
