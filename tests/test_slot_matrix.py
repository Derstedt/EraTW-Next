"""Original single-pixel exports. Decode and B02 receipts here are test doubles."""
from dataclasses import replace
from hashlib import sha256
import json
from struct import pack
import unittest
import zlib

from tools.content.slot_matrix import SetReview, Target, evaluate, fingerprint, strict_matrix


def pixel(red):
    def chunk(tag, data):
        return pack(">I", len(data)) + tag + data + pack(">I", zlib.crc32(tag + data))

    header = chunk(b"IHDR", pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
    data = chunk(b"IDAT", zlib.compress(bytes([0, red, 40, 50, 192])))
    return b"\x89PNG\r\n\x1a\n" + header + data + chunk(b"IEND", b"")


def encode(value):
    return json.dumps(value).encode()


class SlotMatrix(unittest.TestCase):
    def setUp(self):
        self.files, self.decoded, self.rights = {}, {}, {}

    def review(self, name, red, scene=False):
        png = pixel(red)
        digest = sha256(png).hexdigest()
        self.decoded[digest] = (1, 1)
        filename = ("bg-" if scene else "sprite-") + digest + ".png"
        files = self.files[name] = {filename: png}
        image = dict(png_sha256=digest, png_bytes=len(png))
        info = dict(source="era", revision=digest, dependencies={"sheet": digest})
        if scene:
            entries = {"rain": dict(info, **image, crop=None, size=[1, 1])}
            raw = encode(dict(observation="bridge", scenes={"rain": filename}))
            files["background-map.json"] = raw
            files["provenance.json"] = encode(dict(
                format="eratw-local-backdrops-experimental-1", observation="bridge",
                profile_sha256=sha256(raw).hexdigest(), scenes=entries))
        else:
            frames = [dict(image, file=filename, rect=[0, 0, 1, 1], asset={"size": [1, 1]},
                           offset=[-2, 0], destination_size=[1, 1], frame=i, duration_ms=80,
                           outside_atlas=False, bounds="strict") for i in range(2)]
            entries = {role: dict(info, entry=i, animated=True, frames=frames)
                       for i, role in enumerate(("coat", "smile"))}
            files["sprites.json"] = encode(dict(format="eratw-local-sprites-experimental-1",
                                               sprites=entries, redistribution_authorized=False))
        layers = tuple((role, role, fingerprint(entry)) for role, entry in entries.items())
        for _, _, pin in layers:
            self.rights[name, "era", pin] = "cleared"
        return SetReview(name, "era", "ink", "fixture", "left / contain", layers)

    def test_one_missing_variant_swaps_whole_set_then_recovers(self):
        a, b = self.review("A", 10), self.review("B", 20)
        person = Target("left", "coat/smile", "ink", ("coat", "smile"), a, (b,), None)
        sky = Target("outside", "rain", "ink", ("rain",), self.review("sky", 30, True), (), None, "bridge")
        targets = (person, sky)
        before = evaluate(targets, self.files, self.decoded, self.rights)
        self.assertEqual(before["preferred_passed"], 2)
        original = self.files["A"]["sprites.json"]
        partial = json.loads(original)
        del partial["sprites"]["smile"]
        self.files["A"]["sprites.json"] = encode(partial)
        report = evaluate(targets, self.files, self.decoded, self.rights)
        self.assertEqual((report["preferred_passed"], report["targets"]), (1, 2))
        row, other = report["rows"]
        self.assertEqual(row["attempts"][0]["errors"], ["smile:resource"])
        self.assertEqual((row["tier"], row["layers"]), ("alternative", b.layers))
        self.assertEqual(other, before["rows"][1])
        self.files["A"]["sprites.json"] = original
        self.assertEqual(evaluate(targets, self.files, self.decoded, self.rights), before)

    def test_strict_failures_rights_and_text(self):
        a, b, c = self.review("A", 1), self.review("B", 2), self.review("C", 3)
        target = Target("left", "coat/smile", "ink", ("coat", "smile"), a, (b,), c)
        manifest = json.loads(self.files["A"]["sprites.json"])
        manifest["sprites"]["smile"]["frames"][1]["rect"][0] = 1
        self.files["A"]["sprites.json"] = encode(manifest)
        self.files["B"][f"sprite-{sha256(pixel(2)).hexdigest()}.png"] = b"truncated"
        row = evaluate([target], self.files, self.decoded, self.rights)["rows"][0]
        self.assertEqual(row["tier"], "default")
        self.assertIn("smile:bounds:1", row["attempts"][0]["errors"])
        self.assertIn("smile:revision", row["attempts"][0]["errors"])
        self.assertIn("coat:image:0", row["attempts"][1]["errors"])
        self.rights["C", "era", c.layers[0][2]] = "local-only"
        report = evaluate([target], self.files, self.decoded, self.rights)
        self.assertEqual((report["tiers"], report["targets"]), ({"text": 1}, 1))
        self.assertEqual(report["rows"][0]["layers"], ())
        local = evaluate([target], self.files, self.decoded, self.rights, private=True)
        self.assertEqual(local["tiers"], {"default": 1})
        self.assertFalse(local["redistribution_authorized"])
        self.assertEqual(evaluate([target], self.files, self.decoded, {}, private=True)["tiers"], {"text": 1})
        wrong = replace(target, default=replace(c, style="chalk"))
        self.assertEqual(evaluate([wrong], self.files, self.decoded, self.rights, private=True)["tiers"], {"text": 1})

    def test_audit_keeps_optional_and_padded_failures(self):
        digest = sha256(b"fixture").hexdigest()
        inventory = {"era": (digest, 4)}
        counts = dict(tables_total=1, tables_parsed=1, definitions=4, strict_decoded_definitions=1, strict_failures=3,
                      failure_resource=1, failure_bounds=1, failure_image=1, explicit_pad_decoded=1)
        failures = [dict(source="era", descriptor_sha256=digest, entry=i, code=code, optional=i == 0)
                    for i, code in enumerate(("resource", "bounds", "image"))]
        audit = dict(input_sha256={"era": digest}, input_archives_unchanged=True,
                     sources={"era": counts}, failures=failures)
        row = strict_matrix(inventory, audit)["era"]
        self.assertEqual((row["strict_passed"], row["total"]), (1, 4))
        self.assertEqual([f["action"] for f in row["failures"]],
                         ["resolve-reference", "review-rect-no-implicit-padding", "quarantine-image"])
        with self.assertRaises(ValueError):
            strict_matrix(inventory, dict(audit, failures=failures[1:]))
