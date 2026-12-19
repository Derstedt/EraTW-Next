#!/usr/bin/env python3
"""Compose an exact upstream checkout with the original, reviewable Next overlay.

Only managed build files are written. Re-running is idempotent; edited managed
files are not overwritten. This is not a game/mod importer.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import struct
import zlib

PIN = "ff3ce7e090f33c8f935878765e345e9cf1b8904c"
THREAD = "Scripts/EmueraThread.cs"
PRINT = "Scripts/Emuera/GameView/EmueraConsole.Print.cs"
DISPLAY_LINE = "Scripts/Emuera/GameView/ConsoleDisplayLine.cs"
DISPLAY_BUTTON = "Scripts/Emuera/GameView/ConsoleButtonString.cs"
DISPLAY_IMAGE = "Scripts/Emuera/GameView/ConsoleImagePart.cs"
DISPLAY_SHAPE = "Scripts/Emuera/GameView/ConsoleShapePart.cs"
DISPLAY_BOX = "Scripts/Emuera/GameView/ConsoleDivPart.cs"
HOST = "Scripts/EmueraMain.cs"
SURFACE = "Scripts/EmueraContent.cs"
CONTENT = "Scripts/Emuera/Content/AppContents.cs"
VARIABLE = "Scripts/Emuera/GameData/Variable/VariableToken.cs"
SAVE = "Scripts/Emuera/GameData/Variable/VariableEvaluator.cs"
UTILS = "Scripts/uEmuera/Utils.cs"
READER = "Scripts/Emuera/Sub/EraStreamReader.cs"
STATE = "Scripts/Emuera/GameProc/Process.State.cs"
CALLED = "Scripts/Emuera/GameProc/Process.CalledFunction.cs"
BUTTON = "Scripts/Emuera/GameView/ConsoleButtonString.cs"
SCRIPT = "Scripts/Emuera/GameProc/Process.ScriptProc.cs"
BUFFER = "Scripts/Emuera/GameView/PrintStringBuffer.cs"
PART = "Scripts/Emuera/GameView/AConsoleDisplayPart.cs"
STYLED = "Scripts/Emuera/GameView/ConsoleStyledString.cs"
CONTEXT = "Scripts/Emuera/GameProc/ExecutionContext.cs"
MANIFEST = ".next-overlay.json"


def replace_once(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise ValueError(f"Upstream hook must match exactly once: {old[:100]!r}")
    return text.replace(old, new, 1)


def replace_between(text: str, start: str, end: str, replacement: str) -> str:
    if text.count(start) != 1 or text.count(end) != 1:
        raise ValueError("Native method boundary is not unique.")
    a, b = text.index(start), text.index(end)
    if b <= a:
        raise ValueError("Native method boundaries are reversed.")
    return text[:a] + replacement + text[b:]


def patch_thread(text: str) -> str:
    text = replace_once(text, "public class EmueraThread", "public partial class EmueraThread")
    text = replace_once(text, "sealed class PendingInput", "sealed partial class PendingInput")
    text = replace_once(text, "if (pendingInput == null)", "if (pendingInput == null && NextPlayerMaySubmit())")
    text = replace_once(text, "pendingInput = new PendingInput(c, skip, mouseButton, from_button);",
        "pendingInput = new PendingInput(c, skip, mouseButton, from_button);\n                NextBindPlayerInput(pendingInput);")
    text = replace_once(text, "void Work()\n\t{", """void Work()
\t{
        System.Exception nextError = null;
        try { EraTW.Next.GEmuera.NextBridge.Begin(); WorkCore(); }
        catch (System.Exception error) when (EraTW.Next.GEmuera.NextBridge.Enabled)
        { nextError = error; }
        finally
        {
            try { EraTW.Next.GEmuera.NextBridge.End(nextError); }
            finally { NextFinishCheckpoint(false); }
        }
\t}

    void WorkCore()
