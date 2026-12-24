"""The installed program carries only the libraries listed in packaging/app.spec, because the simulation code
is loaded at run time. Every library that code imports must be listed, or a button fails only in the .exe."""
import ast
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def imported_modules(folder):
    found = set()
    for path in folder.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                found.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                found.add(node.module)
                if node.module in ("PIL", "scipy"):     # "from PIL import ImageDraw" is a module of its own
                    found.update(f"{node.module}.{a.name}" for a in node.names)
    return found


class TestSpec(unittest.TestCase):
    def test_every_library_of_the_simulation_is_packed(self):
        spec = (ROOT / "packaging" / "app.spec").read_text(encoding="utf-8")
        listed = set(re.findall(r'"([\w.]+)"', spec.split("hiddenimports=[", 1)[1].split("]", 1)[0]))
        missing = sorted(m for m in imported_modules(ROOT / "src")
                         if m.split(".")[0] not in sys.stdlib_module_names and m != "PIL" and m not in listed)
        self.assertEqual(missing, [], "add these to hiddenimports in packaging/app.spec")


if __name__ == "__main__":
    unittest.main()
