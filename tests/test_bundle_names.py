"""Original ZIP names must be checked before platform-dependent normalization."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from tools.authoring.document import AuthoringError
from tools.content.source import Bundle


class BundleNameTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "game.zip"

    def write(self, member):
        with zipfile.ZipFile(self.path, "w") as archive:
            # Set after construction: Windows normalizes in ZipInfo.__init__.
            info = zipfile.ZipInfo("raw")
            info.filename = member
            archive.writestr(info, "@A\n")
            archive.writestr("CSV/Train.csv", "300,Talk\n")

    def test_raw_names_cannot_be_sanitized_into_accepted_paths(self):
        for member in ("ERB\\a.erb", "ERB/a.erb\x00hidden"):
            with self.subTest(member=member):
                self.write(member)
                with zipfile.ZipFile(self.path) as archive:
                    self.assertEqual(member, archive.infolist()[0].orig_filename)
                with self.assertRaises(AuthoringError):
                    Bundle(self.path)

    def test_normalized_library_view_does_not_hide_original_name(self):
        self.write("ERB/a.erb")
        original = zipfile.ZipFile.infolist

        def normalized_view(archive):
            rows = original(archive)
            rows[0].orig_filename = "ERB\\a.erb"
            self.assertEqual("ERB/a.erb", rows[0].filename)
            return rows

        # Exercise the same library boundary on case-sensitive CI hosts.
        with patch.object(zipfile.ZipFile, "infolist", normalized_view):
            with self.assertRaises(AuthoringError):
                Bundle(self.path)

    def test_canonical_unicode_member_is_read_without_renaming(self):
        self.write("ERB/早安.erb")
        with Bundle(self.path) as bundle:
            self.assertIn("ERB/早安.erb", bundle.names)
            self.assertEqual(b"@A\n", bundle.read("ERB/早安.erb"))
