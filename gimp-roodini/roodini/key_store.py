# SPDX-License-Identifier: Apache-2.0
"""One store for every secret Roodini keeps: the cloud API keys and the Hugging Face access token.

- Windows: DPAPI for the signed-in user (CurrentUser), with an app-specific secondary entropy, in ``keys.json`` in the
  core's settings folder. The file's access list names only that user. Blobs that 0.49 and 0.50 saved without the
  entropy are still read, and saved again with it.
- macOS: the login Keychain through ``/usr/bin/security`` (generic passwords, service "Roodini", account = key name).
  A key is written by ``security -i``, which reads its command, the key as hex included, from stdin: it is never on
  a command line other programs can see.
- Linux and other systems: the Secret Service through ``secret-tool``, which reads the key from stdin. Without a
  secret store nothing is saved, and :meth:`KeyStore.problem` says why. There is no plain-text fallback.

Keys are entered in Settings only. Environment variables are read once, by :func:`import_environment` on the first
start of this version, and never again. A key never goes into a log line, a ``repr``, an exception's text or the
browser page: the page gets "saved" or "not saved" and at most the last four characters (:meth:`KeyStore.describe`).

What this protects against: other Windows (or macOS, Linux) users of the computer, the settings folder copied, synced
or backed up elsewhere, a stolen disk without the user's password, and keys showing up in logs or bug reports. What it
cannot: a program already running as the same user can ask Windows or the Keychain to decrypt, as Roodini does.
"""

from __future__ import annotations

import base64
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path

from . import log

SERVICE = "Roodini"
# The secondary entropy of Roodini's DPAPI blobs: another program that uses DPAPI for this user cannot decrypt the
# file by reading it without knowing it. It is not a password; see the module notes.
ENTROPY = b"Roodini key store v1 \x9c\x1f\x52\x07"
FILE_NAME = "keys.json"
IMPORT_FILE = "keys-imported.json"
LOCK_FILE = "keys.lock"
IMPORT_LOCK = "keys-imported.lock"
HUGGING_FACE = "huggingface"
SECURITY = "/usr/bin/security"
_NAME = re.compile(r"^[a-z][a-z0-9]{0,31}$")

NO_STORE = ("Roodini can't save keys on this computer: no secret store was found. Install secret-tool and a keyring "
            "such as GNOME Keyring or KWallet, then restart Roodini. Keys are never saved in plain text.")
STORAGE = {
    "windows": "Keys are kept in Roodini's key store, encrypted for your Windows account.",
    "macos": "Keys are kept in your macOS login Keychain.",
    "linux": "Keys are kept in your system keyring.",
    "none": NO_STORE,
}


class KeyStoreError(Exception):
    """A plain sentence that is safe to show. It never holds a key."""


def valid_key(value: object) -> bool:
    """A key is 1 to 4096 printable ASCII characters without spaces (every provider's keys and Hugging Face's)."""
    return isinstance(value, str) and 0 < len(value) <= 4096 and all(33 <= ord(c) <= 126 for c in value)


def _check_name(name: str) -> str:
    if not isinstance(name, str) or not _NAME.match(name):
        raise KeyStoreError("Unknown key name.")
    return name


# ------------------------------------------------------------------------------------------------ Windows ---------


