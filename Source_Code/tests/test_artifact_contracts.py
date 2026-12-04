from __future__ import annotations

import csv
import hashlib
import json
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_REVISION = ROOT.parent / "Data" / "Expected_Outputs" / "revision"
EXPERIMENTS = ROOT / "experiments"
sys.path.insert(0, str(EXPERIMENTS))

import gen_revision  # noqa: E402
import gen_revision_followup  # noqa: E402


class ArtifactContracts(unittest.TestCase):
    def test_primary_matrix_counts(self) -> None:
        p0, main = gen_revision.build_split_configs()
        self.assertEqual(sum(len(b["runs"]) for b in p0["blocks"]), 4625)
        self.assertEqual(sum(len(b["runs"]) for b in main["blocks"]), 20875)
        self.assertEqual({b["phase"] for b in p0["blocks"]}, {"I0"})
        self.assertEqual({b["phase"] for b in main["blocks"]}, {"R"})

    def test_followup_matrix_count(self) -> None:
        active, frozen = gen_revision_followup.build_configs(
            source_p0_config_sha256="unit-test-placeholder"
        )
        self.assertEqual(sum(len(b["runs"]) for b in active["blocks"]), 3000)
        self.assertEqual(sum(len(b["runs"]) for b in frozen["blocks"]), 800)

    def test_final_audit(self) -> None:
        summary = json.loads((EXPECTED_REVISION / "revision_summary.json").read_text())
        self.assertTrue(summary["audit"]["complete_and_hash_clean"])
        self.assertEqual(summary["audit"]["fatal_count"], 0)
        self.assertEqual(summary["audit"]["expected"], {"main": 24675, "p0": 4625})

    def test_headline_claim(self) -> None:
        with (EXPECTED_REVISION / "revision_contrasts.csv").open(newline="") as handle:
            rows = {row["label"]: row for row in csv.DictReader(handle)}
        row = rows["headline_tie_ts_vs_stock"]
        self.assertEqual(len(rows), 35)
        self.assertIn("interaction_tie_acceptance_x_ts_portfolio", rows)
        self.assertIn("followup_sa_ts_vs_stock", rows)
        self.assertIn("primary_active_minus_frozen_effect_address_tackle", rows)
        self.assertEqual(row["n_settings"], "165")
        self.assertAlmostEqual(float(row["delay_reduction_percent"]), 11.8527042578)
        self.assertLess(float(rows["direct_tie_ts_vs_tie_random"]["delay_reduction_ci95_low"]), 0)
        self.assertGreater(float(rows["direct_tie_ts_vs_tie_random"]["delay_reduction_ci95_high"]), 0)

    def test_tackle_patch_is_frozen(self) -> None:
        patch = (ROOT / "patches/tackle-mesa.patch").read_bytes()
        self.assertEqual(
            hashlib.sha256(patch).hexdigest(),
            "edff6f678aabedef177542270fb2346f87246c2d564f44c106c8e7d47d39fb4d",
        )

    def test_reward_matches_evaluated_code(self) -> None:
        needle = "old_sum_of_costs - neighbor.sum_of_costs"
        for host in ("lns2", "balance", "address"):
            with self.subTest(host=host):
                text = (ROOT / f"src/{host}/src/LNS.cpp").read_text(encoding="utf-8")
                self.assertIn(needle, text)
        self.assertIn(needle, (ROOT / "patches/tackle-mesa.patch").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
