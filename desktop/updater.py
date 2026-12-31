"""Updates from GitHub for the desktop app. Standard library only, no GUI.

1. Code: the branch is downloaded as a zip (codeload.github.com) into <data>/versions/<short sha>.
   Only the Python simulation and viewer (src, web, params) update this way.
   If that code needs a newer program (exe_build.txt), the code is not used.
2. Program: the release "desktop-latest" has build.json (build number, Setup file name, sha256).
   When its build is newer than this program, the Setup is downloaded, its sha256 is checked,
   and the app offers "Update now". Nothing runs until the user clicks.

Certificates: Windows itself verifies them (see main.use_windows_certificates). If that still gives a
certificate error, the download is tried through PowerShell. Verification stays on in both.
"""
import hashlib
import json
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from . import config, versions
from .versions import commit_name, version_name

UA = "pml-cpo-aligner-updater"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _is_ssl_error(e):
    return isinstance(e, ssl.SSLError) or (isinstance(e, urllib.error.URLError) and isinstance(e.reason, ssl.SSLError))


def _get_urllib(url, accept, timeout):
    headers = {"User-Agent": UA}
    if accept:
        headers["Accept"] = accept
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
        return r.read()


def _get_powershell(url, accept, timeout):
    """Windows only: Invoke-WebRequest uses the Windows certificate store and its TLS settings."""
    fd, tmp = tempfile.mkstemp(suffix=".download")
    os.close(fd)
    script = ("[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12;"
              "$h = @{ 'User-Agent' = $env:PS_UA };"
              "if ($env:PS_ACCEPT) { $h['Accept'] = $env:PS_ACCEPT };"
              "Invoke-WebRequest -UseBasicParsing -Headers $h -Uri $env:PS_URL -OutFile $env:PS_OUT")
    env = dict(os.environ, PS_UA=UA, PS_ACCEPT=accept or "", PS_URL=url, PS_OUT=tmp)
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                           env=env, capture_output=True, text=True, timeout=max(60, timeout * 6),
                           creationflags=NO_WINDOW)
        if r.returncode:
            raise OSError(f"PowerShell download failed: {(r.stderr or r.stdout).strip()[-300:]}")
        return Path(tmp).read_bytes()
    finally:
        Path(tmp).unlink(missing_ok=True)


def _get(url, accept=None, timeout=20):
    if sys.platform == "win32" and os.environ.get("FAU_PIC_FORCE_POWERSHELL"):   # tests
        return _get_powershell(url, accept, timeout)
    try:
        return _get_urllib(url, accept, timeout)
    except (OSError, ssl.SSLError) as e:
        if sys.platform == "win32" and _is_ssl_error(e):
            return _get_powershell(url, accept, timeout)
        raise


def remote_commit(branch=None, get=_get):
    branch = branch or os.environ.get("FAU_PIC_UPDATE_REF") or config.UPDATE_BRANCH   # ref override: tests only
    data = json.loads(get(f"https://api.github.com/repos/{config.REPO}/commits/{branch}",
                          accept="application/vnd.github+json").decode("utf-8"))
    return data["sha"]


def tests_passed(sha, get=_get):
    """True when GitHub's automatic test (.github/workflows/tests.yml, job "tests") passed for this commit."""
    data = json.loads(get(f"https://api.github.com/repos/{config.REPO}/commits/{sha}/check-runs?check_name=tests",
                          accept="application/vnd.github+json").decode("utf-8"))
    runs = [r for r in data.get("check_runs", [])
            if r.get("name") == "tests" and (r.get("app") or {}).get("slug") == "github-actions"]
    return bool(runs) and all(r.get("status") == "completed" and r.get("conclusion") == "success" for r in runs)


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


def choose_code(bundled, data_dir, exe_build, build_id=0):
    """Downloaded code if it is active and this program can run it, else the code built into the program.
    Code downloaded by an older program build is skipped: the newer program carries newer code."""
    st = load_state(data_dir)
    if st.get("active") and st.get("build", 0) >= build_id:
        cand = Path(data_dir) / "versions" / st["active"]
        if (cand / "src").is_dir() and required_exe_build(cand) <= exe_build:
            return cand
    return Path(bundled)


