"""Lossless navigation metadata, NOT an ERB evaluator or migration compiler."""
from __future__ import annotations
import posixpath
import re
import xml.etree.ElementTree as ET
from pathlib import PurePosixPath
from tools.authoring.document import SourceDocument


def resource_path(parent: str, value: str) -> str:
    normalized = value.replace("\\", "/")
    if normalized.startswith("/") or ":" in normalized:
        return normalized  # Report unsafe; never try an unrelated basename fallback.
    return posixpath.normpath(posixpath.join(parent, normalized))

# Every source span retains its original document revision in the catalog.
def records(path: str, doc: SourceDocument):
    lower = path.casefold()
    character = re.search(r"【(\d+)】", path)
    map_match = re.search(r"/物件関連/(\d+)[^/]*/", path)
    character_id = str(int(character.group(1))) if character else None
    map_id = str(int(map_match.group(1))) if map_match else None
    if lower.endswith((".erb", ".erh")):
        for fn in doc.functions():
            name = fn["name"]
            kojo = "口上" in path or name.upper().startswith("M_KOJO")
            command = re.search(r"(?:^|_)COM(?:F|ABLE|_K\d+)?_?(\d+)(?:_|$)", name, re.I)
            if kojo:
                command = re.search(r"COM_K\d+_(\d+)(?:_|$)", name, re.I)
            yield {"kind": "kojo" if kojo else "map" if "/movements/" in lower else
                   "interaction" if "コマンド関連" in path else "function",
                   "name": name, "character": character_id,
                   "event": command.group(1) if command else None, "map_id": map_id,
                   "start": fn["start"], "end": fn["end"], "line": fn["line"],
                   "data": {"occurrence": fn["occurrence"], "semantics": "lexical-not-evaluated"}}
    if lower.startswith("csv/") and lower.endswith(".csv"):
        is_character = re.search(r"(?:^|/)chara\d", lower) is not None
        declared = re.search(r"(?m)^\s*番号\s*,\s*(\d+)", doc.text) if is_character else None
        identity = declared.group(1) if declared else None
        for line, (start, end, text) in enumerate(doc.lines(), 1):
            if not text.strip() or text.lstrip().startswith(";"):
                continue
            fields = [s.strip() for s in text.strip().split(",")]
            if is_character:
                yield {"kind": "character", "name": ",".join(fields[:3]),
                       "character": str(int(identity)) if identity is not None else None,
                       "start": start, "end": end, "line": line,
                       "data": {"fields": fields, "identity": "declared" if identity else "unresolved"}}
            elif PurePosixPath(lower).name == "train.csv" and fields[0].isdigit():
                yield {"kind": "interaction", "name": ",".join(fields[:2]),
                       "event": fields[0], "start": start, "end": end,
                       "line": line, "data": {"fields": fields, "availability": "requires-native-state"}}
    if lower.startswith("resources/"):
        yield from resource_records(path, doc)


def resource_records(path: str, doc: SourceDocument):
    """Read one explicitly selected resource descriptor; do not infer activation."""
    lower = path.casefold()
    if lower.endswith(".csv"):
        animations = {False: None, True: None}
        for line, (start, end, text) in enumerate(doc.lines(), 1):
            text = text.strip()
            if not text:
                continue
            optional = text.startswith(";")
            fields = [s.strip() for s in (text[1:] if optional else text).strip().split(",")]
            if optional and (len(fields) < 2 or
                             (fields[1].upper() != "ANIME" and "." not in fields[1])):
                continue
            if len(fields) < 2 or not fields[0] or not fields[1]:
                continue
            name, source = fields[:2]
            role = "sprite"
            if source.upper() == "ANIME":
                animations[optional] = name.upper()
                role = "animation"
            elif animations[optional] == name.upper():
                role = "frame"
            else:
                animations[optional] = None
            target = None if role == "animation" else resource_path(posixpath.dirname(path), source)
            yield {"kind": "resource_candidate" if optional else "resource", "name": name, "start": start, "end": end,
                   "line": line, "data": {"format": "csv", "role": role, "source": source,
                   "target": target, "parameters": fields[2:], "fields": fields,
                   "activation": "commented-runtime-specific" if optional else "declared"}}
    if lower.endswith(".xml"):
        # These are descriptor metadata; loading/activation remains engine-specific.
        if "<!DOCTYPE" in doc.text.upper() or "<!ENTITY" in doc.text.upper():
            raise ValueError("XML entities are not asset mappings.")
        xml = re.sub(r"^\s*<\?xml\b.*?\?>", "", doc.text, count=1, flags=re.S)
        tree = ET.fromstring(xml)
        if tree.tag != "sprites":
            raise ValueError("Unrecognized XML descriptor; original retained.")
        for i, node in enumerate(tree, 1):
            name = node.get("name")
            if not name or node.tag not in {"i", "a"}:
                raise ValueError("Unrecognized sprite XML element; original retained.")
            if node.tag == "a":
                if node.get("width") is None or node.get("height") is None:
                    raise ValueError("Animation size is missing; original retained.")
                yield {"kind": "resource", "name": name, "line": i, "start": 0, "end": len(doc.data),
                       "data": {"format": "xml", "role": "animation", "source": "ANIME", "target": None,
                       "parameters": [node.get("width"), node.get("height")], "attributes": dict(node.attrib),
                       "activation": "not-verified", "locator": "element-index-not-source-line"}}
                children = list(node)
            else:
                children = [node]
            for frame, child in enumerate(children, 1):
                if child.tag != ("f" if node.tag == "a" else "i") or not child.get("src"):
                    raise ValueError("Unrecognized image/frame element; original retained.")
                yield {"kind": "resource", "name": name, "line": i, "start": 0, "end": len(doc.data),
                       "data": {"format": "xml", "role": "frame" if node.tag == "a" else "sprite",
                       "source": child.get("src"), "parameters": child.get("param", "").split(","),
                       "target": resource_path("resources", child.get("src")), "attributes": dict(child.attrib),
                       "frame_index": frame if node.tag == "a" else None,
                       "activation": "not-verified", "locator": "element-index-not-source-line"}}
