# PyInstaller spec: builds "dist/PML CPO/PML CPO.exe" (folder build, starts fast).
# Build (Windows):  python -m PyInstaller --noconfirm packaging/app.spec
import os

from PyInstaller.utils.hooks import collect_data_files

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))   # noqa: F821  (SPECPATH is set by PyInstaller)

datas = [
    (os.path.join(ROOT, "src"), "code/src"),
    (os.path.join(ROOT, "web"), "code/web"),
    (os.path.join(ROOT, "params"), "code/params"),
    (os.path.join(ROOT, "exe_build.txt"), "code"),
    (os.path.join(ROOT, "version.txt"), "code"),
    (os.path.join(ROOT, "assets"), "assets"),
]
datas += collect_data_files("webview")
# written by the Windows workflow: the code commit this build carries, and the build number
for name, dest in (("built_commit.txt", "code"), ("build_id.txt", ".")):
    if os.path.exists(os.path.join(ROOT, name)):
        datas.append((os.path.join(ROOT, name), dest))

a = Analysis(   # noqa: F821
    [os.path.join(ROOT, "packaging", "entry.py")],
    pathex=[ROOT],
    datas=datas,
    # the simulation is loaded from code/src at run time, so its libraries must be listed here
    hiddenimports=["numpy", "scipy", "scipy.io", "scipy.spatial", "scipy.ndimage",
                   "PIL.Image", "PIL.ImageDraw", "PIL.ImageFont", "fau_pic_sim"],
    excludes=["tkinter"],
)
pyz = PYZ(a.pure)   # noqa: F821
exe = EXE(          # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PML CPO",
    icon=os.path.join(ROOT, "assets", "app.ico"),
    console=False,
    disable_windowed_traceback=False,
)
coll = COLLECT(     # noqa: F821
    exe, a.binaries, a.datas, name="PML CPO",
)
