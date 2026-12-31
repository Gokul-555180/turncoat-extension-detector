"""Builds good and deliberately bad ZIP files for the tests."""

import io
import json
import struct
import warnings
import zipfile
from pathlib import Path

from backend import config

SAMPLES = config.PROJECT_ROOT / "samples"
MANIFEST = {"manifest_version": 3, "name": "Test", "version": "1.0"}


def make_zip(*entries, manifest=MANIFEST, method=zipfile.ZIP_DEFLATED) -> bytes:
    """Zip a manifest and any (name or ZipInfo, content) entries."""
    buffer = io.BytesIO()
    with warnings.catch_warnings(), zipfile.ZipFile(buffer, "w", method) as archive:
        warnings.simplefilter("ignore")  # duplicate names are deliberate
        if manifest is not None:
            archive.writestr("manifest.json", json.dumps(manifest))
        for name, content in entries:
            archive.writestr(name, content)
    return buffer.getvalue()


def sample_zip(name: str) -> bytes:
    files = sorted((SAMPLES / name).iterdir())
    return make_zip(*((f.name, f.read_bytes()) for f in files), manifest=None)


def special_entry(name: str, unix_type: int) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name)
    info.create_system = 3  # Unix
    info.external_attr = (unix_type | 0o777) << 16
    return info


def renamed(data: bytes, old: str, new: str) -> bytes:
    """Swap a name of equal length, for names zipfile would not write."""
    assert len(old) == len(new) and data.count(old.encode()) == 2
    return data.replace(old.encode(), new.encode())


def with_flag(data: bytes, flag: int) -> bytes:
    """Set a flag on the first entry, in both of its headers."""
    changed = bytearray(data)
    for signature, offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        position = data.index(signature) + offset
        value = struct.unpack_from("<H", data, position)[0]
        struct.pack_into("<H", changed, position, value | flag)
    return bytes(changed)


def with_stated_size(data: bytes, name: str, size: int) -> bytes:
    """Make the index lie about how large an entry is once unpacked."""
    changed = bytearray(data)
    index_name = data.rindex(name.encode())
    struct.pack_into("<L", changed, index_name - 46 + 24, size)
    return bytes(changed)


def with_hidden_data(data: bytes, hidden: bytes) -> bytes:
    """Put bytes between the last entry and the index, and fix the offset."""
    start = data.index(b"PK\x01\x02")
    changed = bytearray(data[:start] + hidden + data[start:])
    struct.pack_into("<L", changed, len(changed) - 6, start + len(hidden))
    return bytes(changed)


def write(folder: Path, data: bytes) -> Path:
    path = folder / "test.zip"
    path.write_bytes(data)
    return path
