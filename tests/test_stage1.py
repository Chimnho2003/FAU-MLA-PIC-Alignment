"""Stage 1 checks. Run: PYTHONPATH=src python -m unittest discover -s tests"""

import math
import unittest

import numpy as np

from fau_pic_sim import geometry
from fau_pic_sim.params import Params


class Stage1(unittest.TestCase):
    def setUp(self):
        self.p = Params.load()
        self.rng = np.random.default_rng(0)

    def test_roughness_sigma_matches_target(self):
        # Ideal top surface sampled with noise: std of z should equal Sq (1.9 nm)
        p = self.p
        pts, nrm, lab = geometry.pic_cloud(p, self.rng, density=0.2, noise=True)
        top = pts[lab == geometry.LABEL_PIC_TOP]
        sq_nm = top[:, 2].std() * 1000.0
        self.assertAlmostEqual(sq_nm, p.value("pic", "roughness_Sq_nm"), delta=0.1)

    def test_ideal_surfaces_are_exact(self):
        pts, nrm, lab = geometry.pic_cloud(self.p, self.rng, density=0.05, noise=False)
        top = pts[lab == geometry.LABEL_PIC_TOP]
        self.assertTrue(np.allclose(top[:, 2], 0.0))

    def test_normals_are_unit(self):
        for cloud in (
            geometry.pic_cloud(self.p, self.rng, density=0.02),
            geometry.fau_cloud(self.p, self.rng, density=0.02),
        ):
            n = cloud[1]
            self.assertTrue(np.allclose(np.linalg.norm(n, axis=1), 1.0))

    def test_tilted_facet_normal(self):
        self.p.set_value("pic", "facet_angle_deg", value=8.0)
        pts, nrm, lab = geometry.pic_cloud(self.p, self.rng, density=0.02, noise=False)
        facet_n = nrm[lab == geometry.LABEL_PIC_FACET][0]
        angle = math.degrees(math.acos(abs(facet_n[0])))
        self.assertAlmostEqual(angle, 8.0, places=6)

    def test_channel_count_and_pitch(self):
        pts, nrm, lab = geometry.pic_cloud(self.p, self.rng, density=0.02, noise=False)
        ch = pts[lab == geometry.LABEL_PIC_CHANNEL]
        self.assertEqual(len(ch), 16)
        self.assertAlmostEqual(np.diff(ch[:, 1]).mean(), 127.0, places=6)

    def test_mla_lens_sag_and_normals(self):
        p = self.p
        pts, nrm, lab = geometry.mla_cloud(p, self.rng, density=0.02, noise=False)
        lens = pts[lab == geometry.LABEL_MLA_LENS]
        R = p.value("mla", "lens_radius_um")
        a = p.value("mla", "lens_base_diameter_um") / 2.0
        sag = R - math.sqrt(R * R - a * a)
        # Random samples never hit the apex exactly; top sample must sit just under the sag
        self.assertLessEqual(lens[:, 2].max(), sag + 1e-9)
        self.assertGreater(lens[:, 2].max(), sag - 0.5)
        self.assertTrue(np.allclose(np.linalg.norm(nrm[lab == geometry.LABEL_MLA_LENS], axis=1), 1.0))
        self.assertEqual(len(np.unique(np.round(lens[:, 1]))) > 16, True)

    def test_app_generate_returns_three_parts(self):
        from fau_pic_sim.app import generate
        from fau_pic_sim.params import Params as P
        out, counts, n_unver = generate(P.load().to_dict(), noise=False, max_points=500)
        self.assertEqual(set(out), {"pic", "fau", "mla"})
        self.assertTrue(all(len(out[k]["x"]) <= 500 for k in out))
        self.assertGreater(n_unver, 0)

    def test_analysis_normals_flat_plane_exact(self):
        from fau_pic_sim import analysis
        pts, nrm, lab = geometry.pic_cloud(self.p, self.rng, density=0.05, noise=False)
        top = pts[lab == geometry.LABEL_PIC_TOP]
        est = analysis.normals_pca_knn(top, k=20)
        self.assertLess(np.degrees(np.arccos(np.clip(np.abs(est[:, 2]), 0, 1))).max(), 0.5)

    def test_analysis_local_roughness_unbiased(self):
        from fau_pic_sim import analysis
        sigma = 0.002  # 2 nm
        pts = np.column_stack([self.rng.uniform(0, 300, 40000), self.rng.uniform(0, 300, 40000),
                               self.rng.normal(0, sigma, 40000)])
        sq, sa, _ = analysis.roughness_local_patch(pts, k=20)
        self.assertAlmostEqual(sq, sigma, delta=0.1 * sigma)

    def test_analysis_sphere_fit_noise_free(self):
        from fau_pic_sim import analysis
        pts, nrm, lab = geometry.mla_cloud(self.p, self.rng, density=0.05, noise=False)
        lens = pts[lab == geometry.LABEL_MLA_LENS]
        y0 = -7.5 * self.p.value("mla", "lens_pitch_um")  # first lens centre
        one = lens[np.abs(lens[:, 1] - y0) < 40]
        sq, _, _ = analysis.roughness_sphere_fit(one)
        self.assertLess(sq, 1e-4)  # sub-0.1 nm on an ideal cap

    def test_analysis_surface_variation_flags_corner(self):
        from fau_pic_sim import analysis
        pts, nrm, lab = geometry.pic_cloud(self.p, self.rng, density=0.05, noise=False)
        edge = analysis.edges_surface_variation(pts, k=12, variation=0.02)
        truth = analysis.truth_edges_label_boundary(pts, lab)
        m = analysis.validate_edges(edge, truth, pts, tol_um=3.0)
        self.assertGreater(m["recall"], 0.8)

    def test_app_analyse_returns_parts(self):
        from fau_pic_sim.app import analyse
        from fau_pic_sim.params import Params as P
        out = analyse(P.load().to_dict(), noise=False, max_points=300)
        self.assertEqual(set(out["parts"]), {"pic", "fau", "mla"})
        self.assertIn("edge", out["parts"]["pic"])

    def test_unverified_list_not_empty(self):
        # Guessed/verify entries must be listed so the user sees what to check
        self.assertTrue(len(self.p.unverified()) > 0)


if __name__ == "__main__":
    unittest.main()
