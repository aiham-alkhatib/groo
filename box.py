r"""The box: a skill's program run in a Windows AppContainer, with a room of its own.

A program from a source nobody vetted runs one of two ways, and the user picks --
in the box (this file, no question asked inside it) or open on the machine (a notice, their responsibility).
Three tiers: 1) the box with no network -- the default, 2) the box with the network -- for a skill whose
programs talk to the internet, no consent asked, 3) open on the machine -- only after the notice.

WHAT THE BOX IS (measured with a real Hermes skill):
  * An AppContainer process: it sees only what was granted to its profile or to every app container.
    Outside files: denied on read and on write. The panel's port on 127.0.0.1: refused. The internet:
    refused unless tier 2 hands it the `internetClient` capability.
  * Its Python is a copy of the installed runtime with no site-packages, so no package of the user's
    rides in. Tier 2's packages are wheels unpacked into a per-skill folder -- installing a wheel runs
    no code of the package.
  * No environment of the panel's: HOME, TEMP and APPDATA all point at the room.
  * A kill-on-close job, at most 8 processes, a time limit, a limit on what it prints.

ONE ROOM PER (MINION, SKILL), AND ONE PROFILE PER ROOM. A skill that keeps data (flashcards) keeps it
in its room between calls, so the room lives on. Two rooms never share a profile: the grant that opens
room A is on A's profile alone, so a program in room B cannot read A even knowing its path.

WHAT IS SHARED, READ-ONLY: the runtime and the per-skill package folders are granted read-and-run to
ALL APPLICATION PACKAGES (S-1-15-2-1) once. They hold the standard library and public package code --
nothing of anybody's -- and no box can change them.

WHY IT IMPORTS NOTHING OF THE PANEL'S: the broker imports this, and what the broker imports is part of
what the lock trusts. Where things live is handed in by the caller, from the policy the panel wrote.

HONEST LIMITS: Windows only. An AppContainer is a real boundary but not a virtual machine; a kernel
bug is not something this file can close. Tier 2's network is all or nothing -- no list of hosts.
The ctypes runner below is the one measured in the spike (appcontainer_runtime.py), moved with its
checks intact; what changed is the profile namespace and the room around it.
"""
from __future__ import annotations

import ctypes as c
import hashlib
import json
import msvcrt
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from ctypes import wintypes as w
from pathlib import Path

#: Every profile this program makes starts with this, and nothing else is ever opened or deleted.
NAMESPACE = "MinionVoice.Box."
#: ALL APPLICATION PACKAGES: what the shared, read-only runtime and packages are granted to.
ALL_APP_PACKAGES = "*S-1-15-2-1"
#: The folders inside a room the panel owns; a program's own files are everything else.
SCRIPTS, INBOX = "skill", "in"
MOST_SECONDS, MOST_OUTPUT = 60, 1_048_576
#: Bump when the runtime's layout or boot.py changes, so an old runtime is rebuilt, not trusted.
RUNTIME_LAYOUT = "1"
#: Bump when how a packages folder is built or granted changes: "3" = granted onto every file and
#: folder explicitly (/T without inheritance flags), as well as by inheritance.
PACKAGES_LAYOUT = "3"

#: Runs first in the box: the program's own folder on the path (its sibling modules), the skill's
#: packages if it has any, then the program as __main__ with its own argv. `-I` keeps the script's
#: folder off sys.path and ignores every PYTHON* variable, so this file decides the path alone.
BOOT = """import os, runpy, sys
site, program = sys.argv[1], sys.argv[2]
sys.argv = [program, *sys.argv[3:]]
sys.path[:0] = [os.path.dirname(program)] + ([site] if site != '-' else [])
runpy.run_path(program, run_name='__main__')
"""

# ---------------------------------------------------------------- the AppContainer runner (measured)

K = c.WinDLL("kernel32", use_last_error=True)
U = c.WinDLL("userenv", use_last_error=True)
A = c.WinDLL("advapi32", use_last_error=True)
try:
    S = c.WinDLL("api-ms-win-security-base-l1-2-0", use_last_error=True)  # capability SIDs live here
except OSError:
    S = c.WinDLL("kernelbase", use_last_error=True)
P = c.c_void_p


