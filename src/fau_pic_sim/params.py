"""Load editable parameters. Each entry carries value, unit, source and tag.

Tags:
  sourced - taken from the project notes or a cited document
  verify  - literature value, not yet checked against a primary source
  guess   - my assumption; change it when real data arrives
"""

import json
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "params" / "default.json"


class Params:
    def __init__(self, data):
        self._data = data

    @classmethod
    def load(cls, path=None):
        path = Path(path) if path else DEFAULT_PATH
        with open(path, encoding="utf-8") as f:
            return cls(json.load(f))

    def entry(self, *keys):
        node = self._data
        for k in keys:
            node = node[k]
        return node

    def value(self, *keys):
        return self.entry(*keys)["value"]

    def set_value(self, *keys, value):
        """Change one value in memory (used by the app). Tag is kept as-is."""
        self.entry(*keys)["value"] = value

    def unverified(self):
        """List every entry that is not sourced, so the user sees what to check."""
        out = []

        def walk(node, path):
            if isinstance(node, dict):
                if "value" in node and "tag" in node:
                    if node["tag"] != "sourced":
                        out.append(("/".join(path), node["value"], node["tag"], node["source"]))
                    return
                for k, v in node.items():
                    if not k.startswith("_"):
                        walk(v, path + [k])

        walk(self._data, [])
        return out

    def to_dict(self):
        return json.loads(json.dumps(self._data))