def _windows_api():
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("address", ctypes.c_void_p)]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    for name in ("CryptProtectData", "CryptUnprotectData"):
        function = getattr(crypt32, name)
        function.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.POINTER(Blob), ctypes.c_void_p,
                             ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
        function.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi32.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                             ctypes.POINTER(wintypes.DWORD)]
    advapi32.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    advapi32.GetSecurityDescriptorDacl.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.BOOL),
                                                   ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.BOOL)]
    advapi32.SetNamedSecurityInfoW.argtypes = [wintypes.LPWSTR, ctypes.c_int, wintypes.DWORD, ctypes.c_void_p,
                                               ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    advapi32.SetNamedSecurityInfoW.restype = wintypes.DWORD
    advapi32.GetNamedSecurityInfoW.argtypes = [wintypes.LPCWSTR, ctypes.c_int, wintypes.DWORD, ctypes.c_void_p,
                                               ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p,
                                               ctypes.POINTER(ctypes.c_void_p)]
    advapi32.GetNamedSecurityInfoW.restype = wintypes.DWORD
    advapi32.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [
        ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    return ctypes, Blob, crypt32, kernel32, advapi32


def dpapi(data: bytes, *, decrypt: bool = False, entropy: bytes | None = ENTROPY) -> bytes:
    """Encrypt or decrypt ``data`` with the signed-in Windows user's DPAPI key, without prompts. ``entropy=None`` is
    the form 0.49 and 0.50 saved. Raises KeyStoreError (without the data) when Windows refuses."""
    if os.name != "nt":
        raise KeyStoreError("Windows key protection is only available on Windows.")
    ctypes, Blob, crypt32, kernel32, _ = _windows_api()
    source = ctypes.create_string_buffer(data, len(data))
    raw = Blob(len(data), ctypes.cast(source, ctypes.c_void_p))
    extra_buffer = ctypes.create_string_buffer(entropy, len(entropy)) if entropy is not None else None
    extra = Blob(len(entropy), ctypes.cast(extra_buffer, ctypes.c_void_p)) if entropy is not None else None
    result = Blob()
    operation = crypt32.CryptUnprotectData if decrypt else crypt32.CryptProtectData
    try:
        ok = operation(ctypes.byref(raw), None, ctypes.byref(extra) if extra is not None else None, None, None,
                       1, ctypes.byref(result))  # 1 = CRYPTPROTECT_UI_FORBIDDEN
    finally:
        ctypes.memset(source, 0, len(data))
    if not ok:
        raise KeyStoreError("Windows could not open this protected key.")
    try:
        return ctypes.string_at(result.address, result.size)
    finally:
        ctypes.memset(result.address, 0, result.size)
        kernel32.LocalFree(result.address)


def current_user_sid() -> str:
    """The signed-in user's SID, as text (S-1-5-21-...)."""
    ctypes, _, _, kernel32, advapi32 = _windows_api()
    from ctypes import wintypes

    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x0008, ctypes.byref(token)):  # TOKEN_QUERY
        raise OSError("Could not read the Windows account.")
    try:
        needed = wintypes.DWORD()
        advapi32.GetTokenInformation(token, 1, None, 0, ctypes.byref(needed))  # 1 = TokenUser
        buffer = ctypes.create_string_buffer(needed.value)
        if not advapi32.GetTokenInformation(token, 1, buffer, needed, ctypes.byref(needed)):
            raise OSError("Could not read the Windows account.")
        sid = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_void_p))[0]  # TOKEN_USER.User.Sid
        text = ctypes.c_void_p()
        if not advapi32.ConvertSidToStringSidW(sid, ctypes.byref(text)):
            raise OSError("Could not read the Windows account.")
        try:
            return ctypes.wstring_at(text.value)
        finally:
            kernel32.LocalFree(text.value)
    finally:
        kernel32.CloseHandle(token)


def restrict_to_user(path: str | Path) -> None:
    """Give ``path`` a protected access list with one entry: full control for the signed-in user. Nothing is
    inherited from the folder, so other accounts (other users, Everyone, Users) cannot read the file."""
    ctypes, _, _, kernel32, advapi32 = _windows_api()
    from ctypes import wintypes

    descriptor = ctypes.c_void_p()
    sddl = f"D:P(A;;FA;;;{current_user_sid()})"
    if not advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, ctypes.byref(descriptor), None):
        raise OSError("Could not make the key file private.")
    try:
        present, defaulted, dacl = wintypes.BOOL(), wintypes.BOOL(), ctypes.c_void_p()
        if not advapi32.GetSecurityDescriptorDacl(descriptor, ctypes.byref(present), ctypes.byref(dacl),
                                                  ctypes.byref(defaulted)):
            raise OSError("Could not make the key file private.")
        # DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION, SE_FILE_OBJECT
        error = advapi32.SetNamedSecurityInfoW(str(path), 1, 0x00000004 | 0x80000000, None, None, dacl, None)
        if error:
            raise OSError(f"Could not make the key file private (Windows error {error}).")
    finally:
        kernel32.LocalFree(descriptor.value)


def file_acl(path: str | Path) -> str:
    """The access list of ``path`` in SDDL ("D:P(A;;FA;;;S-1-5-21-...)")."""
    ctypes, _, _, kernel32, advapi32 = _windows_api()
    dacl, descriptor, text = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    error = advapi32.GetNamedSecurityInfoW(str(path), 1, 0x00000004, None, None, ctypes.byref(dacl), None,
                                           ctypes.byref(descriptor))
    if error:
        raise OSError(f"Could not read the access list (Windows error {error}).")
    try:
        if not advapi32.ConvertSecurityDescriptorToStringSecurityDescriptorW(descriptor, 1, 0x00000004,
                                                                              ctypes.byref(text), None):
            raise OSError("Could not read the access list.")
        try:
            return ctypes.wstring_at(text.value)
        finally:
            kernel32.LocalFree(text.value)
    finally:
        kernel32.LocalFree(descriptor.value)


