"""Independent validation of package identity and portable checkout names."""
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("package_verifier", ROOT / "verify_package.py")
verifier = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verifier)

class PackageIdentityTests(unittest.TestCase):
    def test_checkout_name_not_plugin_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "downloaded-source-release"
            shutil.copytree(ROOT, root, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            result = verifier.verify(root)
            self.assertEqual(result["plugin"], verifier.EXPECTED_PLUGIN_NAME)
            self.assertFalse(result["native_dispatch_enabled"])

    def test_wrong_manifest_identity_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "different-checked-out-folder"
            root.mkdir()
            data = json.loads((ROOT / "plugin.json").read_text(encoding="utf-8"))
            data["name"] = "wrong-plugin"
            (root / "plugin.json").write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Invalid plugin identity"):
                verifier.verify(root)

if __name__ == "__main__":
    unittest.main()
