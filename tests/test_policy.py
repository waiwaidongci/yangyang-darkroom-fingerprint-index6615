from pathlib import Path
import json
import unittest

from service import policy


class NegativeFingerprintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "fixtures" / "inputs.json"
        cls.fixture = json.loads(path.read_text(encoding="utf-8"))
        cls.rows = [policy.validate(row) for row in cls.fixture["rows"][:-1]]

    def locate(self, rows=None, **changes):
        request = policy.query(self.fixture["query"] | changes)
        return policy.decide(self.rows if rows is None else rows, request)

    def test_crop_is_localized_at_nonzero_offset(self):
        result = self.locate()
        self.assertEqual(result["scan"], "br42-f17-r3.tif")
        self.assertEqual(result["matches"][0]["offset"], 1)
        self.assertEqual(result["matches"][0]["compared_bits"], 128)

    def test_old_scan_survives_primary_revision_hold(self):
        evidence = self.locate(self.rows[1:])["matches"][0]
        self.assertEqual(evidence["revision"], 2)
        self.assertEqual(evidence["flipped_bits"], 2)

    def test_threshold_can_deny_near_match(self):
        self.assertEqual(self.locate(self.rows[1:], max_error_percent=0)["verification"], "unmatched")

    def test_mask_removes_mismatch_from_comparison(self):
        request = [{"hash": "1234567890abcdef", "mask": "fffffffffffffffe"},
                   {"hash": "2929292929292929", "mask": "ffffffffffffffef"}]
        result = self.locate(self.rows[1:], tiles=request, max_error_percent=0)
        self.assertEqual(result["matches"][0]["flipped_bits"], 0)
        self.assertEqual(result["matches"][0]["compared_bits"], 126)

    def test_too_few_joint_bits_cannot_prove_match(self):
        request = [{"hash": "1234567890abcdef", "mask": "000000000000ffff"},
                   {"hash": "2929292929292929"}]
        self.assertEqual(self.locate(tiles=request)["verification"], "unmatched")

    def test_reversal_requires_explicit_bidirectional_search(self):
        candidate = [self.rows[-1]]
        self.assertEqual(self.locate(candidate, roll=None)["verification"], "unmatched")
        result = self.locate(candidate, roll=None, allow_reverse=True)
        self.assertEqual(result["matches"][0]["direction"], "reverse")

    def test_exact_tie_across_frames_requires_confirmation(self):
        result = self.locate(roll=None, allow_reverse=True)
        self.assertEqual(result["verification"], "ambiguous")
        self.assertIsNone(result["scan"])

    def test_frame_hint_is_scoped_to_roll_with_optional_tolerance(self):
        self.assertEqual(self.locate(frame_hint=18)["verification"], "unmatched")
        self.assertEqual(self.locate(frame_hint=18, frame_tolerance=1)["scan"], "br42-f17-r3.tif")
        with self.assertRaisesRegex(ValueError, "explicit roll"):
            self.locate(roll=None, frame_hint=18)

    def test_duplicate_revisions_do_not_duplicate_physical_frame(self):
        old = self.rows[0] | {"id": "old-copy", "revision": 1}
        result = self.locate([*self.rows, old])
        self.assertEqual(result["used"], ["br-42-17-r3"])

    def test_short_hash_row_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "hexadecimal"):
            policy.validate(self.fixture["rows"][-1])

    def test_boolean_switch_is_not_a_string(self):
        with self.assertRaisesRegex(ValueError, "boolean"):
            self.locate(allow_reverse="yes")
