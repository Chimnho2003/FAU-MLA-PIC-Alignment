"""Code-only updates from GitHub for the desktop app. Standard library only, no GUI.

Downloads the branch as a zip (codeload.github.com) into <data>/versions/<short sha>.
Only the Python simulation and viewer (src, web, params) update this way.
If new code needs a newer .exe (exe_build.txt in the code), the update is refused with a message.
"""
import json
import shutil
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from . import config

UA = "pml-cpo-aligner-updater"


def _get(url, accept=None, timeout=20):
    headers = {"User-Agent": UA}
    if accept:
        headers["Accept"] = accept
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
        return r.read()


def remote_commit(branch=config.UPDATE_BRANCH, get=_get):
    data = json.loads(get(f"https://api.github.com/repos/{config.REPO}/commits/{branch}",
                          accept="application/vnd.github+json").decode("utf-8"))
    return data["sha"]


def required_exe_build(code_dir):
    try:
        return int((Path(code_dir) / "exe_build.txt").read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return 0


def load_state(data_dir):
    try:
        return json.loads((Path(data_dir) / "versions" / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"active": None, "bad": []}


def save_state(data_dir, state):
    d = Path(data_dir) / "versions"
    d.mkdir(parents=True, exist_ok=True)
    (d / "state.json").write_text(json.dumps(state, indent=1), encoding="utf-8")


def choose_code(bundled, data_dir, exe_build):
    """Downloaded code if it is active and this .exe can run it, else the code built into the .exe."""
    st = load_state(data_dir)
    if st.get("active"):
        cand = Path(data_dir) / "versions" / st["active"]
        if (cand / "src").is_dir() and required_exe_build(cand) <= exe_build:
            return cand
    return Path(bundled)


def commit_name(code_dir):
    """Short commit for a downloaded version, or 'built-in'."""
    p = Path(code_dir)
    return p.name if p.parent.name == "versions" else "built-in"


def download_code(sha, data_dir, get=_get):
    versions = Path(data_dir) / "versions"
    versions.mkdir(parents=True, exist_ok=True)
    dest = versions / sha[:7]
    if (dest / "src").is_dir():
        return dest
    tmp = Path(tempfile.mkdtemp(dir=str(versions)))
    try:
        zpath = tmp / "code.zip"
        zpath.write_bytes(get(f"https://codeload.github.com/{config.REPO}/zip/{sha}", timeout=120))
        with zipfile.ZipFile(zpath) as zf:
            zf.extractall(tmp / "x")
        top = next((tmp / "x").iterdir())
        if dest.exists():
            shutil.rmtree(dest)
        shutil.move(str(top), str(dest))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return dest


def check(bundled, data_dir, exe_build, get=_get):
    """One check. Returns (kind, value, sha):
    kind 'offline' (value = message), 'current' (value = None),
    'needs_exe' (value = message), 'update' (value = code dir)."""
    current = choose_code(bundled, data_dir, exe_build)
    try:
        sha = remote_commit(get=get)
    except (OSError, ValueError, KeyError) as e:
        return "offline", f"could not reach GitHub ({e}); running the current version", None
    st = load_state(data_dir)
    if sha[:7] == commit_name(current) or sha[:7] in st.get("bad", []):
        return "current", None, sha
    try:
        cand = download_code(sha, data_dir, get=get)
    except (OSError, zipfile.BadZipFile, StopIteration) as e:
        return "offline", f"download of {sha[:7]} failed ({e}); running the current version", sha
    need = required_exe_build(cand)
    if need > exe_build:
        return ("needs_exe",
                f"New code {sha[:7]} needs a newer program (build {need}, this one is {exe_build}). "
                f"Install the new Setup from {config.RELEASES_URL}. Still running {commit_name(current)}.",
                sha)
    return "update", cand, sha
