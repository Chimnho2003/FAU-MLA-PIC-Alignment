"""Version numbers, folder names and the cleanup of old downloads. Standard library only.

The number lives in one place: version.txt in the root of the simulation code ("1.10" -> "v1.10"),
raised with every push to the update branch. Downloaded code is kept in <data>/versions/<number>,
with its commit in commit.txt. Only the running version and the one before it are kept.
"""
import os
import re
import shutil
import time
from pathlib import Path

# the versions from before version.txt existed, by commit
KNOWN = {"edd4d6a": "v1.1", "b408e2b": "v1.2", "516f9bd": "v1.3", "a36d841": "v1.4", "a63c195": "v1.5",
         "95faa16": "v1.6", "8420f9c": "v1.7", "e6da41a": "v1.8", "eb55280": "v1.9"}

SHA_NAME = re.compile(r"[0-9a-f]{7}")
NUMBER = re.compile(r"\d+\.\d+")
# only folders with such names are ever deleted: old downloads, unfinished downloads, half deleted folders
OURS = re.compile(r"[0-9a-f]{7}|v\d+\.\d+( \(\d+\))?|tmp[a-z0-9_]{8}|\.old-.*")


def _read(path):
    try:
        return Path(path).read_text(encoding="utf-8-sig").strip()
    except (OSError, UnicodeError):
        return ""


def commit_name(code_dir):
    """Short commit of the code in this folder."""
    p = Path(code_dir)
    saved = _read(p / "commit.txt") or _read(p / "built_commit.txt")
    if saved:
        return saved[:7]
    return p.name if p.parent.name == "versions" else "built-in"


def version_name(code_dir):
    """What the user sees: "v1.10". The commit only if the code has no number at all."""
    number = _read(Path(code_dir) / "version.txt")
    if NUMBER.fullmatch(number):
        return "v" + number
    commit = commit_name(code_dir)
    return KNOWN.get(commit, commit)


def number(label):
    """(1, 10) for "v1.10", so that it sorts after "v1.9". None if the label is not a number."""
    m = re.fullmatch(r"v(\d+)\.(\d+)", label)
    return (int(m[1]), int(m[2])) if m else None


def folders(data_dir):
    """Our own folders under <data>/versions. Links and junctions are left alone."""
    root = Path(data_dir) / "versions"
    isjunction = getattr(os.path, "isjunction", lambda p: False)
    try:
        entries = list(root.iterdir())
    except OSError:
        return []
    return [p for p in entries
            if OURS.fullmatch(p.name) and p.is_dir() and not p.is_symlink() and not isjunction(p)]


def find(data_dir, commit):
    """The complete download of this commit, or None."""
    for p in folders(data_dir):
        if not p.name.startswith(("tmp", ".")) and commit_name(p) == commit[:7] and (p / "src").is_dir():
            return p
    return None


def free_name(data_dir, name):
    root = Path(data_dir) / "versions"
    candidate, n = name, 2
    while (root / candidate).exists():
        candidate, n = f"{name} ({n})", n + 1
    return root / candidate


def rename_old_names(data_dir, state):
    """Folders named by commit (made by older programs) get their number. Updates `state` in place.
    A folder that is in use keeps its old name, which still works."""
    for p in folders(data_dir):
        if not SHA_NAME.fullmatch(p.name) or not (p / "src").is_dir():
            continue
        label = version_name(p)
        if label == p.name:
            continue
        try:
            (p / "commit.txt").write_text(p.name + "\n", encoding="ascii")
            dest = free_name(data_dir, label)
            p.rename(dest)
        except OSError as e:
            print("folder not renamed:", p.name, e)
            continue
        for key in ("active", "previous"):
            if state.get(key) == p.name:
                state[key] = dest.name


def cleanup(data_dir, keep):
    """Delete our folders except the names in `keep`. A folder in use stays whole and is tried again later."""
    for p in folders(data_dir):
        if p.name in keep:
            continue
        try:
            if not p.name.startswith(".old-"):
                # rename first: it fails as a whole if a file is open, so nothing is left half deleted
                p = p.rename(p.with_name(f".old-{p.name}-{time.time_ns()}"))
        except OSError as e:
            print("old version still in use, kept:", p.name, e)
            continue
        shutil.rmtree(p, ignore_errors=True)