class SI(c.Structure):
    _fields_ = [("cb", w.DWORD), ("reserved", w.LPWSTR), ("desktop", w.LPWSTR), ("title", w.LPWSTR),
                ("x", w.DWORD), ("y", w.DWORD), ("xs", w.DWORD), ("ys", w.DWORD), ("xc", w.DWORD),
                ("yc", w.DWORD), ("fill", w.DWORD), ("flags", w.DWORD), ("show", w.WORD), ("cbres", w.WORD),
                ("res2", P), ("stdin", w.HANDLE), ("stdout", w.HANDLE), ("stderr", w.HANDLE)]


class SX(c.Structure):
    _fields_ = [("si", SI), ("attrs", P)]


class PI(c.Structure):
    _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]


class SC(c.Structure):
    _fields_ = [("sid", P), ("capabilities", P), ("count", w.DWORD), ("reserved", w.DWORD)]


class SA(c.Structure):
    _fields_ = [("sid", P), ("attributes", w.DWORD)]


class BASIC(c.Structure):
    _fields_ = [("process_time", c.c_int64), ("job_time", c.c_int64), ("flags", w.DWORD),
                ("min_ws", c.c_size_t), ("max_ws", c.c_size_t), ("active", w.DWORD),
                ("affinity", c.c_size_t), ("priority", w.DWORD), ("scheduling", w.DWORD)]


class IO(c.Structure):
    _fields_ = [(n, c.c_uint64) for n in ("read_ops", "write_ops", "other_ops", "read_bytes",
                                         "write_bytes", "other_bytes")]


class EXT(c.Structure):
    _fields_ = [("basic", BASIC), ("io", IO), ("proc_mem", c.c_size_t), ("job_mem", c.c_size_t),
                ("peak_proc", c.c_size_t), ("peak_job", c.c_size_t)]


U.CreateAppContainerProfile.argtypes = [w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, P, w.DWORD, c.POINTER(P)]
U.CreateAppContainerProfile.restype = c.c_long
U.DeriveAppContainerSidFromAppContainerName.argtypes = [w.LPCWSTR, c.POINTER(P)]
U.DeriveAppContainerSidFromAppContainerName.restype = c.c_long
U.DeleteAppContainerProfile.argtypes = [w.LPCWSTR]
U.DeleteAppContainerProfile.restype = c.c_long
S.DeriveCapabilitySidsFromName.argtypes = [w.LPCWSTR, c.POINTER(c.POINTER(P)), c.POINTER(w.DWORD),
                                           c.POINTER(c.POINTER(P)), c.POINTER(w.DWORD)]
S.DeriveCapabilitySidsFromName.restype = w.BOOL
A.GetLengthSid.argtypes = [P]
A.GetLengthSid.restype = w.DWORD
A.IsValidSid.argtypes = [P]
A.IsValidSid.restype = w.BOOL
A.ConvertSidToStringSidW.argtypes = [P, c.POINTER(w.LPWSTR)]
A.FreeSid.argtypes = [P]
A.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, c.POINTER(w.HANDLE)]
A.GetTokenInformation.argtypes = [w.HANDLE, c.c_int, P, w.DWORD, c.POINTER(w.DWORD)]
K.LocalFree.argtypes = [P]
K.InitializeProcThreadAttributeList.argtypes = [P, w.DWORD, w.DWORD, c.POINTER(c.c_size_t)]
K.UpdateProcThreadAttribute.argtypes = [P, w.DWORD, c.c_size_t, P, c.c_size_t, P, P]
K.DeleteProcThreadAttributeList.argtypes = [P]
K.CreateProcessW.argtypes = [w.LPCWSTR, w.LPWSTR, P, P, w.BOOL, w.DWORD, P, w.LPCWSTR, c.POINTER(SX),
                             c.POINTER(PI)]
K.CreateJobObjectW.argtypes = [P, w.LPCWSTR]
K.CreateJobObjectW.restype = w.HANDLE
K.SetInformationJobObject.argtypes = [w.HANDLE, c.c_int, P, w.DWORD]
K.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
K.TerminateJobObject.argtypes = [w.HANDLE, w.UINT]
K.TerminateProcess.argtypes = [w.HANDLE, w.UINT]
K.ResumeThread.argtypes = [w.HANDLE]
K.ResumeThread.restype = w.DWORD
K.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
K.GetExitCodeProcess.argtypes = [w.HANDLE, c.POINTER(w.DWORD)]
K.CloseHandle.argtypes = [w.HANDLE]


