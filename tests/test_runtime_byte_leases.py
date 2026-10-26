import ctypes
import json
import os
import py_compile
from ctypes import wintypes as w

import pytest

from scripts.stable_entry import RuntimeVerifier, prepare_verifier
from scripts.stable_install import files

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows byte verification and sharing leases")


def basic_info(path, value=None):
    class Basic(ctypes.Structure):
        _fields_ = [
            ("created", ctypes.c_longlong),
            ("accessed", ctypes.c_longlong),
            ("written", ctypes.c_longlong),
            ("changed", ctypes.c_longlong),
            ("attributes", w.DWORD),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes, kernel.CreateFileW.restype = (
        [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE],
        w.HANDLE,
    )
    kernel.GetFileInformationByHandleEx.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
    kernel.GetFileInformationByHandleEx.restype = w.BOOL
    kernel.SetFileInformationByHandle.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
    kernel.SetFileInformationByHandle.restype = w.BOOL
    kernel.CloseHandle.argtypes = [w.HANDLE]
    h = kernel.CreateFileW(str(path), 0x180, 7, None, 3, 0, None)
    if h == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        record = Basic()
        if value is not None:
            for k, v in value.items():
                setattr(record, k, v)
            if not kernel.SetFileInformationByHandle(h, 0, ctypes.byref(record), ctypes.sizeof(record)):
                raise ctypes.WinError(ctypes.get_last_error())
        if not kernel.GetFileInformationByHandleEx(h, 0, ctypes.byref(record), ctypes.sizeof(record)):
            raise ctypes.WinError(ctypes.get_last_error())
        return {k: getattr(record, k) for k, _ in Basic._fields_}
    finally:
        kernel.CloseHandle(h)


def test_forged_nt_metadata_never_authorizes_changed_code(tmp_path):
    source = tmp_path / "fixture.py"
    source.write_bytes(b'VALUE = "original"\n')
    record = files(tmp_path)
    before = basic_info(source)
    old = source.stat()
    source.write_bytes(b'VALUE = "modified"\n')
    restored = basic_info(source, before)
    assert source.stat().st_ino == old.st_ino and source.stat().st_size == old.st_size
    # Retain whether this OS restored ChangeTime as requested. The byte gate is
    # authoritative even if EVERY metadata field was successfully forged.
    (tmp_path / "nt-metadata-proof.json").write_text(
        json.dumps({"before": before, "restored": restored, "all_equal": before == restored})
    )
    verifier = RuntimeVerifier([(tmp_path, record)])
    try:
        with pytest.raises(ValueError, match="SHA-256"):
            verifier.find_spec("fixture", [str(tmp_path)])
    finally:
        verifier.close()


def test_scan_to_load_writer_and_replacement_are_blocked(tmp_path):
    source = tmp_path / "fixture.py"
    source.write_bytes(b'VALUE = "original"\n')
    replacement = tmp_path / "replacement.py"
    replacement.write_bytes(b'VALUE = "modified"\n')
    verifier = RuntimeVerifier([(tmp_path, files(tmp_path))])
    try:
        spec = verifier.find_spec("fixture", [str(tmp_path)])
        with pytest.raises(OSError):
            source.write_bytes(b'VALUE = "modified"\n')
        with pytest.raises(OSError):
            os.replace(replacement, source)
        namespace = {}
        exec(spec.loader.get_code("fixture"), namespace)
        assert namespace["VALUE"] == "original"
    finally:
        verifier.close()
    source.write_bytes(b'VALUE = "modified"\n')


def test_hardlinked_and_new_unlisted_code_origins_refuse(tmp_path):
    source = tmp_path / "fixture.py"
    source.write_bytes(b"VALUE=1\n")
    record = files(tmp_path)
    outside = tmp_path.parent / (tmp_path.name + "-hardlink.py")
    os.link(source, outside)
    verifier = RuntimeVerifier([(tmp_path, record)])
    try:
        with pytest.raises(ValueError, match="Hard-linked"):
            verifier.find_spec("fixture", [str(tmp_path)])
    finally:
        verifier.close()
        outside.unlink()
    (tmp_path / "unlisted.py").write_bytes(b'raise AssertionError("must not execute")\n')
    verifier = RuntimeVerifier([(tmp_path, record)])
    try:
        with pytest.raises(ValueError, match="outside"):
            verifier.find_spec("unlisted", [str(tmp_path)])
    finally:
        verifier.close()


def test_native_companion_bytes_are_checked_before_third_party_hooks(tmp_path):
    native = tmp_path / "pywin32_system32" / "fixture.dll"
    native.parent.mkdir()
    native.write_bytes(b"original")
    record = files(tmp_path)
    native.write_bytes(b"modified")
    with pytest.raises(ValueError, match="SHA-256"):
        prepare_verifier(
            {"roots": [(tmp_path, record)], "controls": [], "app_files": [], "python": tmp_path / "Python"}
        )


def test_unused_cad_native_assets_are_deferred_until_package_code_can_use_them(tmp_path):
    package = tmp_path / "cadfixture"
    package.mkdir()
    (package / "__init__.py").write_bytes(b"VALUE=1\n")
    companions = tmp_path / "cadfixture.libs"
    companions.mkdir()
    native = companions / "fixture.dll"
    native.write_bytes(b"original")
    record = files(tmp_path)
    native.write_bytes(b"modified")
    verifier = prepare_verifier(
        {"roots": [(tmp_path, record)], "controls": [], "app_files": [], "python": tmp_path / "Python"}
    )
    try:
        with pytest.raises(ValueError, match="SHA-256"):
            verifier.find_spec("cadfixture", [str(tmp_path)])
    finally:
        verifier.close()


def test_failed_package_asset_check_cannot_be_skipped_on_second_import(tmp_path):
    package = tmp_path / "fixture_package"
    package.mkdir()
    (package / "__init__.py").write_bytes(b"VALUE=1\n")
    asset = package / "settings.dat"
    asset.write_bytes(b"original")
    verifier = RuntimeVerifier([(tmp_path, files(tmp_path))])
    asset.write_bytes(b"modified")
    try:
        for _ in range(2):
            with pytest.raises(ValueError, match="SHA-256"):
                verifier.find_spec("fixture_package", [str(tmp_path)])
        assert not verifier.packages
    finally:
        verifier.close()


def test_only_reviewed_checked_hash_bytecode_can_execute(tmp_path):
    source = tmp_path / "fixture.py"
    source.write_bytes(b'VALUE = "original"\n')
    # An injected cache can have the right source header and different code.
    cache = py_compile.compile(str(source), invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)
    reviewed = files(tmp_path)
    verifier = RuntimeVerifier([(tmp_path, reviewed)])
    try:
        spec = verifier.find_spec("fixture", [str(tmp_path)])
        namespace = {}
        exec(spec.loader.get_code("fixture"), namespace)
        assert namespace["VALUE"] == "original"
    finally:
        verifier.close()
    from pathlib import Path

    path = Path(cache)
    raw = path.read_bytes()
    path.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
    verifier = RuntimeVerifier([(tmp_path, reviewed)])
    try:
        spec = verifier.find_spec("fixture", [str(tmp_path)])
        with pytest.raises(ValueError, match="SHA-256"):
            spec.loader.get_code("fixture")
    finally:
        verifier.close()
    # A cache absent from the manifest is ignored, never treated as authority.
    verifier = RuntimeVerifier([(tmp_path, {"fixture.py": reviewed["fixture.py"]})])
    try:
        spec = verifier.find_spec("fixture", [str(tmp_path)])
        namespace = {}
        exec(spec.loader.get_code("fixture"), namespace)
        assert namespace["VALUE"] == "original"
    finally:
        verifier.close()
