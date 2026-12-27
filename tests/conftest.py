"""The MLA is hidden by default (params: mla.enabled = false). The older tests are about the MLA, so they run with a
copy of the default values that has it switched on. FAU-only behaviour is tested in test_fau_mode.py."""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from fau_pic_sim import params  # noqa: E402

_data = json.loads(params.DEFAULT_PATH.read_text(encoding="utf-8"))
_data["mla"]["enabled"]["value"] = True
params.DEFAULT_PATH = Path(tempfile.mkdtemp()) / "default.json"
params.DEFAULT_PATH.write_text(json.dumps(_data), encoding="utf-8")
