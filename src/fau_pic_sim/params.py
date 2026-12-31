"""Load editable parameters. Each entry carries value, unit, source and tag.

Tags:
  sourced - taken from the project notes or a cited document
  verify  - literature value, not yet checked against a primary source
  guess   - my assumption; change it when real data arrives
"""

import json
import math
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "params" / "default.json"


class InputError(ValueError):
    """A part value that cannot work. The message is shown to the user as it is."""


# (section, key) -> (kind, lowest, highest). "count": whole number. "above": greater than lowest. "from": lowest or more.
_ABOVE = ("above", 0, None)
_FROM0 = ("from", 0, None)
RULES = {
    ("wavelength_nm",): _ABOVE,
    ("sampling", "seed"): ("count", 0, None),
    ("pic", "waveguide_count"): ("count", 1, 256), ("mla", "lens_count"): ("count", 1, 256),
    ("fau", "fiber_count"): ("count", 1, 256),
    **{("pic", k): _ABOVE for k in ("mode_field_um", "channel_pitch_um", "core_height_um", "waveguide_width_um",
                                    "waveguide_height_um", "waveguide_facet_width_um", "chip_thickness_um",
                                    "chip_length_um", "chip_width_um", "facet_length_um")},
    **{("pic", k): _FROM0 for k in ("ledge_width_um", "waveguide_taper_length_um", "lower_cladding_um", "core_error_um",
                                    "roughness_Sq_nm")},
    **{("mla", k): _ABOVE for k in ("lens_pitch_um", "lens_base_diameter_um", "lens_sag_um", "lens_radius_um",
                                    "lens_focal_length_1550_um", "substrate_thickness_um", "plate_height_um")},
    **{("mla", k): _FROM0 for k in ("gap_to_pic_um", "pair_gap_um", "core_error_um", "lens_roughness_Ra_nm",
                                    "substrate_roughness_Sq_nm")},
    **{("fau", k): _ABOVE for k in ("pitch_um", "cladding_diameter_um", "core_diameter_um", "block_length_um",
                                    "block_height_um")},
    **{("fau", k): _FROM0 for k in ("gap_to_pic_um", "gap_to_mla_um", "core_error_um", "roughness_Ra_nm",
                                    "block_margin_um")},
}
_SECTION = {"pic": "PIC", "mla": "MLA", "fau": "FAU", "sampling": "Points"}


def _label(keys):
    name = keys[-1]
    unit = ""
    for u in ("um", "nm"):
        if name.endswith("_" + u):
            name, unit = name[:-3], f" ({u})"
    name = {"mode_field": "light spot at the facet", "lens_focal_length_1550": "lens focal length"}.get(name, name)
    name = name.replace("_", " ")
    return (_SECTION[keys[0]] + ": " if keys[0] in _SECTION else "") + name[:1].upper() + name[1:] + unit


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

    def validate(self):
        """Raise InputError for the first value that is missing or cannot work."""
        for keys, (kind, low, high) in RULES.items():
            try:
                v = self.value(*keys)
            except (KeyError, TypeError):
                raise InputError(f"{_label(keys)}: value is missing") from None
            if v is None or v == "":
                raise InputError(f"{_label(keys)}: value is missing")
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                raise InputError(f"{_label(keys)}: must be a number")
            if kind == "count":
                if v != int(v) or v < low or (high is not None and v > high):
                    raise InputError(f"{_label(keys)}: must be a whole number, {low} or more"
                                     + (f", {high} at most" if high else ""))
            elif kind == "above" and v <= low:
                raise InputError(f"{_label(keys)}: must be above {low}")
            elif kind == "from" and v < low:
                raise InputError(f"{_label(keys)}: must be {low} or more")
        r, d = self.value("mla", "lens_radius_um"), self.value("mla", "lens_base_diameter_um")
        if r <= d / 2:
            raise InputError("MLA: Lens radius (um) must be more than half the lens base diameter")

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
