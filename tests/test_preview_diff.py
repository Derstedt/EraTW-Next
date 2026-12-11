"""An independent unified-patch interpreter verifies the *entire* preview."""
import random
import re
import unittest

from tools.authoring.document import Edit, SourceDocument


def lf_lines(text):
    parts = text.split("\n")
    return [part + "\n" for part in parts[:-1]] + ([parts[-1]] if parts[-1] else [])


def replay(before, patch):
    """Parse hunk counts/context/deletions independently of edit ranges."""
    if not patch:
        return before
    source = lf_lines(before)
    records = lf_lines(patch)
    if records[:2] != ["--- before\n", "+++ after\n"]:
        raise AssertionError("Bad patch headers")
    result, cursor, row = [], 0, 2
    while row < len(records):
        match = re.fullmatch(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@\n", records[row])
        if not match:
            raise AssertionError(f"Bad hunk header: {records[row]!r}")
        a, ac, b, bc = match.groups()
        ac, bc = int(ac or 1), int(bc or 1)
        start = int(a) - (ac != 0)
        if start < cursor:
            raise AssertionError("Overlapping hunks")
        result.extend(source[cursor:start]); cursor = start
        if len(result) != int(b) - (bc != 0):
            raise AssertionError("Wrong new hunk coordinate")
        row += 1
        consumed = produced = 0
        while row < len(records) and not records[row].startswith("@@ "):
            record = records[row]; row += 1
            tag, value = record[:1], record[1:]
            if row < len(records) and records[row] == "\\ No newline at end of file\n":
                value = value[:-1]; row += 1
            if tag in ("-", " "):
                if cursor >= len(source) or source[cursor] != value:
                    raise AssertionError("Old text/context mismatch")
                consumed += 1; cursor += 1
            if tag in ("+", " "):
                produced += 1; result.append(value)
            if tag not in ("+", "-", " "):
                raise AssertionError("Invalid patch record")
        if (consumed, produced) != (ac, bc):
            raise AssertionError("Hunk counts do not match records")
    return "".join(result + source[cursor:])


class PreviewTests(unittest.TestCase):
    def check(self, text, character_edits, codec="utf-8", bom=b""):
        raw = bom + text.encode(codec)
        doc = SourceDocument.load(raw, codec)
        edits = [Edit(len(bom) + len(text[:a].encode(codec)),
                      len(bom) + len(text[:b].encode(codec)), text[a:b], replacement)
                 for a, b, replacement in character_edits]
        proposal = doc.propose(doc.revision, edits)
        after = SourceDocument.load(proposal.data, codec)
        self.assertEqual(after.text, replay(text, proposal.diff), proposal.diff)
        self.assertEqual(proposal.data, doc.edit(doc.revision, edits))
        return proposal

    def test_empty_create_delete_and_no_final_lf(self):
        for old, edits in [("", [(0, 0, "hello")]), ("hello", [(0, 5, "")]),
                           ("hello", [(5, 5, "中🙂")]), ("hello\n", [(6, 6, "tail")]),
                           ("a\nb", [(2, 3, "c")]), ("a\n", [(1, 2, "")]),
                           ("a", [(1, 1, "\n")])]:
            with self.subTest(old=old, edits=edits): self.check(old, edits)

    def test_newline_payload_is_not_normalized(self):
        for ending in ["\n", "\r\n", "\r"]:
            text = ending.join(["A", "B", "C", "D"])
            self.check(text, [(text.index("B"), text.index("C"), "新\r\n内容\n")])
        self.check("a\r\nb", [(2, 2, "X")])
        self.check("a\x85b\u2028c", [(2, 3, "🙂")])

    def test_utf16_alignment_and_legacy_codecs(self):
        for codec, bom in [("utf-8", b"\xef\xbb\xbf"), ("utf-16-le", b"\xff\xfe"),
                           ("utf-16-be", b"\xfe\xff"), ("cp932", b""), ("gbk", b"")]:
            self.check("@F\r\nPRINTL 中文\nEND\n", [(11, 13, "早安")], codec, bom)
        for codec, bom in [("utf-16-le", b"\xff\xfe"), ("utf-16-be", b"\xfe\xff")]:
            self.check("\u0a00\u0100\n文🙂\n", [(3, 5, "中")], codec, bom)

    def test_disjoint_hunks_and_deltas(self):
        text = "".join(f"row{i}\n" for i in range(100))
        edits = [(text.index("row5"), text.index("row5") + 4, "NEW\nEXTRA"),
                 (text.index("row80"), text.index("row80") + 5, "last")]
        proposal = self.check(text, list(reversed(edits)))
        self.assertEqual(2, proposal.diff.count("@@ -"))
        self.assertNotIn("row40", proposal.diff)

    def test_adjacent_and_same_line_edits(self):
        self.check("abc\ndef\n", [(0, 1, "X"), (1, 2, "Y"), (2, 3, "Z")])
        self.check("abc\ndef\n", [(0, 3, ""), (3, 4, ""), (4, 7, "中文")])

    def test_noop_edits_do_not_enlarge_hunks(self):
        text = "".join(f"row{i}\n" for i in range(100))
        p = self.check(text, [(0, 4, "new"), (text.index("row90"), text.index("row90") + 5, "row90")])
        self.assertNotIn("row90", p.diff)

    def test_whole_file_replacement_remains_complete(self):
        before = "same\n" * 1000
        after = before[:100] + "change\n" + before[200:]
        self.check(before, [(0, len(before), after)])

    def test_repeated_lines_only_include_edited_regions(self):
        before = "PRINTL repeated\n" * 10000
        pos = 15 * 5000
        p = self.check(before, [(pos, pos + 6, "PRINTW")])
        self.assertLess(len(p.diff), 1000)

    def test_exact_4mib_preview_independently_replays_every_edit(self):
        line = "PRINTL original repeated text\n"
        text = (line * ((4 << 20) // len(line) + 1))[:4 << 20]
        edits = []
        for index in range(80):
            at = text.index("original", len(text) * (index + 1) // 81)
            edits.append((at, at + 8, f"new{index}\n中文🙂"))
        result = self.check(text, edits)
        self.assertEqual(4 << 20, len(text.encode()))
        self.assertEqual(80, result.diff.count("@@ -"))

    def test_1000_random_unicode_patches_replay_exactly(self):
        rng = random.Random(17017)
        for iteration in range(1000):
            text = "".join(rng.choice(["中", "🙂", "a", "b", "\r", "\n", "\u0a00"]) for _ in range(rng.randrange(0, 140)))
            points = sorted(rng.sample(range(len(text) + 1), rng.randrange(1, min(12, len(text) + 1) + 1)))
            edits = []
            for i in range(0, len(points), 2):
                a, b = points[i], points[min(i + 1, len(points) - 1)]
                replacement = "".join(rng.choice(["新", "🙂", "\r", "\n", "x"]) for _ in range(rng.randrange(0, 12)))
                edits.append((a, b, replacement))
            codec, bom = [("utf-8", b""), ("utf-16-le", b"\xff\xfe"),
                          ("utf-16-be", b"\xfe\xff")][iteration % 3]
            with self.subTest(iteration=iteration): self.check(text, edits, codec, bom)


if __name__ == "__main__": unittest.main()
