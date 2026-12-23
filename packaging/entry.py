"""Entry point for PyInstaller. Same program as `python -m desktop.main`."""
import sys
from pathlib import Path

# when run from source, make the repo root importable
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from desktop.main import run  # noqa: E402

if __name__ == "__main__":
    run()