def _check(ok):
    if not ok:
        raise c.WinError(c.get_last_error())


def capability_sids(names):
    """Copy OS-derived capability SIDs into buffers we own; the OS allocations are freed here."""
    owned = []
    for name in names:
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9]{0,63}", name):
            raise ValueError("unrecognized capability")
        groups, group_count = c.POINTER(P)(), w.DWORD()
        caps, cap_count = c.POINTER(P)(), w.DWORD()
        _check(S.DeriveCapabilitySidsFromName(name, c.byref(groups), c.byref(group_count),
                                              c.byref(caps), c.byref(cap_count)))
        try:
            if cap_count.value != 1 or not A.IsValidSid(caps[0]):
                raise ValueError(f"capability {name} did not derive to one SID")
            size = A.GetLengthSid(caps[0])
            buffer = c.create_string_buffer(size)
            c.memmove(buffer, caps[0], size)
            owned.append(buffer)
        finally:
            for array, count in ((groups, group_count), (caps, cap_count)):
                for index in range(count.value):
                    K.LocalFree(array[index])
                K.LocalFree(c.cast(array, P))
    return owned


def _sid_text(sid):
    value = w.LPWSTR()
    _check(A.ConvertSidToStringSidW(sid, c.byref(value)))
    try:
        return value.value
    finally:
        K.LocalFree(c.cast(value, P))


class Profile:
    """One room's identity. Only names in this program's namespace are ever made or opened."""

    def __init__(self, name: str):
        if not re.fullmatch(re.escape(NAMESPACE) + r"[0-9a-f]{24}", name):
            raise ValueError("not a box profile")
        self.name, self.sid = name, P()
        hr = U.CreateAppContainerProfile(name, name, "Minion skill box", None, 0, c.byref(self.sid))
        if hr & 0xFFFFFFFF == 0x800700B7:            # already exists: derive its SID instead
            hr = U.DeriveAppContainerSidFromAppContainerName(name, c.byref(self.sid))
        if hr < 0:
            raise OSError(f"AppContainer profile: {hr & 0xFFFFFFFF:08x}")

    def identity(self) -> str:
        return _sid_text(self.sid)

    def close(self) -> None:
        if self.sid:
            A.FreeSid(self.sid)
            self.sid = None


def delete_profile(name: str) -> None:
    """Remove one of our profiles from Windows. Anything outside the namespace is refused."""
    if not re.fullmatch(re.escape(NAMESPACE) + r"[0-9a-f]{24}", name):
        raise ValueError("not a box profile")
    U.DeleteAppContainerProfile(name)