def user_only(sddl: str, sid: str) -> bool:
    """True when ``sddl`` is a protected access list whose every entry is for ``sid`` (and there is at least one)."""
    aces = re.findall(r"\(([^)]*)\)", sddl)
    return sddl.startswith("D:P") and bool(aces) and all(a.split(";")[-1].upper() == sid.upper() for a in aces)


@contextlib.contextmanager
def _locked(folder: Path, name: str = LOCK_FILE, seconds: float = 10.0):
    """A lock between Roodini's processes (the companion, the supervisor) while one of them changes a file."""
    folder.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(folder / name), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        deadline = time.monotonic() + seconds
        while True:
            try:
                if os.name == "nt":
                    import msvcrt

                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise KeyStoreError("Another Roodini window is saving a key. Try again in a moment.") from None
                time.sleep(0.05)
        try:
            yield
        finally:
            try:
                if os.name == "nt":
                    import msvcrt

                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
    finally:
        os.close(fd)


class WindowsFile:
    """DPAPI blobs in ``keys.json``: {"version": 1, "keys": {name: base64 blob}}, readable by the user only."""

    kind = "windows"

    def __init__(self, folder: str | Path):
        self.folder = Path(folder)
        self.path = self.folder / FILE_NAME

    def __repr__(self) -> str:
        return "<WindowsFile>"

    def problem(self) -> str:
        return ""

    def stamp(self):
        try:
            info = self.path.stat()
        except OSError:
            return None
        return info.st_mtime_ns, info.st_size

    def _blobs(self) -> dict[str, str]:
        try:
            data = json.loads(self.path.read_text("utf-8"))
        except FileNotFoundError:
            return {}
        except OSError:  # busy for a moment (another Roodini process replacing it): not a missing key
            raise KeyStoreError("Roodini could not read its key file just now. Try again.") from None
        except (ValueError, RecursionError):
            self._set_aside()
            return {}
        keys = data.get("keys") if isinstance(data, dict) else None
        if not isinstance(keys, dict):
            self._set_aside()
            return {}
        return {k: v for k, v in keys.items() if isinstance(k, str) and _NAME.match(k) and isinstance(v, str)}

    def _set_aside(self) -> None:
        """A damaged key file is renamed, not overwritten: its blobs stay encrypted and may still be rescued."""
        try:
            os.replace(self.path, self.path.with_name(f"{FILE_NAME}.damaged-{time.strftime('%Y%m%d-%H%M%S')}"))
        except OSError:
            pass

    def _write(self, blobs: dict[str, str]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        text = json.dumps({"version": 1, "keys": dict(sorted(blobs.items()))}, indent=2) + "\n"
        fd, name = tempfile.mkstemp(prefix=".keys.", suffix=".tmp", dir=self.folder)
        temporary = Path(name)
        try:
            os.close(fd)
            restrict_to_user(temporary)  # private before it holds anything
            with open(temporary, "w", encoding="utf-8", newline="\n") as file:
                file.write(text)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, self.path)
            restrict_to_user(self.path)
            if not user_only(file_acl(self.path), current_user_sid()):
                raise OSError("The key file could not be made private.")
        except OSError:
            raise KeyStoreError("Roodini could not save the key: its key file could not be written or made "
                                "private.") from None
        finally:
            temporary.unlink(missing_ok=True)

    def read(self, name: str) -> str:
        blob = self._blobs().get(name)
        if not blob:
            return ""
        try:
            raw = base64.b64decode(blob, validate=True)
        except ValueError:
            return ""
        try:
            value = dpapi(raw, decrypt=True).decode("ascii")
        except (KeyStoreError, UnicodeDecodeError):
            # Saved without the entropy (copied in from 0.49/0.50): read it, then save it again with the entropy.
            try:
                value = dpapi(raw, decrypt=True, entropy=None).decode("ascii")
            except (KeyStoreError, UnicodeDecodeError):
                return ""
            if valid_key(value):
                with contextlib.suppress(KeyStoreError):
                    self.write(name, value)
        return value if valid_key(value) else ""

    def write(self, name: str, value: str) -> None:
        blob = base64.b64encode(dpapi(value.encode("ascii"))).decode("ascii")
        with _locked(self.folder):
            blobs = self._blobs()
            blobs[name] = blob
            self._write(blobs)

    def delete(self, name: str) -> None:
        with _locked(self.folder):
            blobs = self._blobs()
            if blobs.pop(name, None) is not None:
                self._write(blobs)


