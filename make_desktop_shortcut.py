#!/usr/bin/env python3
"""Create a Desktop shortcut that opens the FAU/MLA/PIC viewer in its own window, with the logo as icon.

Run it by double-clicking "Create desktop shortcut.bat" in this folder.
The logo is read from your PC at run time and is not stored in git:
  - default: D:\\0. Google Drive Local\\0_Master_PhD\\Reports\\Template\\PML_logo.png
  - another file: pass its path, e.g. python make_desktop_shortcut.py "C:\\path\\logo.png"
Writes runtime\\app.ico (git-ignored). Needs Pillow (in requirements.txt).
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_LOGO = Path(r"D:\0. Google Drive Local\0_Master_PhD\Reports\Template\PML_logo.png")
ICON = ROOT / "runtime" / "app.ico"
NAME = "FAU MLA PIC Simulator"


def make_icon(logo, out):
    from PIL import Image
    im = Image.open(logo).convert("RGBA")
    side = max(im.size)
    square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    square.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
    out.parent.mkdir(parents=True, exist_ok=True)
    square.save(out, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return out


def window_python():
    """pythonw.exe next to python.exe: starts without a console window."""
    exe = Path(sys.executable)
    cand = exe.with_name("pythonw.exe")
    return str(cand) if cand.exists() else str(exe)


def desktop_folder():
    r = subprocess.run(["powershell", "-NoProfile", "-Command", "[Environment]::GetFolderPath('Desktop')"],
                       capture_output=True, text=True)
    return r.stdout.strip()


def make_shortcut(icon):
    lnk = Path(desktop_folder()) / f"{NAME}.lnk"
    script = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:FAUSC_LNK);"
              "$s.TargetPath=$env:FAUSC_TARGET;$s.Arguments=$env:FAUSC_ARGS;"
              "$s.WorkingDirectory=$env:FAUSC_CWD;$s.Description='FAU/MLA/PIC simulator';"
              "if ($env:FAUSC_ICON) { $s.IconLocation=$env:FAUSC_ICON };$s.Save()")
    env = dict(os.environ, FAUSC_LNK=str(lnk), FAUSC_TARGET=window_python(),
               FAUSC_ARGS=f'"{ROOT / "launcher.py"}" --window', FAUSC_CWD=str(ROOT),
               FAUSC_ICON=str(icon) if icon else "")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], env=env, check=True)
    return lnk


def main(argv):
    logo = Path(argv[1]) if len(argv) > 1 else DEFAULT_LOGO
    icon = None
    if logo.exists():
        icon = make_icon(logo, ICON)
        print("Icon made from", logo)
    else:
        print("Logo not found at", logo, "- shortcut will use the default icon.")
    lnk = make_shortcut(icon)
    print("Desktop shortcut created:", lnk)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
