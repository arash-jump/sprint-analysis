import unittest
import numpy as np
from compare_camera_keyframes import assess_transforms
from diagnose_camera_motion import project


class KeyframeComparisonTest(unittest.TestCase):
    def test_direction_and_composition_order(self):
        anchor_to_first = np.array([[1, 0, 20], [0, 1, 5], [0, 0, 1]], float)
        anchor_to_current = np.array([[1, 0, 7], [0, 1, -3], [0, 0, 1]], float)
        result = assess_transforms(anchor_to_current, anchor_to_first, 640, 480, 225)
        self.assertTrue(result['local_valid'])
        self.assertTrue(result['first_composition_possible'])
        self.assertTrue(result['first_quality_valid'])
        current = project(anchor_to_current, [[100, 120]])
        np.testing.assert_allclose(project(np.array(result['current_to_anchor']), current), [[100, 120]])
        np.testing.assert_allclose(project(np.array(result['current_to_first']), current), [[120, 125]])

    def test_independent_and_invalid_anchor_are_not_connected(self):
        result = assess_transforms(np.eye(3), None, 640, 480, 225)
        self.assertTrue(result['local_valid'])
        self.assertFalse(result['first_composition_possible'])
        self.assertFalse(result['first_quality_valid'])
        self.assertIsNone(result['current_to_first'])
        self.assertEqual(result['first_reason'], 'anchor_not_connected')
        rejected = assess_transforms(None, np.eye(3), 640, 480, 225)
        self.assertFalse(rejected['local_valid'])
        self.assertIsNone(rejected['current_to_anchor'])
        self.assertFalse(rejected['first_composition_possible'])

    def test_algebraically_possible_does_not_mean_quality_passed(self):
        far = np.array([[1, 0, 1000], [0, 1, 0], [0, 0, 1]], float)
        result = assess_transforms(np.eye(3), far, 640, 480, 225)
        self.assertTrue(result['local_valid'])
        self.assertTrue(result['first_composition_possible'])
        self.assertFalse(result['first_quality_valid'])
        self.assertEqual(result['first_reason'], 'insufficient_reference_overlap')
        self.assertIsNone(result['current_to_first'])


if __name__ == '__main__': unittest.main()
