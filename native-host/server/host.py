# TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
"""Host-specific file safety, private locks and minimal runtime environment."""
import contextlib
import os
from pathlib import Path
import stat
import sys

WIN = os.name == "nt"
if WIN:
    import msvcrt
else:
    import fcntl

def environment(home, temp=None, desktop=False):
    env = {"HOME":str(home),"LANG":"en_US.UTF-8","PYTHONIOENCODING":"utf-8",
           "PATH":"/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin"}
    if WIN:
        root = os.environ["SystemRoot"]
        env.update(SystemRoot=root, WINDIR=root, USERPROFILE=str(home),
                   PATH=os.pathsep.join([str(Path(root)/"System32"),root]),
                   APPDATA=str(Path(home)/"AppData/Roaming"),LOCALAPPDATA=str(Path(home)/"AppData/Local"))
    if temp:
        env.update(TMPDIR=str(temp),TEMP=str(temp),TMP=str(temp))
    if desktop:
        for key in ("DISPLAY","WAYLAND_DISPLAY","XAUTHORITY","XDG_RUNTIME_DIR","DBUS_SESSION_BUS_ADDRESS"):
            if key in os.environ:
                env[key]=os.environ[key]
    return env

# TIMESTAMP START 2026-12-24T18:19:38-05:00 | REVISION R000119
def ssh_environment(home):
    # Win32 OpenSSH initializes its system configuration using ProgramData.
    # Do not pass it (or any other additional environment) to model workers.
    env=environment(home)
    if WIN:
        path=Path(os.environ["PROGRAMDATA"])
        no_reparse(path)
        if not path.is_dir():
            raise OSError("Windows ProgramData is unavailable.")
        env["ProgramData"]=str(path)
    return env
# TIMESTAMP END 2026-12-24T18:19:38-05:00 | REVISION R000119

def check_windows():
    if WIN:
        if sys.version_info < (3,13):
            raise OSError("Install Python 3.13 or newer for protected Windows storage.")
        try:
            import win32security, win32file, win32api
        except ImportError:
            raise OSError("Install pywin32 for this Windows Python to check account permissions.")

def no_reparse(path):
    if not WIN:
        return
    if not path.is_absolute() or not path.drive or path.drive.startswith("\\\\") or ":" in str(path)[2:]:
        raise OSError("Use a local Windows drive.")
    import ctypes
    if ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) != 3:
        raise OSError("Choose a fixed local drive.")
    for part in (path,*path.parents):
        try:
            if part.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise OSError("Links, junctions and cloud placeholders are not accepted.")
        except FileNotFoundError:
            continue

# TIMESTAMP START 2026-12-24T18:09:56-05:00 | REVISION R000116
def protected(path, info, fd=None):
    if not WIN:
        return info.st_uid==os.getuid() and not info.st_mode & 0o077
    check_windows()
    no_reparse(path)
    import win32security as sec, win32api, win32file as wf
    owned_handle = None
    token = None
    try:
        if fd is None:
            # READ_CONTROL + FILE_READ_ATTRIBUTES, no delete sharing; do not
            # follow the final reparse point. BACKUP_SEMANTICS permits directories.
            owned_handle=wf.CreateFile(str(path),0x00020080,3,None,3,
                                       0x02000000|0x00200000,None)
            handle=owned_handle
        else:
            handle=msvcrt.get_osfhandle(fd)
        actual=wf.GetFileInformationByHandle(handle)
        attributes=actual[0]
        if attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            return False
        if bool(attributes & stat.FILE_ATTRIBUTE_DIRECTORY)!=stat.S_ISDIR(info.st_mode):
            return False
        if stat.S_ISREG(info.st_mode) and actual[7]!=1:
            return False
        token=sec.OpenProcessToken(win32api.GetCurrentProcess(),8)
        user=sec.GetTokenInformation(token,sec.TokenUser)[0]
        user_sid=sec.ConvertSidToStringSid(user)
        desc=sec.GetSecurityInfo(handle,sec.SE_FILE_OBJECT,
                                 sec.OWNER_SECURITY_INFORMATION|sec.DACL_SECURITY_INFORMATION)
        acl=desc.GetSecurityDescriptorDacl()
        if acl is None or sec.ConvertSidToStringSid(desc.GetSecurityDescriptorOwner())!=user_sid:
            return False
        # Python's Windows mkdir(0700) uses OWNER RIGHTS (S-1-3-4).
        # Microsoft defines it as the current object owner; only allow it
        # after the exact handle's owner has been matched to this token user.
        # It is not Everyone, Users, Creator Group, or Authenticated Users.
        safe={user_sid,"S-1-5-18","S-1-5-32-544","S-1-3-4"}
        for i in range(acl.GetAceCount()):
            ace=acl.GetAce(i)
            kind,flags=ace[0]
            if kind==sec.ACCESS_DENIED_ACE_TYPE or flags & 8:
                continue
            if kind!=sec.ACCESS_ALLOWED_ACE_TYPE or sec.ConvertSidToStringSid(ace[-1]) not in safe:
                return False
        return True
    except Exception:
        return False
    finally:
        if token is not None:token.Close()
        if owned_handle is not None:owned_handle.Close()
# TIMESTAMP END 2026-12-24T18:09:56-05:00 | REVISION R000116