\t{""")
    start = "MinorShift.Emuera.Program.Main(new string[0] { });"
    text = replace_once(text, start, "var nextFixtureInputs = NextCheckFixtureBeforeStart(effectiveDebug);\n\t\t"
        + start + "\n        NextCheckFixtureAfterStart(nextFixtureInputs);")
    # Mailbox initialization MUST precede the first advertised input request.
    marker = "ClearPendingInput();\n\t\tvar console = MinorShift.Emuera.GlobalStatic.Console;"
    text = replace_once(text, marker, marker +
        "\n        NextBeginCheckpointSession();\n        EraTW.Next.GEmuera.NextBridge.Publish(console, true);")
    marker = "while(running)\n\t\t{\n\t\t\tskipflag = false;"
    text = replace_once(text, marker, marker + "\n            NextServiceCheckpoint(console);\n            NextObserveCheckpointWait(console);")
    text = replace_once(text, "if(console.IsWaitingInput)",
        "if(console.IsWaitingInput && NextInputMatches(nextInput, console))")
    marker = '\t\t\t\t\tGodot.GD.PrintErr("[EmueraThread] Timer.Update failed: " + ex);\n\t\t\t\t}'
    text = replace_once(text, marker, marker + "\n                NextObserveCheckpointWait(console);"
        "\n                EraTW.Next.GEmuera.NextBridge.Publish(console);")
    marker = "inputEvent.Reset();\n\t\t\t\tnextInput = TakePendingInput();\n\t\t\t\tif (nextInput != null)\n\t\t\t\t\tbreak;"
    text = replace_once(text, marker, marker + "\n                NextServiceCheckpoint(console);")
    # Publish the resulting revision while the old envelope still owns the
    # mailbox. Releasing first permits a late duplicate of the old frame.
    text = replace_once(text, "void CompletePendingInput(PendingInput completedInput)",
        "void CompletePendingInput(PendingInput completedInput, string outcome)")
    text = replace_once(text,
        "void CompletePendingInput(PendingInput completedInput, string outcome)\n\t{",
        "void CompletePendingInput(PendingInput completedInput, string outcome)\n\t{\n"
        "        NextCompleteInput(completedInput, outcome);\n"
        "        EraTW.Next.GEmuera.NextBridge.Publish(MinorShift.Emuera.GlobalStatic.Console, true);")
    text = replace_once(text, "\t\t\t\t\tCompletePendingInput(nextInput);",
        '\t\t\t\t\tCompletePendingInput(nextInput, consumed ? "handled" : "handler-failed");')
    text = replace_once(text, "\t\t\t\tCompletePendingInput(nextInput);",
        '\t\t\t\tCompletePendingInput(nextInput, "stale-before-consumption");')
    # Never hold lifecycleGate while joining: a running timer/input publisher
    # may need SignalInputEvent(), which acquires that very gate.
    text = replace_between(text, "\tpublic void End()\n", "\n\t/// <summary>\n\t/// Lifecycle state",
        """\tpublic void End()
\t{
        Thread stoppingWorker;
        lock (lifecycleGate)
        {
            if (!running && thread == null) return;
            running = false;
            inputEvent?.Set();
            stoppingWorker = thread;
        }
        if (stoppingWorker != null)
            LegacyThreadQuiescence.WaitForStopOrThrow(stoppingWorker,
                TimeSpan.FromMilliseconds(StopJoinTimeoutMilliseconds), "ending the legacy session");
        lock (lifecycleGate)
        {
            // A new worker may start only after the old one exited. Do not
            // release its event if another owner started it in the meantime.
            if (ReferenceEquals(thread, stoppingWorker))
                ReleaseStoppedWorkerResourcesLocked();
        }
\t}
""")
    return text


def patch_surface(text: str) -> str:
    marker = ("void OnButtonPressed(string input, long generation, bool skip = false, int mouseVk = 0x01)\n"
              "\t{\n\t\tRememberCurrentContentScroll();")
    return replace_once(text, marker, marker +
        "\n        if (NextTrySubmitButton(input, generation, skip, mouseVk)) return;")


def patch_button(text: str) -> str:
    # The old renderer still needs separate laid-out buttons. Propagate an
    # opaque, in-process marker only along actual visual splits.
    property_anchor = "\t\tpublic Int64 Generation { get; private set; }"
    text = replace_once(text, property_anchor, property_anchor +
                        "\n\t\tinternal object NextFragmentGroup { get; private set; }")
    split_anchor = "\t\t\tret.Generation = this.Generation;"
    return replace_once(text, split_anchor, split_anchor +
                        "\n\t\t\tif (ret.IsButton && EraTW.Next.GEmuera.NextBridge.Enabled)" +
                        "\n\t\t\t\tret.NextFragmentGroup = this.NextFragmentGroup ??= new object();")


def patch_print(text: str) -> str:
    text = replace_once(text, "displayLineList.Clear();", 'displayLineList.Clear();\n                NextRecord("clear");')
    text = replace_once(text, "displayLineList.Add(line);",
        "displayLineList.Add(line);\n                NextRecordLine(line);")
    text = replace_once(text, "int delNum = 0;", "int delNum = 0;\n            int nextRemovedRows = 0;")
    marker = "displayLineList.RemoveAt(displayLineList.Count - 1);"
    text = replace_once(text, marker, marker + "\n                    nextRemovedRows++;")
    marker = "\t\t\t\tlastDrawnLineNo = -1;\n\t\t\t}\n\t\t\tif (delNum > 0)"
    text = replace_once(text, marker,
        '\t\t\t\tlastDrawnLineNo = -1;\n'
        '                if (nextRemovedRows > 0) NextRecord("remove", count: nextRemovedRows);\n'
        '\t\t\t}\n\t\t\tif (delNum > 0)')
    text = replace_once(text,
        "\t\t\t\tif (displayLineList.Count > Config.MaxLog)\n\t\t\t\t\tdisplayLineList.RemoveAt(0);",
        """                if (displayLineList.Count > Config.MaxLog)
                {
                    displayLineList.RemoveAt(0);
                    NextRecord("trim", count: 1);
                }""")
    text = replace_once(text, "this.bgColor = color;", 'this.bgColor = color;\n            NextRecord("background", color.ToArgb().ToString("X8"));')
    return text


def patch_content(text: str) -> str:
    # Keep first-definition ownership. A duplicate animation may collide with a
    # static image (Frames=null); its frames must not mutate either predecessor.
    return replace_once(text, "currentAnime = existing;",
        """definition.Frames = new List<LazySpriteDefinition>();
                            currentAnime = definition; // unregistered duplicate group, never the retained sprite""")


def patch_variable(text: str) -> str:
    # Emuera LOCAL(S/F) survives function returns and is shared by recursion.
    # ARG(S/F) and #DIM DYNAMIC remain owned by the upstream call-frame logic.
    for kind, code in (("Int64", "LOCAL"), ("double", "LOCALF"), ("string", "LOCALS")):
        marker = kind + "[] GetArrayLocal()\n\t\t\t{\n"
        text = replace_once(text, marker, marker +
            "\t\t\t\t// Legacy LOCAL storage is per function, including recursive calls.\n" +
            f"\t\t\t\tif (EraTW.Next.GEmuera.NextBridge.Enabled && Code == VariableCode.{code}) return FallbackArray();\n")
    return text


def patch_utils(text: str) -> str:
    for method, directory in (("ResolveExistingDirectoryPath", "true"), ("ResolveExistingFilePath", "false")):
        old = ("public static string " + method + "(string path)\n"
               "        {\n            if (UseGodotFileApi())\n"
               "                return ResolveExistingPath(path, " + directory + ");\n"
               "            return NormalizePath(path);\n        }")
        text = replace_once(text, old, old.replace("return NormalizePath(path);",
            "return EraTW.Next.GEmuera.NativePaths.Resolve(NormalizePath(path), " + directory + ");"))
    for old, new in (
        ("return Directory.Exists(path);", "return Directory.Exists(ResolveExistingDirectoryPath(path));"),
        ("return File.Exists(path);", "return File.Exists(ResolveExistingFilePath(path));"),
        ("return File.ReadAllBytes(path);", "return File.ReadAllBytes(ResolveExistingFilePath(path));"),
        ("return File.ReadAllLines(path, encoding);", "return File.ReadAllLines(ResolveExistingFilePath(path), encoding);"),
    ):
        text = replace_once(text, old, new)
    return text


def patch_region_state(text: str) -> str:
    text = replace_once(text, "internal sealed class ProcessState", "internal sealed partial class ProcessState")
    # Arguments have already been evaluated and assigned by the native VM.
    text = replace_once(text, "functionList.Add(call);",
        "functionList.Add(call);\n            EraTW.Next.GEmuera.NativeRegion.Enter(call, srcArgs);\n"
        "            EraTW.Next.GEmuera.NativeKojo.Enter(call, srcArgs);")
    text = replace_once(text, "TryFinalizeEraFlGMapLoad(called);",
        "EraTW.Next.GEmuera.NativeKojo.Returned(called, ret);\n"
        "            EraTW.Next.GEmuera.NativeRegion.Returned(called, ret);\n\t\t\tTryFinalizeEraFlGMapLoad(called);")
    text = replace_once(text, "public void ReturnF(SingleTerm ret)\n\t\t{",
        "public void ReturnF(SingleTerm ret)\n\t\t{\n"
        "            EraTW.Next.GEmuera.NativeKojo.Returned(functionList[functionList.Count - 1],\n"
        "                ret != null && ret.GetEraType() == EraType.Integer ? ret.Int : (long?)null);\n"
        "            EraTW.Next.GEmuera.NativeRegion.Returned(functionList[functionList.Count - 1],\n"
        "                ret != null && ret.GetEraType() == EraType.Integer ? ret.Int : (long?)null);")
    return text


def patch_region_button(text: str) -> str:
    marker = "\t\tpublic ScriptPosition ErrPos { get; set; }"
    text = replace_once(text, marker, marker +
        "\n        internal EraTW.Next.GEmuera.NativeSource NextOrigin { get; private set; } ="
        " EraTW.Next.GEmuera.NativeRegion.OutputOrigin();")
    return replace_once(text, "ret.Generation = this.Generation;",
        "ret.Generation = this.Generation;\n            ret.NextOrigin = this.NextOrigin;")


def patch_kojo_script(text: str) -> str:
    marker = "\t\t\t\t\tif (func.Function.Instruction != null)"
    text = replace_once(text, marker,
        "\t\t\t\t\tvar nextKojo = EraTW.Next.GEmuera.NativeKojo.BeforeInstruction(func);\n" + marker)
    marker = "\t\t\t\t\t\tdoNormalFunction(func);\n\t\t\t\t}"
    return replace_once(text, marker,
        "\t\t\t\t\t\tdoNormalFunction(func);\n"
        "\t\t\t\t\tEraTW.Next.GEmuera.NativeKojo.AfterInstruction(nextKojo, func, state.CurrentLine);\n\t\t\t\t}")


def patch_kojo_buffer(text: str) -> str:
    text = replace_once(text, "internal sealed class PrintStringBuffer", "internal sealed partial class PrintStringBuffer")
    marker = "AddDisplayPart(new ConsoleStyledString(builder.ToString(), lastStringStyle));"
    if text.count(marker) != 3 or text.count("builder.Append(str);") != 2:
        raise ValueError("Native print-buffer provenance hooks changed.")
    text = text.replace(marker, "AddDisplayPart(NextBuffered(new ConsoleStyledString(builder.ToString(), lastStringStyle)));")
    return text.replace("builder.Append(str);", "builder.Append(str);\n                NextAppended(str);")


def patch_kojo_part(text: str) -> str:
    return replace_once(text, "abstract class AConsoleDisplayPart", "abstract partial class AConsoleDisplayPart")


def patch_kojo_styled(text: str) -> str:
    return replace_once(text, "ret.XsubPixel = this.XsubPixel;",
        "ret.XsubPixel = this.XsubPixel;\n            NextSplit(ret, index);")


def patch_call_trace(text: str) -> str:
    text = replace_once(text, "functionList.Add(call);",
        "functionList.Add(call);"
        "\n            EraTW.Next.GEmuera.NativeCallTrace.Record(call, false, functionList.Count);")
    text = replace_once(text, "TryFinalizeEraFlGMapLoad(called);",
        ""
        "EraTW.Next.GEmuera.NativeCallTrace.Record(called, true, functionList.Count);\n\t\t\tTryFinalizeEraFlGMapLoad(called);")
    text = replace_once(text, "PushContext(new ExecutionContext(called.CurrentLabel, CurrentContext));",
        "PushContext(new ExecutionContext(called.CurrentLabel, CurrentContext));\n"
        "                    EraTW.Next.GEmuera.NativeCallTrace.Record(called, false, functionList.Count);")
    text = replace_once(text, "currentLine = functionList[functionList.Count - 1].ReturnAddress;",
        ""
        "EraTW.Next.GEmuera.NativeCallTrace.Record(functionList[functionList.Count - 1], true, functionList.Count);\n"
        "            currentLine = functionList[functionList.Count - 1].ReturnAddress;")


    return replace_once(text, "public LogicalLine ErrorLine", """// Diagnostic only: no locals, references, stack reconstruction or save writes.
        internal EraTW.Next.GEmuera.NativeCallSite[] CaptureNextWaitCallPath()
        {
            var result = new EraTW.Next.GEmuera.NativeCallSite[functionList.Count];
            for (int i = 0; i < functionList.Count; i++)
            {
                var call = functionList[i];
                var label = call.CurrentLabel;
                var ret = call.ReturnAddress;
                result[i] = new EraTW.Next.GEmuera.NativeCallSite(
                    new EraTW.Next.GEmuera.NativeSource(label?.Position?.Filename ?? "",
                        label?.Position?.LineNo ?? 0, label?.LabelName ?? ""),
                    ret == null ? null : new EraTW.Next.GEmuera.NativeSource(ret.Position?.Filename ?? "",
                        ret.Position?.LineNo ?? 0, ret.ParentLabelLine?.LabelName ?? ""));
            }
            return result;
        }

        public LogicalLine ErrorLine""")


def fixture_image() -> bytes:
    """Original 2x2 RGBA probe, generated in the private composed checkout."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    pixels = b"\x00" + bytes([32, 64, 96, 255, 96, 64, 32, 255])
    pixels += b"\x00" + bytes([16, 16, 16, 255, 240, 240, 240, 255])
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b""))


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


N01_PATHS = tuple("Scripts/Emuera/" + path for path in (
    "GameData/ParserMediator.cs",
    "Program.cs", "Config/Config.cs", "Sub/Preload.cs", "GameProc/Process.cs",
    "GameProc/ErbLoader.cs", "GameProc/Process.LazyLoading.cs", "GameData/StrForm.cs",
    "GameView/EmueraConsole.cs"))


def patch_n01(path: str, text: str) -> str:
    enabled = "MinorShift.Emuera.GameProc.ErbLoader.N01Selected"

    def guard(signature: str, statement: str) -> None:
        nonlocal text
        anchor = signature + "\n\t\t{"
        text = replace_once(text, anchor, anchor + f"\n\t\t\tif ({enabled}) {statement}")

    if path.endswith("/Process.cs"):
        text = replace_once(text, "Preload.Load(Program.ErbDir, !Config.UseLazyLoading);",
                            "if (!ErbLoader.N01Selected) Preload.Load(Program.ErbDir, !Config.UseLazyLoading);")
        first = "HeaderFileLoader hLoader = new HeaderFileLoader(console, idDic, this);"
        last = 'MarkLoad("erb");'
        text = replace_once(text, first, """if (ErbLoader.N01Selected)
                {
                    LexicalAnalyzer.UseMacro = false;
                    if (!new ErbLoader(console, exm, this).LoadN01(labelDic)) return false;
                    noError = true;
                }
                else
                {
                """ + first)
        text = replace_once(text, last, last + "\n                }")
        guard("public async Task ReloadErbAsync()", "return;")
        guard("public async Task ReloadPartialErbAsync(List<string> path)", "return;")
        text = replace_once(text, "string extents = position.Filename.Substring(",
                            'if (ErbLoader.N01Selected) return string.Empty;\n            string extents = position.Filename.Substring(')
    elif path.endswith("/ParserMediator.cs"):
        text = replace_once(text, "private class ParserWarning",
                            "internal static string[] N01Warnings()\n"
                            "        {\n"
                            "            var result = new string[System.Math.Min(8, warningList.Count)];\n"
                            "            for (int i = 0; i < result.Length; ++i) result[i] = FormatWarning(warningList[i]);\n"
                            "            return result;\n"
                            "        }\n\n"
                            "        private class ParserWarning")
    elif path.endswith("/ErbLoader.cs"):
        text = replace_once(text, "string FunctionNotFoundName = null;",
                            "if (LinkN01DeferredMissing(func)) continue;\n\t\t\t\t\tstring FunctionNotFoundName = null;")
        text = replace_once(text, "internal sealed class ErbLoader", "internal sealed partial class ErbLoader")
        for name in ("LoadErbFilesAsync(string erbDir, bool displayReport, LabelDictionary labelDictionary, bool useLazyLoading = false)",
                     "LoadErbsAsync(List<string> path, LabelDictionary labelDictionary, bool isLazyLoading = false)"):
            guard("public async Task<bool> " + name, "return false;")
    elif path.endswith("/Process.LazyLoading.cs"):
        guard("public bool TryLazyLoadErb(string functionName)", "return false;")
        guard("public bool PreloadEventLoadLazyErbs()", "return false;")
    elif path.endswith("/EmueraConsole.cs"):
        for name in ("ReloadErb()", "ReloadPartialErb(List<string> path)", "ReloadFolder(string erbPath)",
                     "DebugCommand(string com, bool munchkin, bool outputDebugConsole)"):
            guard("public void " + name, "return;")
    elif path == READER:
        for name in ("Open", "OpenOnCache"):
            guard(f"public bool {name}(string path, string name)",
                  'if (Path.GetExtension(path).ToLowerInvariant() is ".erb" or ".erh") return false;')
    elif path.endswith("/Program.cs"):
        text = replace_once(text, "int argsStart = 0;",
                            f'if ({enabled} && args.Length != 0) throw new System.InvalidOperationException("N01: script arguments");\n\t\t\tint argsStart = 0;')
        text = replace_once(text, "if (!uEmuera.Utils.DirectoryExists(ErbDir))\n",
                            f"if (!{enabled} && !uEmuera.Utils.DirectoryExists(ErbDir))\n")
    elif path.endswith("/Config.cs"):
        guard("private static long getUpdateKey()", "return 0;")
    elif path.endswith("/Preload.cs"):
        guard("static bool IsPreloadTarget(string path, bool includeErb)",
              'return Path.GetExtension(path).Equals(".csv", StringComparison.OrdinalIgnoreCase);')
    else:
        text = replace_once(text, "internal sealed class StrForm", "internal sealed partial class StrForm")
    return text


def compose(upstream: Path, own: Path) -> None:
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=upstream, text=True).strip()
    if actual != PIN:
        raise ValueError(f"Expected gEmuera {PIN}, got {actual}")
    originals = {
        path: subprocess.check_output(["git", "show", f"{PIN}:{path}"], cwd=upstream)
        for path in (THREAD, PRINT, HOST, CONTENT, VARIABLE, UTILS, READER, SURFACE, STATE, CALLED, BUTTON, SCRIPT, BUFFER, PART, STYLED, SAVE, CONTEXT, DISPLAY_LINE, DISPLAY_IMAGE, DISPLAY_SHAPE, DISPLAY_BOX, *N01_PATHS)
    }
    desired: dict[str, bytes] = {}
    for path, raw in originals.items():
        text = raw.decode("utf-8-sig").replace("\r\n", "\n")
        if path in N01_PATHS:
            text = patch_n01(path, text)
        elif path == SCRIPT:
            text = patch_kojo_script(text)
        elif path == BUFFER:
            text = patch_kojo_buffer(text)
        elif path == PART:
            text = patch_kojo_part(text)
        elif path == STYLED:
            text = patch_kojo_styled(text)
        elif path == STATE:
            text = patch_call_trace(text)
            text = patch_region_state(text)
        elif path == CALLED:
            text = replace_once(text, "internal sealed class CalledFunction", "internal sealed partial class CalledFunction")
        elif path == BUTTON:
            text = replace_once(text, "internal sealed class ConsoleButtonString",
                                "internal sealed partial class ConsoleButtonString")
            text = patch_region_button(patch_button(text))
        elif path == CONTEXT:
            text = replace_once(text, "internal sealed class ExecutionContext",
                                "internal sealed partial class ExecutionContext")
        elif path == DISPLAY_LINE:
            text = replace_once(text, "internal sealed class ConsoleDisplayLine",
                                "internal sealed partial class ConsoleDisplayLine")
        elif path == THREAD:
            text = patch_thread(text)
        elif path == PRINT:
            text = patch_print(text)
        elif path == SURFACE:
            text = patch_surface(text)
        elif path == CONTENT:
            text = patch_content(text)
        elif path == SAVE:
            text = replace_once(text, "internal sealed class VariableEvaluator",
                                "internal sealed partial class VariableEvaluator")
            anchor = "\t\t\treturn true;\n\t\t}\n\n\t\tpublic void DelData(int dataIndex)"
            text = replace_once(text, anchor, "\t\t\tEraTW.Next.GEmuera.NextBridge.LoadedSave(dataIndex);\n" + anchor)
        elif path == VARIABLE:
            text = patch_variable(text)
        elif path == UTILS:
            text = patch_utils(text)
        elif path == DISPLAY_IMAGE:
            text = replace_once(text, "class ConsoleImagePart :", "partial class ConsoleImagePart :")
        elif path == DISPLAY_SHAPE:
            text = replace_once(text, "abstract class ConsoleShapePart :", "abstract partial class ConsoleShapePart :")
            text = replace_once(text, "sealed class ConsoleRectangleShapePart :", "sealed partial class ConsoleRectangleShapePart :")
        elif path == DISPLAY_BOX:
            text = replace_once(text, "sealed class ConsoleDivPart :", "sealed partial class ConsoleDivPart :")
        elif path == READER:
            text = patch_n01(path, text)
            text = replace_once(text,
                "stream = new FileStream(filepath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite);",
                "stream = new FileStream(uEmuera.Utils.ResolveExistingFilePath(filepath), FileMode.Open, FileAccess.Read, FileShare.ReadWrite);")
        else:
            marker = "bool useSessionIsolation = GenericUtils.GetRuntimeDiagnosticsConfig()?.MigrationSessionIsolationEnabled == true;"
            text = replace_once(text, marker,
                "bool useSessionIsolation = EraTW.Next.GEmuera.NextBridge.Enabled || "
                "GenericUtils.GetRuntimeDiagnosticsConfig()?.MigrationSessionIsolationEnabled == true;")
        desired[path] = text.encode("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8")
    overlay = own / "integrations/gemuera"
    for file in sorted(overlay.rglob("*")):
        if not file.is_file():
            continue
        relative = file.relative_to(overlay).as_posix()
        data = file.read_bytes()
        if relative.startswith("fixture/"):
            data = data.decode("utf-8-sig").replace("\r\n", "\n").encode("utf-8-sig")
        desired["Next/" + relative] = data
    desired["Next/fixture/resources/probe.png"] = fixture_image()
    marker = upstream / MANIFEST
    previous = json.loads(marker.read_text(encoding="utf-8"))["files"] if marker.exists() else {}
    for name, expected in previous.items():
        if not (name in originals or (name.startswith("Next/") and ".." not in Path(name).parts)):
            raise ValueError("Invalid managed build path.")
        path = upstream / name
        if path.is_symlink() or not path.is_file() or digest(path.read_bytes()) != expected:
            raise ValueError(f"Managed source was edited; refusing to overwrite: {name}")
    for name in desired:
        path = upstream / name
        if name not in previous and path.exists():
            if name not in originals or path.read_bytes() != originals[name]:
                raise ValueError(f"Unmanaged source would be overwritten: {name}")
    # Every hook and every prior managed file is validated before the first write.
    for name, data in desired.items():
        path = upstream / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists() or path.read_bytes() != data:
            path.write_bytes(data)
    for name in previous.keys() - desired.keys():
        (upstream / name).unlink()
    marker.write_text(json.dumps({"upstream": PIN, "files": {
        name: digest(data) for name, data in desired.items()
    }}, sort_keys=True, indent=2), encoding="utf-8")
    print(json.dumps({"upstream": PIN, "overlay": "integrations/gemuera",
        "modifiedUpstreamFiles": list(originals), "idempotent": True,
        "note": "Parser, world state, timers, saves and canary lifecycle remain upstream-owned."}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream", type=Path)
    args = parser.parse_args()
    compose(args.upstream.resolve(), Path(__file__).resolve().parents[1])
