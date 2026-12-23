"""Settings for the desktop app. Change the app name, icon or update branch here only."""

APP_NAME = "PML CPO"
APP_FOLDER = "PML CPO"        # folder under %APPDATA% for settings and downloaded code
REPO = "Chimnho2003/FAU-MLA-PIC-Alignment"
UPDATE_BRANCH = "claude/project-thread-xga2wo"   # branch the app checks for new Python code
EXE_BUILD = 1                         # build number of this .exe; new code may need a higher one
PORT = 8765                           # same port as the browser version (run one at a time)
CHECK_SECONDS = 300                   # how often the app checks GitHub for new code
RELEASES_URL = f"https://github.com/{REPO}/releases"
ICON_RELATIVE = "assets/app.ico"      # placeholder icon, replaced when the logo is approved
# old settings file from the browser version, copied once if the new folder has no settings yet
LEGACY_USER_FILES = [
    r"D:\0. Google Drive Local\4. Obsidian\CPO\Software\FAU-MLA-PIC-Alignment\params\user.json",
]
RELEASE_TAG = "desktop-latest"        # GitHub release with the Setup, build.json
SETUP_NAME = "PML-CPO-Setup.exe"      # file name of the installer on that release
