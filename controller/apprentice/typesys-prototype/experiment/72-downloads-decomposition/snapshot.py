"""Freeze non-hidden regular Downloads files with APFS copy-on-write clones."""
import ctypes
import datetime
import json
import os
from pathlib import Path
import sys


def create(source, destination):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    destination.mkdir(mode=0o700, parents=True, exist_ok=False)
    root = destination / "snapshot"
    root.mkdir()
    clone = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True).clonefile
    clone.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
    clone.restype = ctypes.c_int
    manifest = {"source": str(source), "snapshot": str(root), "captured_at": datetime.datetime.now().astimezone().isoformat(),
                "files": {}, "excluded": [], "directories": []}
    for current, dirs, files in os.walk(source, followlinks=False):
        parent = Path(current)
        for name in list(dirs):
            path = parent / name
            if name.startswith(".") or path.is_symlink():
                manifest["excluded"].append(str(path.relative_to(source)))
                dirs.remove(name)
            else:
                relative = path.relative_to(source)
                (root / relative).mkdir()
                manifest["directories"].append(str(relative))
        for name in files:
            path = parent / name
            relative = str(path.relative_to(source))
            if name.startswith(".") or path.is_symlink() or not path.is_file():
                manifest["excluded"].append(relative)
                continue
            before = path.stat()
            if clone(os.fsencode(path), os.fsencode(root / relative), 0):
                raise OSError(ctypes.get_errno(), "clonefile failed", relative)
            after = path.stat()
            if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                raise RuntimeError(f"Source changed while cloning: {relative}")
            manifest["files"][relative] = {"size": before.st_size, "mtime": before.st_mtime,
                                           "birthtime": getattr(before, "st_birthtime", None)}
    (destination / "snapshot-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps({"snapshot": str(root), "files": len(manifest["files"]),
                      "directories": len(manifest["directories"]), "excluded": len(manifest["excluded"]),
                      "logical_bytes": sum(f["size"] for f in manifest["files"].values())}))
    return root


if __name__ == "__main__":
    create(sys.argv[1], sys.argv[2])
