"""A smaller frozen snapshot: N root entries of a snapshot, sampled in proportion by kind.

A kind is a root file's extension, or "folder". Every kind keeps at least one entry, so each
reader still has something to read. Folders are drawn only from those holding at most
MAX_FOLDER files, so no one folder outweighs the rest. The draw is seeded. Files are hard
links, so the subset costs no space and every path stays inside its root. Usage:
python3 -I subset.py SNAPSHOT_DIR DEST_DIR [N]   (SNAPSHOT_DIR holds snapshot/ and its manifest)
"""
import collections, datetime, json, os, random, sys
from pathlib import Path

N, MAX_FOLDER, SEED = 500, 100, 75


def kind(root, name):
    return "folder" if (root / name).is_dir() else (os.path.splitext(name)[1].lower() or "(none)")


def allocate(counts, n):
    """At least one of each kind, the rest in proportion by largest remainder."""
    share = {k: 1 for k in counts}
    left, total = n - len(counts), sum(c - 1 for c in counts.values())
    exact = {k: (counts[k] - 1) * left / total for k in counts}
    for k in counts:
        share[k] += int(exact[k])
    for k in sorted(counts, key=lambda k: exact[k] - int(exact[k]), reverse=True)[:n - sum(share.values())]:
        share[k] += 1
    return share


def main(src, dest, n):
    src, dest = Path(src).resolve(), Path(dest).resolve()
    root, manifest = src / "snapshot", json.loads((src / "snapshot-manifest.json").read_text())
    files_in = lambda d: sum(len(fs) for _, _, fs in os.walk(root / d))
    by_kind = collections.defaultdict(list)
    for name in sorted(os.listdir(root)):
        k = kind(root, name)
        if k != "folder" or files_in(name) <= MAX_FOLDER:
            by_kind[k].append(name)
    share = allocate({k: len(v) for k, v in by_kind.items()}, n)
    rng = random.Random(SEED)
    chosen = sorted(x for k in sorted(by_kind) for x in rng.sample(by_kind[k], share[k]))
    out = dest / "snapshot"
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    keep = {"files": {}, "directories": []}
    for name in chosen:
        for current, dirs, fs in os.walk(root / name):
            rel = Path(current).relative_to(root)
            (out / rel).mkdir(exist_ok=True)
            keep["directories"].append(str(rel))
            for f in fs:
                os.link(Path(current) / f, out / rel / f)
                keep["files"][str(rel / f)] = manifest["files"][str(rel / f)]
        if (root / name).is_file():
            os.link(root / name, out / name)
            keep["files"][name] = manifest["files"][name]
    sub = {**{k: v for k, v in manifest.items() if k not in ("files", "directories", "excluded", "snapshot")},
           "snapshot": str(out), "subset_of": str(root), "subset": {"root_entries": len(chosen), "seed": SEED,
           "max_folder_files": MAX_FOLDER, "made_at": datetime.datetime.now().astimezone().isoformat()},
           **keep, "excluded": []}
    (dest / "snapshot-manifest.json").write_text(json.dumps(sub, indent=2) + "\n")
    print(json.dumps({"root_entries": len(chosen), "files": len(sub["files"]), "folders": share.get("folder", 0),
                      "kinds": len(share), "bytes": sum(f["size"] for f in sub["files"].values())}))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else N)