def run_contained(profile, args, cwd, *, timeout=10, output_limit=MOST_OUTPUT, capabilities=()):
    """Start `args` in the profile's AppContainer, suspended, bound to a kill-on-close job; check the
    token really is an AppContainer before it runs a single instruction; collect its output."""
    if not profile.sid or not args or not Path(args[0]).is_absolute():
        raise ValueError("trusted profile/executable required")
    if not 0 < timeout <= MOST_SECONDS or not 0 < output_limit <= MOST_OUTPUT:
        raise ValueError("invalid bounds")
    if any(not isinstance(v, str) or any(ch in v for ch in ("\x00", "\r", "\n")) for v in args):
        raise ValueError("invalid argument")
    capabilities = tuple(capabilities)
    if any(not isinstance(v, c.Array) or not A.IsValidSid(c.cast(v, P)) for v in capabilities):
        raise ValueError("capabilities must come from capability_sids")
    cwd = Path(cwd).resolve(strict=True)
    size = c.c_size_t()
    K.InitializeProcThreadAttributeList(None, 2, 0, c.byref(size))
    attrs = c.create_string_buffer(size.value)
    _check(K.InitializeProcThreadAttributeList(attrs, 2, 0, c.byref(size)))
    pi, job, token = PI(), None, w.HANDLE()
    fds, threads, inherited = [], [], []
    chunks = [bytearray(), bytearray()]
    overflow, timed_out = threading.Event(), False
    try:
        child_in, parent_in = os.pipe()
        parent_out, child_out = os.pipe()
        parent_err, child_err = os.pipe()
        fds = [child_in, parent_in, parent_out, child_out, parent_err, child_err]
        inherited = [msvcrt.get_osfhandle(fd) for fd in (child_in, child_out, child_err)]
        for h in inherited:
            os.set_handle_inheritable(h, True)
        granted = (SA * len(capabilities))()
        for index, buffer in enumerate(capabilities):
            granted[index].sid = c.cast(buffer, P)
            granted[index].attributes = 4                           # SE_GROUP_ENABLED
        caps = SC(profile.sid, c.cast(granted, P) if capabilities else None, len(capabilities), 0)
        handles = (w.HANDLE * 3)(*inherited)
        _check(K.UpdateProcThreadAttribute(attrs, 0, 0x20009, c.byref(caps), c.sizeof(caps), None, None))
        _check(K.UpdateProcThreadAttribute(attrs, 0, 0x20002, handles, c.sizeof(handles), None, None))
        sx = SX()
        sx.si.cb = c.sizeof(sx)
        sx.attrs = c.cast(attrs, P)
        sx.si.flags = 0x100                                         # STARTF_USESTDHANDLES
        sx.si.stdin, sx.si.stdout, sx.si.stderr = inherited
        # No environment of ours: only what Windows needs, and every home pointed at the room.
        env = {"SystemRoot": os.environ["SystemRoot"], "WINDIR": os.environ["SystemRoot"], "TEMP": str(cwd),
               "TMP": str(cwd), "HOME": str(cwd), "USERPROFILE": str(cwd), "APPDATA": str(cwd),
               "LOCALAPPDATA": str(cwd)}
        block = c.create_unicode_buffer("\0".join(f"{k}={v}" for k, v in sorted(env.items())) + "\0\0")
        job = K.CreateJobObjectW(None, None)
        _check(job)
        limits = EXT()
        limits.basic.flags = 0x2008                                 # kill on close | active process limit
        limits.basic.active = 8
        _check(K.SetInformationJobObject(job, 9, c.byref(limits), c.sizeof(limits)))
        flags = 0x80000 | 0x400 | 0x4 | 0x08000000                  # ext. info | unicode env | suspended | no window
        _check(K.CreateProcessW(args[0], c.create_unicode_buffer(subprocess.list2cmdline(args)), None, None,
                                True, flags, block, str(cwd), c.byref(sx), c.byref(pi)))
        _check(K.AssignProcessToJobObject(job, pi.process))
        _check(A.OpenProcessToken(pi.process, 8, c.byref(token)))
        value, needed = w.DWORD(), w.DWORD()
        _check(A.GetTokenInformation(token, 29, c.byref(value), c.sizeof(value), c.byref(needed)))
        if value.value != 1:                                        # TokenIsAppContainer
            raise RuntimeError("process is not AppContainer")
        for h in inherited:
            os.set_handle_inheritable(h, False)
        inherited = []
        for fd in (child_in, child_out, child_err):
            os.close(fd)
            fds.remove(fd)

        def drain(fd, index):
            try:
                while data := os.read(fd, 8192):
                    left = output_limit - len(chunks[index])
                    chunks[index].extend(data[:left])
                    if len(data) > left:
                        overflow.set()
                        K.TerminateJobObject(job, 125)
                        break
            except OSError:
                pass

        def close_input():
            os.close(parent_in)
            fds.remove(parent_in)

        threads = [threading.Thread(target=drain, args=(parent_out, 0), daemon=True),
                   threading.Thread(target=drain, args=(parent_err, 1), daemon=True)]
        close_input()
        if K.ResumeThread(pi.thread) == 0xFFFFFFFF:
            raise c.WinError(c.get_last_error())
        for t in threads:
            t.start()
        wait = K.WaitForSingleObject(pi.process, int(timeout * 1000))
        if wait == 258:                                             # WAIT_TIMEOUT
            timed_out = True
            _check(K.TerminateJobObject(job, 124))
            K.WaitForSingleObject(pi.process, 3000)
        elif wait != 0:
            raise c.WinError(c.get_last_error())
        code = w.DWORD()
        _check(K.GetExitCodeProcess(pi.process, c.byref(code)))
        _check(K.TerminateJobObject(job, 125))
        for t in threads:
            t.join(3)
        if any(t.is_alive() for t in threads):
            raise RuntimeError("stdio did not close after termination")
        return {"returncode": code.value, "stdout": bytes(chunks[0]).decode("utf-8", "replace"),
                "stderr": bytes(chunks[1]).decode("utf-8", "replace"), "timed_out": timed_out,
                "output_overflow": overflow.is_set()}
    finally:
        if job:
            K.TerminateJobObject(job, 125)
        if pi.process:
            K.TerminateProcess(pi.process, 125)
            K.WaitForSingleObject(pi.process, 3000)
        for h in inherited:
            try:
                os.set_handle_inheritable(h, False)
            except OSError:
                pass
        for t in threads:
            if t.ident:
                t.join(3)
        for fd in fds:
            try:
                os.close(fd)
            except OSError:
                pass
        for handle in (token, pi.thread, pi.process, job):
            if handle:
                K.CloseHandle(handle)
        K.DeleteProcThreadAttributeList(attrs)


