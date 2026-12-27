"""Run every tests/test_*.py as its own process, a few at a time. Exit code 1 if any file fails.
pytest, not unittest: the simulation's tests/conftest.py sets their default values."""
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def one(path):
    t0 = time.time()
    # one maths thread each, so parallel files do not fight for the same cores
    env = dict(os.environ, PYTHONPATH=f"{ROOT / 'src'}{os.pathsep}{ROOT}", OMP_NUM_THREADS="1",
               OPENBLAS_NUM_THREADS="1")
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", str(path.relative_to(ROOT))], cwd=ROOT, env=env,
                       capture_output=True, text=True)
    return path.name, r.returncode, time.time() - t0, r.stdout + r.stderr


def main():
    files = sorted((ROOT / "tests").glob("test_*.py"))
    failed = []
    with ThreadPoolExecutor(os.cpu_count() or 2) as pool:
        for name, code, seconds, text in pool.map(one, files):
            print(f"{'ok  ' if code == 0 else 'FAIL'} {name} {seconds:.0f} s  {text.strip().splitlines()[-1]}", flush=True)
            if code:
                failed.append(name)
                print(text)
    print(f"{len(files) - len(failed)} of {len(files)} test files passed")
    return 1 if failed or not files else 0


if __name__ == "__main__":
    sys.exit(main())