def open_input(path):
    if not WIN:
        return os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    check_windows()
    no_reparse(path)
    import win32file as wf
    try:
        handle=wf.CreateFile(str(path),0x80000000,1,None,3,0x00200000,None)
        if wf.GetFileInformationByHandle(handle)[0] & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise OSError("Linked input rejected.")
        return msvcrt.open_osfhandle(handle.Detach(),os.O_RDONLY|os.O_BINARY)
    except Exception as exc:
        raise OSError("Cannot open local file safely.") from exc

@contextlib.contextmanager
def file_lock(path,wait=True):
    no_reparse(path)
    fd=os.open(path,os.O_RDWR|os.O_CREAT|getattr(os,"O_NOFOLLOW",0)|getattr(os,"O_BINARY",0),0o600)
    try:
        info=os.fstat(fd)
        # TIMESTAMP START 2026-12-24T18:09:56-05:00 | REVISION R000116
        if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or not protected(path,info,fd=fd):
        # TIMESTAMP END 2026-12-24T18:09:56-05:00 | REVISION R000116
            raise OSError("A private lock file is required.")
        try:
            if WIN:
                msvcrt.locking(fd,msvcrt.LK_LOCK if wait else msvcrt.LK_NBLCK,1)
            else:
                fcntl.flock(fd,fcntl.LOCK_EX|(0 if wait else fcntl.LOCK_NB))
        except OSError as exc:
            if not wait:
                raise BlockingIOError("Worker lease unavailable.") from exc
            raise
        yield
    finally:
        os.close(fd)

@contextlib.contextmanager
def state_lock(path):
    if WIN:
        with file_lock(path/"settings.lock"):
            yield
        return
    fd=os.open(path,os.O_DIRECTORY|os.O_NOFOLLOW|os.O_RDONLY)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)

# TIMESTAMP START 2026-12-24T18:13:19-05:00 | REVISION R000117
def secure_new_ssh_key(path):
    """Narrow a just-generated dedicated Windows identity to its actual owner.

    OpenSSH rejects even an owner-rights ACE on some Windows releases. This
    changes only the DACL of a newly generated key; never an existing pairing.
    """
    if not WIN:return
    check_windows()
    no_reparse(path)
    import win32security as sec, win32api, win32file as wf
    handle=None
    token=None
    try:
        # Existing regular file, READ_CONTROL + WRITE_DAC + READ_ATTRIBUTES.
        # No share access while the exact fresh key is validated and tightened.
        handle=wf.CreateFile(str(path),0x00060080,0,None,3,0x00200000,None)
        actual=wf.GetFileInformationByHandle(handle)
        if actual[0] & (stat.FILE_ATTRIBUTE_REPARSE_POINT|stat.FILE_ATTRIBUTE_DIRECTORY) or actual[7]!=1:
            raise OSError("A fresh regular dedicated key is required.")
        token=sec.OpenProcessToken(win32api.GetCurrentProcess(),8)
        user=sec.GetTokenInformation(token,sec.TokenUser)[0]
        sid=sec.ConvertSidToStringSid(user)
        desc=sec.GetSecurityInfo(handle,sec.SE_FILE_OBJECT,
                                 sec.OWNER_SECURITY_INFORMATION|sec.DACL_SECURITY_INFORMATION)
        acl=desc.GetSecurityDescriptorDacl()
        if acl is None or sec.ConvertSidToStringSid(desc.GetSecurityDescriptorOwner())!=sid:
            raise OSError("The new dedicated key must be owned by this user.")
        safe={sid,"S-1-5-18","S-1-5-32-544","S-1-3-4"}
        for i in range(acl.GetAceCount()):
            ace=acl.GetAce(i)
            kind,flags=ace[0]
            if kind==sec.ACCESS_DENIED_ACE_TYPE or flags & 8:continue
            if kind!=sec.ACCESS_ALLOWED_ACE_TYPE or sec.ConvertSidToStringSid(ace[-1]) not in safe:
                raise OSError("The new dedicated key has unexpected access.")
        restricted=sec.ACL()
        restricted.AddAccessAllowedAce(sec.ACL_REVISION,0x1F01FF,user)
        sec.SetSecurityInfo(handle,sec.SE_FILE_OBJECT,
            sec.DACL_SECURITY_INFORMATION|sec.PROTECTED_DACL_SECURITY_INFORMATION,
            None,None,restricted,None)
        verified=sec.GetSecurityInfo(handle,sec.SE_FILE_OBJECT,
                                    sec.OWNER_SECURITY_INFORMATION|sec.DACL_SECURITY_INFORMATION)
        after=verified.GetSecurityDescriptorDacl()
        if (sec.ConvertSidToStringSid(verified.GetSecurityDescriptorOwner())!=sid
            or not verified.GetSecurityDescriptorControl()[0] & sec.SE_DACL_PROTECTED
            or after is None or after.GetAceCount()!=1):
            raise OSError("Dedicated key protection could not be verified.")
        ace=after.GetAce(0)
        if ace[0]!=(sec.ACCESS_ALLOWED_ACE_TYPE,0) or sec.ConvertSidToStringSid(ace[-1])!=sid:
            raise OSError("Unexpected dedicated key permission.")
    except Exception as exc:
        raise OSError("Unable to secure the new dedicated job key; reconnect with a new entry.") from exc
    finally:
        if token is not None:token.Close()
        if handle is not None:handle.Close()
# TIMESTAMP END 2026-12-24T18:13:19-05:00 | REVISION R000117

def ssh_binary(name):
    return (str(Path(os.environ["SystemRoot"])/"System32"/"OpenSSH"/(name+".exe"))
            if WIN else "/usr/bin/"+name)
# TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