# --------------------------------------------------------------------------------------------- macOS, Linux ---------


def _run(argv: list[str], stdin: str | None = None, timeout: float = 20.0) -> subprocess.CompletedProcess:
    """Run a key store tool. Only names go in ``argv``; a key only ever goes in ``stdin``."""
    try:
        return subprocess.run(argv, input=stdin, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        raise KeyStoreError("The system key store did not answer.") from None


class MacKeychain:
    """Generic passwords in the login Keychain (the user's default keychain), through /usr/bin/security."""

    kind = "macos"

    def __init__(self, tool: str = SECURITY, run: Callable[..., subprocess.CompletedProcess] | None = None):
        self.tool = tool
        self.run = run or _run

    def __repr__(self) -> str:
        return "<MacKeychain>"

    def problem(self) -> str:
        return "" if os.path.exists(self.tool) else NO_STORE

    def stamp(self):
        return None

    def read(self, name: str) -> str:
        done = self.run([self.tool, "find-generic-password", "-s", SERVICE, "-a", name, "-w"])
        if done.returncode == 44:  # errSecItemNotFound
            return ""
        if done.returncode != 0:
            raise KeyStoreError("Roodini could not read your macOS Keychain.")
        value = done.stdout.rstrip("\r\n")
        return value if valid_key(value) else ""

    def write(self, name: str, value: str) -> None:
        # ``security -i`` reads its commands from stdin: the key (as hex, -X) is never on a command line.
        command = f"add-generic-password -U -s {SERVICE} -a {name} -X {value.encode('ascii').hex()}\n"
        done = self.run([self.tool, "-i"], stdin=command)
        if done.returncode != 0:
            raise KeyStoreError("Your macOS Keychain did not accept the key.")

    def delete(self, name: str) -> None:
        done = self.run([self.tool, "delete-generic-password", "-s", SERVICE, "-a", name])
        if done.returncode not in (0, 44):
            raise KeyStoreError("Roodini could not remove the key from your macOS Keychain.")


class SecretService:
    """The freedesktop Secret Service (GNOME Keyring, KWallet) through ``secret-tool``; the key goes on stdin."""

    kind = "linux"

    def __init__(self, tool: str | None = None, run: Callable[..., subprocess.CompletedProcess] | None = None):
        self.tool = tool if tool is not None else (shutil.which("secret-tool") or "")
        self.run = run or _run

    def __repr__(self) -> str:
        return "<SecretService>"

    def problem(self) -> str:
        return "" if self.tool else NO_STORE

    def stamp(self):
        return None

    def read(self, name: str) -> str:
        if not self.tool:
            return ""
        done = self.run([self.tool, "lookup", "service", SERVICE, "account", name])
        if done.returncode != 0:
            if (done.stderr or "").strip():  # not a missing key: the keyring is not running or refused
                raise KeyStoreError("Your system keyring did not answer. Is GNOME Keyring or KWallet running?")
            return ""
        value = done.stdout.rstrip("\r\n")
        return value if valid_key(value) else ""

    def write(self, name: str, value: str) -> None:
        if not self.tool:
            raise KeyStoreError(NO_STORE)
        done = self.run([self.tool, "store", f"--label=Roodini {name}", "service", SERVICE, "account", name],
                        stdin=value)
        if done.returncode != 0:
            raise KeyStoreError("Your system keyring did not accept the key. Is GNOME Keyring or KWallet running?")

    def delete(self, name: str) -> None:
        if not self.tool:
            return
        done = self.run([self.tool, "clear", "service", SERVICE, "account", name])
        if done.returncode != 0 and (done.stderr or "").strip():
            raise KeyStoreError("Roodini could not remove the key from your system keyring.")


def default_backend(folder: str | Path):
    if os.name == "nt":
        return WindowsFile(folder)
    if sys.platform == "darwin":
        return MacKeychain()
    return SecretService()


# --------------------------------------------------------------------------------------------------- store ---------


class KeyStore:
    """Save, read and forget keys by name (a provider id, or ``huggingface``). Values are cached in this process;
    on Windows the cache is dropped when the key file changes (another Roodini process saved a key)."""

    def __init__(self, folder: str | Path, backend=None):
        self.folder = Path(folder)
        self.backend = backend if backend is not None else default_backend(self.folder)
        self._lock = threading.RLock()
        self._cache: dict[str, str] = {}
        self._stamp = None

    def __repr__(self) -> str:
        return f"<KeyStore {self.kind}>"

    @property
    def kind(self) -> str:
        return "none" if self.backend.problem() else self.backend.kind

    def problem(self) -> str:
        """Why keys cannot be saved here, in a sentence; "" when they can."""
        return self.backend.problem()

    def can_save(self) -> bool:
        return not self.problem()

    def storage(self) -> str:
        """Where keys are kept, in a sentence for Settings."""
        return STORAGE[self.kind]

    def _fresh(self) -> None:
        stamp = self.backend.stamp()
        if stamp != self._stamp:
            self._cache.clear()
            self._stamp = stamp

    def get(self, name: str) -> str:
        """The saved key, or "" (none saved, or the store cannot open it)."""
        _check_name(name)
        with self._lock:
            self._fresh()
            if name not in self._cache:
                try:
                    value = self.backend.read(name) if not self.backend.problem() else ""
                except KeyStoreError:
                    return ""
                self._cache[name] = value
                self._stamp = self.backend.stamp()
            value = self._cache[name]
        if value:
            log.register_secret(value)
        return value

    def saved(self, name: str) -> bool:
        return bool(self.get(name))

    def describe(self, name: str) -> dict:
        """What Settings and the browser page may show: saved or not, and the last four characters at most."""
        value = self.get(name)
        return {"saved": bool(value), "hint": value[-4:] if len(value) >= 12 else ""}

    def save(self, name: str, value: str) -> None:
        """Save ``value`` and read it back. Raises KeyStoreError (never with the key in it)."""
        _check_name(name)
        value = value.strip() if isinstance(value, str) else value
        if not valid_key(value):
            raise KeyStoreError("Enter a valid key.")
        problem = self.backend.problem()
        if problem:
            raise KeyStoreError(problem)
        log.register_secret(value)
        with self._lock:
            self._fresh()  # drop what another process may have changed meanwhile
            self._cache.pop(name, None)
            self.backend.write(name, value)
            try:
                back = self.backend.read(name)
            except KeyStoreError:
                back = ""
            if back != value:
                raise KeyStoreError("The key store did not keep the key. Nothing was changed elsewhere.")
            self._cache[name] = value
            self._stamp = self.backend.stamp()

    def forget(self, name: str) -> None:
        _check_name(name)
        with self._lock:
            self._fresh()
            self._cache.pop(name, None)
            if not self.backend.problem():
                self.backend.delete(name)
            self._cache[name] = ""
            self._stamp = self.backend.stamp()


_shared: dict[str, KeyStore] = {}
_shared_lock = threading.Lock()


def shared(folder: str | Path) -> KeyStore:
    """The store of the core settings folder ``folder``, one per process (the companion's cloud keys and the
    Hugging Face key share it)."""
    key = os.path.normcase(os.path.abspath(folder))
    with _shared_lock:
        if key not in _shared:
            _shared[key] = KeyStore(folder)
        return _shared[key]


# ------------------------------------------------------------------------------------------- first start ---------


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps(data, indent=2) + "\n")
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def import_environment(store: KeyStore, variables: Mapping[str, str],
                       environ: Mapping[str, str] | None = None) -> dict:
    """The one-time import: for each key name with no saved key whose old environment variable is set, save the
    variable's value in the store. Every variable is looked at once, on the first start of this version; afterwards
    (even after a key is forgotten) environment variables are ignored. A variable that could not be saved because
    this computer has no key store is tried again at the next start.

    Returns ``{"saved": [variable, ...], "failed": [variable, ...]}`` for this start; the marker file
    (``keys-imported.json``, no secrets) keeps the names for :func:`import_notice`."""
    environ = os.environ if environ is None else environ
    path = store.folder / IMPORT_FILE
    with _locked(store.folder, IMPORT_LOCK):
        marker = _read_json(path)
        handled = set(marker.get("handled") or [])
        saved = [v for v in marker.get("saved") or [] if isinstance(v, str)]
        failed: list[str] = []
        now_saved: list[str] = []
        pending = [(n, v) for n, v in variables.items() if v not in handled]
        if not pending:
            return {"saved": [], "failed": []}
        for name, variable in pending:
            value = (environ.get(variable) or "").strip()
            if not valid_key(value) or store.saved(name):
                handled.add(variable)
                continue
            try:
                store.save(name, value)
            except KeyStoreError:
                failed.append(variable)  # no key store here yet: try again next start
                continue
            handled.add(variable)
            now_saved.append(variable)
        record = {"version": 1, "handled": sorted(handled), "saved": sorted(set(saved + now_saved)),
                  "failed": sorted(failed), "at": marker.get("at") or time.strftime("%Y-%m-%dT%H:%M:%S%z")}
        _write_json(path, record)
    return {"saved": now_saved, "failed": failed}


