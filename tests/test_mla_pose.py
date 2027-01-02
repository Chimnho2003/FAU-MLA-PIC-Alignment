"""Find the first MLA in 3D from one simulated DHM image (mla_pose.py)."""
import numpy as np
import pytest

from fau_pic_sim import axes, mla_pose, mla_wave
from fau_pic_sim.params import Params

TRUE = dict(x=1.5, y=-2.5, z=-3.0, p=0.1, yw=0.15, r=0.05)      # model frame, as the page sends it


@pytest.fixture(scope="module")
def case():
    p = Params.load()
    p.set_value("mla", "enabled", value=True)
    mod = mla_pose.load_model(p)
    assert mod is not None, "the stored wave model for the default values is missing: build it with mla_wave.build"
    truth = {"mla": dict(TRUE), "pic": dict(mla_pose.ZERO)}
    field, y, x = mla_pose.example(p, mod, truth["mla"], truth["pic"])
    return p, mod, field, y, x, truth


def rows(result):
    return {r["key"]: r for r in result["rows"]}


def test_found_against_true_position(case):
    p, mod, field, y, x, truth = case
    out = mla_pose.solve(p, mod, field, y, x, true_pose=truth)
    r = rows(out)
    assert out["lenses"] == 4 and out["simulated"]
    for key, tol in (("x", 0.8), ("y", 0.6), ("z", 0.05), ("p", 0.01), ("yw", 0.01), ("r", 0.2)):
        assert abs(r[key]["found"] - r[key]["true"]) < tol, key
    assert out["verdict"] == "FAIL"                      # truly 2.9 um sideways: outside 1.44 um
    assert any("ASSUMED" in w for w in out["warnings"])


def test_file_gives_the_same_result_and_depth_is_not_confirmed(case):
    p, mod, field, y, x, truth = case
    f2, y2, x2 = mla_pose.from_mat(p, mla_pose.to_mat(p, field, y, x))
    out = mla_pose.solve(p, mod, f2, y2, x2)
    r = rows(out)
    assert not out["simulated"] and r["x"]["true"] is None
    assert abs(r["z"]["found"] - axes.pose_to_user(TRUE, "mla")["z"]) < 0.4
    assert r["x"]["state"] == "NOT CONFIRMED" and out["verdict"] == "FAIL"


def test_whole_pitch_offset_is_seen(case):
    p, mod, *_ = case
    truth = {"mla": dict(mla_pose.ZERO, y=127.0), "pic": dict(mla_pose.ZERO)}
    field, y, x = mla_pose.example(p, mod, truth["mla"], truth["pic"])
    out = mla_pose.solve(p, mod, field, y, x, true_pose=truth)
    assert abs(rows(out)["y"]["found"] - 127.0) < 1.0
    assert any("whole lens pitch" in w for w in out["warnings"])


def test_wrong_file_is_refused(case):
    with pytest.raises(ValueError):
        mla_pose.from_mat(case[0], b"not a matlab file")


def test_stored_model_follows_the_part_values():
    p = Params.load()
    before = mla_wave.key(mla_wave.spec(p))
    p.set_value("mla", "lens_n_1310", value=1.56)
    assert mla_wave.key(mla_wave.spec(p)) != before