# ---------------------------------------------------------------- the room around it


def _hex(*parts: str) -> str:
    return hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()[:24]


def profile_name(agent: str, skill: str) -> str:
    """One profile per (minion, skill). A hash, so no name of anybody's is written into Windows."""
    return NAMESPACE + _hex("room", agent, skill)


def _icacls(folder: Path, who: str, rights: str, *, tree: bool = False) -> None:
    """`tree`: onto every file and folder already under it as well, not only by inheritance -- a
    folder pip moved in keeps the ACL it was born with, and inheritance never reaches it.
    A second call, without (OI)(CI): with them, icacls /T adds nothing to a file (measured)."""
    subprocess.run(["icacls", str(folder), "/grant", f"{who}:(OI)(CI)({rights})", "/Q"], check=True,
                   capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    if tree:
        subprocess.run(["icacls", str(folder), "/grant", f"{who}:({rights})", "/T", "/Q"], check=True,
                       capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)


def _ready(folder: Path, stamp: dict) -> bool:
    try:
        return json.loads((folder / "ready.json").read_text(encoding="utf-8")) == stamp
    except (OSError, ValueError):
        return False


def _build_once(folder: Path, stamp: dict, fill) -> Path:
    """Build into a fresh folder, grant it, and only then move it into place with its stamp. A half
    built runtime is never at the path a run looks at, and a finished one is not rebuilt."""
    if _ready(folder, stamp):
        return folder
    fresh = folder.with_name(folder.name + f".new-{os.getpid()}")
    shutil.rmtree(fresh, ignore_errors=True)
    fresh.mkdir(parents=True)
    try:
        fill(fresh)
        # After filling, not before: a file moved in by pip keeps the ACL it was born with (measured:
        # the box saw the package folder but not its files). Granted on the finished tree --
        # and onto each thing in it (/T): otherwise the box listed the packages
        # folder but was refused inside pypdfium2/, so `import pypdfium2` gave an empty namespace
        # ("no attribute 'PdfDocument'").
        _icacls(fresh, ALL_APP_PACKAGES, "RX", tree=True)
        (fresh / "ready.json").write_text(json.dumps(stamp), encoding="utf-8")
        shutil.rmtree(folder, ignore_errors=True)
        fresh.rename(folder)
    finally:
        shutil.rmtree(fresh, ignore_errors=True)
    return folder


def runtime(state: Path) -> Path:
    """The box's Python: the installed runtime's own files, no site-packages, and boot.py."""
    version = f"{sys.version_info.major}{sys.version_info.minor}"
    stamp = {"layout": RUNTIME_LAYOUT, "python": sys.version}

    def fill(folder: Path) -> None:
        source = Path(sys.base_prefix)
        for pattern in ("python.exe", "python3*.dll", "vcruntime*.dll"):
            for item in source.glob(pattern):
                shutil.copyfile(item, folder / item.name)
        shutil.copytree(source / "Lib", folder / "Lib", ignore=shutil.ignore_patterns(
            "site-packages", "__pycache__", "test", "tests", "idlelib", "tkinter", "turtledemo", "ensurepip"))
        shutil.copytree(source / "DLLs", folder / "DLLs")
        (folder / f"python{version}._pth").write_text("Lib\nDLLs\n", encoding="ascii")
        (folder / "boot.py").write_text(BOOT, encoding="utf-8")

    return _build_once(Path(state) / "runtime" / f"py{version}", stamp, fill)


def packages(state: Path, skill: str, wheels: Path, names: list[str]) -> Path:
    """Tier 2's packages for one skill: wheels already downloaded and checked, unpacked by pip with no
    index and binary wheels only -- so nothing is fetched and no setup code of a package runs."""
    stamp = {"layout": PACKAGES_LAYOUT, "skill": skill, "names": sorted(names),
             "wheels": sorted(p.name for p in Path(wheels).glob("*.whl"))}

    def fill(folder: Path) -> None:
        subprocess.run([sys.executable, "-m", "pip", "install", "--no-index", "--find-links", str(wheels),
                        "--only-binary=:all:", "--target", str(folder), "--quiet", "--disable-pip-version-check",
                        *names], check=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)

    return _build_once(Path(state) / "packages" / _hex("packages", skill), stamp, fill)


def room(state: Path, agent: str, skill: str) -> Path:
    """The room, made once and granted to its own profile alone (modify, never more)."""
    folder = Path(state) / "rooms" / _hex("room", agent, skill)
    mark = Path(state) / "rooms" / (folder.name + ".granted")
    folder.mkdir(parents=True, exist_ok=True)
    if not mark.is_file():
        profile = Profile(profile_name(agent, skill))
        try:
            _icacls(folder, f"*{profile.identity()}", "M")
        finally:
            profile.close()
        mark.write_text("1", encoding="ascii")        # beside the room, not in it: the box cannot fake it
    return folder


def _is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def _clear(path: Path) -> None:
    """Remove a path the box could have touched, NEVER following a link.

    A program in the box may leave a junction in its room pointing anywhere -- making one needs write
    access to the room only, not to the target. This runs as the user, so a delete that followed it
    would delete the user's own files. A link is removed as a link; only real folders are entered.
    """
    if _is_link(path):
        try:
            os.rmdir(path)             # a junction or a folder symlink
        except OSError:
            os.unlink(path)            # a file symlink
    elif path.is_dir():
        for child in list(path.iterdir()):
            _clear(child)
        os.rmdir(path)
    elif path.exists():
        os.unlink(path)


def _snapshot(folder: Path) -> dict[str, tuple[int, int]]:
    """Every real file under the room, by relative name. Links are neither listed nor entered."""
    out: dict[str, tuple[int, int]] = {}
    stack = [folder]
    while stack:
        here = stack.pop()
        for child in here.iterdir():
            if _is_link(child):
                continue
            if child.is_dir():
                stack.append(child)
            elif child.is_file():
                st = child.stat(follow_symlinks=False)
                out[child.relative_to(folder).as_posix()] = (st.st_size, st.st_mtime_ns)
    return out


def _made(before: dict, after: dict) -> list[str]:
    """Files the program made or changed that the minion should get back: not the skill's own copy, not
    what was handed in, and not the program's hidden data (a folder or file starting with a dot)."""
    out = []
    for rel, seen in sorted(after.items()):
        parts = rel.split("/")
        if parts[0] in (SCRIPTS, INBOX) or any(p.startswith(".") for p in parts):
            continue
        if before.get(rel) != seen:
            out.append(rel)
    return out


def run_open(state: Path, agent: str, skill: str, skill_folder: Path, program: str, args: list[str], *,
             inbox: dict[str, bytes] | None = None, timeout: int = 60) -> dict:
    """Tier 3: the program on the machine, as the user, with the user's own Python and packages.

    Only when the person consented for this skill (the notice, on their responsibility).
    The policy says so, not the agent. It still gets a folder of its own to work in and the
    same fresh copy of the skill, so what it makes can be brought back the same way; what it can REACH
    is everything the user can, and that is what the notice says.
    """
    folder = Path(state) / "open" / _hex("open", agent, skill)
    folder.mkdir(parents=True, exist_ok=True)
    copy = folder / SCRIPTS
    _clear(copy)
    shutil.copytree(skill_folder, copy, ignore=shutil.ignore_patterns("source.json"), symlinks=True)
    target = (copy / program).resolve()
    if copy.resolve() not in target.parents or not target.is_file() or target.suffix.lower() != ".py":
        raise ValueError("no such program in this skill")
    _clear(folder / INBOX)
    if inbox:
        (folder / INBOX).mkdir()
        for name, data in inbox.items():
            (folder / INBOX / name).write_bytes(data)
    before = _snapshot(folder)
    started, timed_out = time.monotonic(), False
    try:
        done = subprocess.run([sys.executable, "-X", "utf8", str(target), *args], cwd=folder, capture_output=True,
                              timeout=min(max(int(timeout), 1), MOST_SECONDS * 5),
                              creationflags=subprocess.CREATE_NO_WINDOW)
        code, out, err = done.returncode, done.stdout, done.stderr
    except subprocess.TimeoutExpired as late:
        code, out, err, timed_out = 124, late.stdout or b"", late.stderr or b"", True
    got = {"returncode": code, "stdout": out[:MOST_OUTPUT].decode("utf-8", "replace"),
           "stderr": err[-MOST_OUTPUT:].decode("utf-8", "replace"), "timed_out": timed_out,
           "seconds": round(time.monotonic() - started, 2)}
    for stream in ("stdout", "stderr"):
        got[stream] = _no_paths(got[stream], folder, Path(sys.executable).parent)
    got["made"] = _made(before, _snapshot(folder))
    got["room"] = folder
    return got


#: Python's own start-up note in the box (it may not read the folders above its runtime). Harmless,
#: and it spells out a full path -- which no screen and no model gets.
_STARTUP_NOTE = re.compile(r"^Failed to find real location of .*$\n?", re.M)


def _no_paths(text: str, room_folder: Path, runtime_folder: Path) -> str:
    """What a program printed, without where this machine keeps things: the room reads as `.`."""
    text = _STARTUP_NOTE.sub("", text)
    for folder, said in ((room_folder, "."), (runtime_folder, "<python>")):
        # As printed, as resolved, with forward slashes, and inside JSON (backslashes doubled).
        spellings = {str(folder), str(folder.resolve()), folder.as_posix()}
        for spelling in sorted(spellings | {json.dumps(s)[1:-1] for s in spellings}, key=len, reverse=True):
            text = text.replace(spelling, said)
    return text


def run(state: Path, agent: str, skill: str, skill_folder: Path, program: str, args: list[str], *,
        net: bool = False, site: Path | None = None, inbox: dict[str, bytes] | None = None,
        timeout: int = 30) -> dict:
    """Run one program of one skill for one minion, in that pair's room.

    `skill_folder` is the panel's own copy of the skill (never the minion's), copied into the room fresh
    each call, so a program cannot keep a change to itself between runs. `inbox` is files the minion
    handed in, by name, written to in/. Returns the program's output and the files it made.
    """
    folder = room(state, agent, skill)
    copy = folder / SCRIPTS
    _clear(copy)
    shutil.copytree(skill_folder, copy, ignore=shutil.ignore_patterns("source.json"), symlinks=True)
    target = (copy / program).resolve()
    if copy.resolve() not in target.parents or not target.is_file():
        raise ValueError("no such program in this skill")
    _clear(folder / INBOX)
    if inbox:
        (folder / INBOX).mkdir()
        for name, data in inbox.items():
            (folder / INBOX / name).write_bytes(data)
    python = runtime(state) / "python.exe"
    before = _snapshot(folder)
    profile = Profile(profile_name(agent, skill))
    try:
        started = time.monotonic()
        # `-X utf8`: in the box Python falls back to cp1252 and dies on the first Arabic it prints
        # (measured). `-I` ignores PYTHONUTF8, so it has to be the flag.
        got = run_contained(profile, [str(python), "-I", "-S", "-B", "-X", "utf8", str(python.parent / "boot.py"),
                                      str(site) if site else "-", str(target), *args], folder,
                            timeout=min(max(int(timeout), 1), MOST_SECONDS),
                            capabilities=capability_sids(["internetClient"]) if net else ())
        got["seconds"] = round(time.monotonic() - started, 2)
    finally:
        profile.close()
    for stream in ("stdout", "stderr"):
        got[stream] = _no_paths(got[stream], folder, python.parent)
    got["made"] = _made(before, _snapshot(folder))
    got["room"] = folder
    return got
