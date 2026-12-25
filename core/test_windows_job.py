# TIMESTAMP START 2026-12-24T16:56:29-05:00 | REVISION R000107
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
import windows_job as win


class PortableTests(unittest.TestCase):
    def test_fixed_minimal_environment(self):
        block = win.fixture_environment(r"C:\temp", r"C:\Windows")
        self.assertEqual(block, "SystemRoot=C:\\Windows\0TEMP=C:\\temp\0TMP=C:\\temp\0\0")
        with self.assertRaises(ValueError):
            win.fixture_environment("bad\0key", "root")
    def test_disabled_and_no_unknown_fixture(self):
        self.assertFalse(win.NATIVE_DISPATCH_ENABLED)
        with self.assertRaises(ValueError):
            win._fixture(".", "arbitrary")
    @unittest.skipIf(win._supported(), "non-Windows refusal only")
    def test_non_windows_fails_closed(self):
        with self.assertRaisesRegex(RuntimeError, "no dispatch"):
            win._fixture(".")


@unittest.skipUnless(win._supported(), "REQUIRES NATIVE WINDOWS x64; not a pass")
class NativeWindowsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.addCleanup(self.temp.cleanup)

    def ready(self):
        end = time.monotonic() + 5
        while not (self.root / "ready").exists():
            if time.monotonic() >= end:
                self.fail("fixture did not reach grandchild")
            time.sleep(.025)

    def test_positive_control(self):
        job = win._fixture(self.root)
        try:
            self.ready()
            job.await_empty(12)
            self.assertEqual(job.exit_code(), 0)
            self.assertEqual((self.root / "late").read_text(), "late")
        finally:
            job.close()

    def test_stop_both_generations(self):
        job = win._fixture(self.root)
        try:
            self.ready()
            self.assertGreaterEqual(job.active(), 2)
        finally:
            job.close()
        time.sleep(6.2)
        self.assertFalse((self.root / "late").exists())

    def test_membership_refusal_never_resumes(self):
        with self.assertRaisesRegex(RuntimeError, "membership not verified"):
            win._fixture(self.root, inject_failure=True)
        self.assertFalse((self.root / "ready").exists())

    def test_breakaway_denied(self):
        job = win._fixture(self.root, "breakaway")
        try:
            job.await_empty(5)
            self.assertEqual(job.exit_code(), 0)
            self.assertEqual((self.root / "breakaway").read_text(), "5")
        finally:
            job.close()

    def test_supervisor_crash_closes_last_job_handle(self):
        proc = subprocess.Popen([sys.executable, "-I", "-S", str(Path(win.__file__).resolve()),
                                 "--crash-fixture", str(self.root)], close_fds=True)
        try:
            self.ready()
            proc.kill()
            proc.wait(timeout=5)
            time.sleep(6.2)
            self.assertFalse((self.root / "late").exists())
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
# TIMESTAMP END 2026-12-24T16:56:29-05:00 | REVISION R000107
