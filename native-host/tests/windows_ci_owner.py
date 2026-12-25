# TIMESTAMP START 2026-12-24T18:04:37-05:00 | REVISION R000115
"""Run Windows-only host fixtures under the current user's object owner SID.

The CI runner may default new objects to the Administrators group. This
normalizes only the disposable test process's default owner, never the
production application's ACL checks, existing files, accounts or privileges.
"""
import os
from pathlib import Path
import sys
import tempfile
import unittest


def main():
    if os.name != "nt":
        raise SystemExit("Windows CI fixture only")
    import win32api
    import win32security as sec
    tests = Path(__file__).resolve().parent
    sys.path.insert(0, str(tests.parent / "server"))
    sys.path.insert(0, str(tests.parent / "receiver"))
    import host
    import permissions_local as perm
    token = sec.OpenProcessToken(win32api.GetCurrentProcess(), 0x0008 | 0x0080)
    user = sec.GetTokenInformation(token, sec.TokenUser)[0]
    original = sec.GetTokenInformation(token, sec.TokenOwner)
    same = sec.ConvertSidToStringSid(original) == sec.ConvertSidToStringSid(user)
    print("Default object owner is current user:", same, flush=True)
    changed = False
    try:
        # TIMESTAMP START 2026-12-24T18:09:56-05:00 | REVISION R000116
        if not same:
            with tempfile.TemporaryDirectory() as wrong_root:
                wrong = Path(wrong_root) / "wrong-owner"
                wrong.mkdir(mode=0o700)
                d = sec.GetNamedSecurityInfo(str(wrong), sec.SE_FILE_OBJECT,
                            sec.OWNER_SECURITY_INFORMATION | sec.DACL_SECURITY_INFORMATION)
                assert sec.ConvertSidToStringSid(d.GetSecurityDescriptorOwner()) != sec.ConvertSidToStringSid(user)
                assert not host.protected(wrong, wrong.lstat()), "Foreign owner accepted"
                print("Wrong-owner refusal: pass", flush=True)
            sec.SetTokenInformation(token, sec.TokenOwner, user)
        # TIMESTAMP END 2026-12-24T18:09:56-05:00 | REVISION R000116
            changed = True
        assert sec.ConvertSidToStringSid(sec.GetTokenInformation(token, sec.TokenOwner)) == sec.ConvertSidToStringSid(user)
        with tempfile.TemporaryDirectory() as temp:
            probe = Path(temp) / "owner-only"
            probe.mkdir(mode=0o700)
            desc = sec.GetNamedSecurityInfo(str(probe), sec.SE_FILE_OBJECT,
                        sec.OWNER_SECURITY_INFORMATION | sec.DACL_SECURITY_INFORMATION)
            owner_matches = sec.ConvertSidToStringSid(desc.GetSecurityDescriptorOwner()) == sec.ConvertSidToStringSid(user)
            # TIMESTAMP START 2026-12-24T18:09:56-05:00 | REVISION R000116
            acl = desc.GetSecurityDescriptorDacl()
            ace_sids={sec.ConvertSidToStringSid(acl.GetAce(i)[-1]) for i in range(acl.GetAceCount())}
            print("Directory has OWNER RIGHTS:", "S-1-3-4" in ace_sids, flush=True)
            assert "S-1-3-4" in ace_sids, "Expected Python 0700 owner-rights descriptor absent"
            # TIMESTAMP END 2026-12-24T18:09:56-05:00 | REVISION R000116
            print("New directory owner is current user:", owner_matches, flush=True)
            print("Strict host protected check:", host.protected(probe, probe.lstat()), flush=True)
            assert owner_matches and perm.private_dir(probe) == probe
            # TIMESTAMP START 2026-12-24T18:09:56-05:00 | REVISION R000116
            sample=probe/"private.txt"
            perm.new_file(sample,b"synthetic")
            assert perm.read_file(sample,32)==b"synthetic"
            link=Path(temp)/"linked-dir"
            try:
                link.symlink_to(probe,target_is_directory=True)
            except OSError:
                print("Reparse negative unavailable in this runner",flush=True)
            else:
                try:
                    assert not host.protected(link,link.lstat()), "Reparse accepted"
                except OSError:
                    pass
                finally:
                    link.unlink()
            # TIMESTAMP END 2026-12-24T18:09:56-05:00 | REVISION R000116
            # Detect and reject an unsafe DACL rather than relaxing production checks.
            acl = sec.ACL()
            acl.AddAccessAllowedAce(sec.ACL_REVISION, 0x1F01FF, user)
            # TIMESTAMP START 2026-12-24T18:09:56-05:00 | REVISION R000116
            acl.AddAccessAllowedAce(sec.ACL_REVISION, 0x1F01FF, sec.ConvertStringSidToSid("S-1-3-4"))
            # TIMESTAMP END 2026-12-24T18:09:56-05:00 | REVISION R000116
            acl.AddAccessAllowedAce(sec.ACL_REVISION, 0x00120089, sec.ConvertStringSidToSid("S-1-1-0"))
            sec.SetNamedSecurityInfo(str(probe), sec.SE_FILE_OBJECT,
                sec.DACL_SECURITY_INFORMATION | sec.PROTECTED_DACL_SECURITY_INFORMATION,
                None, None, acl, None)
            assert not host.protected(probe, probe.lstat()), "World-readable directory accepted"
            try:
                perm.private_dir(probe)
            except perm.UserError:
                pass
            else:
                raise AssertionError("Unsafe fixture directory accepted")
        loader = unittest.TestLoader()
        # TIMESTAMP START 2026-12-24T18:26:34-05:00 | REVISION R000121
        if sys.argv[1:] == ["--installed-only"]:
            if not os.environ.get("HLJ_TEST_HERMES_ROOT"):
                raise SystemExit("Pinned installed-agent test requires the isolated dependency.")
            sys.path.insert(0, str(tests))
            # TIMESTAMP START 2026-12-24T20:25:39-05:00 | REVISION R000147
            suite=unittest.TestSuite(loader.loadTestsFromNames([
                "test_portable.Portable.test_installed_agent_foreground",
                "test_windows_named_pipe_fixture.WindowsBoundPipeFixture.test_official_one_permit_replay",
                "test_windows_named_pipe_fixture.WindowsBoundPipeFixture.test_official_pre_permit_stop_zero_requests",
                # TIMESTAMP START 2026-12-24T21:26:31-05:00 | REVISION R000156
                "test_windows_named_pipe_fixture.WindowsBoundPipeFixture.test_official_503_no_retry",
                "test_windows_named_pipe_fixture.WindowsBoundPipeFixture.test_managed_windows_once",
                "test_windows_named_pipe_fixture.WindowsBoundPipeFixture.test_managed_windows_stop",
                "test_windows_named_pipe_fixture.WindowsBoundPipeFixture.test_managed_windows_drift_zero_calls",
                "test_windows_named_pipe_fixture.WindowsBoundPipeFixture.test_managed_windows_503"]))
                # TIMESTAMP END 2026-12-24T21:26:31-05:00 | REVISION R000156
            # TIMESTAMP END 2026-12-24T20:25:39-05:00 | REVISION R000147
        elif not sys.argv[1:]:
            # TIMESTAMP START 2026-12-24T19:48:12-05:00 | REVISION R000140
            suite = unittest.TestSuite(loader.discover(str(tests), pattern=pattern)
                         for pattern in ("test_portable.py", "test_worker.py", "test_private.py",
                                         "test_windows_socket_fixture.py",
                                         # TIMESTAMP START 2026-12-24T19:53:51-05:00 | REVISION R000141
                                         # TIMESTAMP START 2026-12-24T21:51:18-05:00 | REVISION R000160
                                         "test_windows_named_pipe_fixture.py","test_managed_tick.py"))
                                         # TIMESTAMP END 2026-12-24T21:51:18-05:00 | REVISION R000160
            # TIMESTAMP END 2026-12-24T19:53:51-05:00 | REVISION R000141
            # TIMESTAMP END 2026-12-24T19:48:12-05:00 | REVISION R000140
        else:
            raise SystemExit("Unknown fixture argument")
        # TIMESTAMP END 2026-12-24T18:26:34-05:00 | REVISION R000121
        return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1
    finally:
        if changed:
            sec.SetTokenInformation(token, sec.TokenOwner, original)
        token.Close()


if __name__ == "__main__":
    raise SystemExit(main())
# TIMESTAMP END 2026-12-24T18:04:37-05:00 | REVISION R000115
