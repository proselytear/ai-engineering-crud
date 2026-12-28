from pathlib import Path
import tempfile
import unittest

import artifact


class Artifact(unittest.TestCase):
    def test_digest_and_commit_must_both_match(self):
        with tempfile.TemporaryDirectory() as work:
            jar = Path(work) / "notes.jar"
            jar.write_bytes(b"version B")
            receipt = artifact.describe("b" * 40, jar)
            artifact.compare(receipt, artifact.describe("b" * 40, jar))
            with self.assertRaisesRegex(ValueError, "commit"):
                artifact.compare(receipt, artifact.describe("a" * 40, jar))
            jar.write_bytes(b"version A")
            with self.assertRaisesRegex(ValueError, "sha256"):
                artifact.compare(receipt, artifact.describe("b" * 40, jar))