def settle(data_dir, build_id, bundled):
    """Start of the program. Returns the saved state, brought up to date:
    old folder names get numbers, and after a program update the old download becomes "the one before"."""
    st = load_state(data_dir)
    if st.get("active") and st.get("build", 0) < build_id:
        before = Path(data_dir) / "versions" / st["active"]
        if commit_name(before) == commit_name(bundled):
            # the old program had already downloaded this program's code: the one before it is an older folder
            older = [p for p in versions.folders(data_dir) if commit_name(p) != commit_name(bundled)
                     and versions.number(version_name(p)) and (p / "src").is_dir()]
            older.sort(key=lambda p: versions.number(version_name(p)))
            st["active"] = older[-1].name if older else None
        st["previous"], st["active"], st["build"] = st["active"], None, build_id
    versions.rename_old_names(data_dir, st)
    if (Path(data_dir) / "versions").is_dir():
        save_state(data_dir, st)
    return st


def cleanup(data_dir):
    """Keep the running version and the one before it. Call only after the running one has started."""
    st = load_state(data_dir)
    versions.cleanup(data_dir, {st.get("active"), st.get("previous")})


def download_code(sha, data_dir, get=_get):
    have = versions.find(data_dir, sha)
    if have:
        return have
    root = Path(data_dir) / "versions"
    root.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(dir=str(root)))
    try:
        zpath = tmp / "code.zip"
        zpath.write_bytes(get(f"https://codeload.github.com/{config.REPO}/zip/{sha}", timeout=120))
        with zipfile.ZipFile(zpath) as zf:
            zf.extractall(tmp / "x")
        top = next((tmp / "x").iterdir())
        (top / "commit.txt").write_text(sha[:7] + "\n", encoding="ascii")
        label = version_name(top)
        dest = versions.free_name(data_dir, label)
        top.rename(dest)      # one step: the folder is there whole, or not at all
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return dest


def check(bundled, data_dir, exe_build, build_id=0, get=_get):
    """One code check. Returns (kind, value, sha):
    kind 'offline' (value = message), 'current' (value = None), 'held' (value = message: not tested yet or failed),
    'needs_exe' (value = message), 'update' (value = code dir)."""
    current = choose_code(bundled, data_dir, exe_build, build_id)
    try:
        sha = remote_commit(get=get)
    except (OSError, ValueError, KeyError) as e:
        return "offline", f"could not reach GitHub ({e}); running the current version", None
    st = load_state(data_dir)
    if sha[:7] == commit_name(current) or sha[:7] in st.get("bad", []):
        return "current", None, sha
    if not os.environ.get("FAU_PIC_UPDATE_REF"):          # tests of the program use old commits that had no test run
        try:
            passed = tests_passed(sha, get=get)
        except (OSError, ValueError, AttributeError) as e:
            return "offline", f"could not read the test result ({e}); running {version_name(current)}", sha
        if not passed:
            return "held", f"a new version has not passed its tests yet; running {version_name(current)}", sha
    try:
        cand = download_code(sha, data_dir, get=get)
    except (OSError, zipfile.BadZipFile, StopIteration) as e:
        return "offline", f"download of the new version failed ({e}); running {version_name(current)}", sha
    need = required_exe_build(cand)
    if need > exe_build:
        return ("needs_exe",
                f"{version_name(cand)} needs a newer program (build {need}, this one is {exe_build}). "
                f"Update the program from {config.RELEASES_URL}. Still running {version_name(current)}.",
                sha)
    return "update", cand, sha


# ---- program (Setup.exe) updates ----

def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _release_url():
    test = os.environ.get("FAU_PIC_RELEASE_API", "")
    if test.startswith("http://127.0.0.1:"):   # tests only: a release served by this same computer
        return test
    return f"https://api.github.com/repos/{config.REPO}/releases/tags/{config.RELEASE_TAG}"


def installer_offer(build_id, data_dir, get=_get):
    """Newer program on the release? Returns (setup_path, build, sha256, version) after the sha256 check, or None.
    Raises OSError on network trouble or a wrong checksum; the caller keeps running."""
    rel = json.loads(get(_release_url(), accept="application/vnd.github+json").decode("utf-8"))
    assets = {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])}
    if "build.json" not in assets or config.SETUP_NAME not in assets:
        return None
    man = json.loads(get(assets["build.json"]).decode("utf-8"))
    build, want = int(man["build"]), man["sha256"].lower()
    if build <= int(build_id):
        return None
    version = str(man.get("version") or "")
    updates = Path(data_dir) / "updates"
    updates.mkdir(parents=True, exist_ok=True)
    setup = updates / config.SETUP_NAME
    if setup.exists() and file_sha256(setup) == want:
        return setup, build, want, version
    blob = get(assets[config.SETUP_NAME], timeout=300)
    digest = hashlib.sha256(blob).hexdigest()
    if digest != want:
        raise OSError(f"Setup download failed the sha256 check (got {digest[:12]}, expected {want[:12]})")
    setup.write_bytes(blob)
    return setup, build, want, version