def _names(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def import_notice(folder: str | Path, environ: Mapping[str, str] | None = None, problem: str = "") -> str:
    """One line for the Cloud services card about the one-time import, while it is still useful: the variables
    Roodini saved that are still set (they can be removed), or the ones it could not save. "" otherwise."""
    environ = os.environ if environ is None else environ
    marker = _read_json(Path(folder) / IMPORT_FILE)
    failed = [v for v in marker.get("failed") or [] if isinstance(v, str) and (environ.get(v) or "").strip()]
    if failed:
        return f"Roodini could not save your {_names(failed)} in a key store. {problem or 'Enter it in Settings.'}"
    still = [v for v in marker.get("saved") or [] if isinstance(v, str) and (environ.get(v) or "").strip()]
    if not still:
        return ""
    plural = "s" if len(still) > 1 else ""
    return (f"Roodini saved your {_names(still)} in its own key store. "
            f"You can remove the environment variable{plural}.")


_TOKEN_VALUE = re.compile(r'("hf_token"\s*:\s*)"(?:[^"\\]|\\.)*"')


def move_config_token(folder: str | Path, store: KeyStore | None = None) -> str:
    """Move a plain-text ``hf_token`` out of ``<folder>/config.json`` into the store: copy it in, read it back, then
    blank it in the file with every other byte unchanged. Returns "moved", "" (nothing to move) or a sentence saying
    why it stayed (no key store on this computer). Only this folder's file is changed: the folders of the versions
    before the rename are never touched."""
    folder = Path(folder)
    path = folder / "config.json"
    try:
        raw = path.read_bytes()
    except OSError:
        return ""
    bom = raw.startswith(b"\xef\xbb\xbf")
    try:
        text = raw.decode("utf-8-sig")
        data = json.loads(text)
    except (UnicodeDecodeError, ValueError, RecursionError):
        return ""
    token = data.get("hf_token") if isinstance(data, dict) else None
    if not isinstance(token, str) or not token.strip():
        return ""
    token = token.strip()
    if not valid_key(token):
        return "The Hugging Face key in config.json is not a valid key, so it was left there."
    store = store if store is not None else shared(folder)
    try:
        store.save(HUGGING_FACE, token)
    except KeyStoreError as err:
        return str(err)
    if store.get(HUGGING_FACE) != token:
        return "The key store did not keep the Hugging Face key, so it was left in config.json."
    wanted = dict(data, hf_token="")
    new = _TOKEN_VALUE.sub(lambda m: m.group(1) + '""', text)
    try:
        same = json.loads(new) == wanted
    except ValueError:
        same = False
    if not same:  # an unusual file (a duplicate key, say): write it again with the same values and order
        new = json.dumps(wanted, indent=2) + "\n"
    out = (b"\xef\xbb\xbf" if bom else b"") + new.encode("utf-8")
    fd, name = tempfile.mkstemp(prefix=".config.json.", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(out)
            file.flush()
            os.fsync(file.fileno())
        with contextlib.suppress(OSError):
            shutil.copymode(path, name)
        os.replace(name, path)
    except OSError:
        return "Roodini saved the Hugging Face key but could not blank it in config.json."
    finally:
        Path(name).unlink(missing_ok=True)
    return "moved"


def first_start(folder: str | Path) -> str:
    """The core's part of the first start: move a plain-text Hugging Face key into the store. Safe to call on every
    start and from every process (it does nothing once the key is out of config.json). Returns a line for the log."""
    state = move_config_token(folder)
    if state == "moved":
        return "keys: the Hugging Face key moved from config.json into the key store"
    return f"keys: the Hugging Face key stayed in config.json: {state}" if state else ""
