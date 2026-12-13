import unittest
from unittest.mock import patch

from prod import ProductionLine


class ProductionLineTests(unittest.TestCase):
    def test_builds_complete_packaged_chair_from_four_parts(self):
        line = ProductionLine(component_defect_rate=0, assembly_defect_rate=0)

        chair = line.produce_one()

        self.assertIsNotNone(chair)
        self.assertEqual(set(chair.components), set(line.COMPONENT_NAMES))
        self.assertTrue(chair.packaged)
        self.assertEqual(len(line.shipped), 1)
        self.assertEqual(line.total_rejects, 0)

    def test_defective_component_is_rejected_with_specific_reason(self):
        line = ProductionLine(component_defect_rate=0.5, assembly_defect_rate=0)

        with patch(
            "prod.random.random",
            side_effect=[0.0, 0.9, 0.9, 0.9, 0.9, 0.9],
        ):
            line.produce_one()

        self.assertGreater(line.total_rejects, 0)
        self.assertEqual(line.rejections[0].station, "QC seat")
        self.assertEqual(line.rejections[0].reason, "Seat dimensions out of tolerance")

    def test_assembly_failure_is_rejected_at_final_inspection(self):
        line = ProductionLine(component_defect_rate=0, assembly_defect_rate=1)

        with patch("prod.random.random", return_value=0.0):
            line.produce_one()

        self.assertEqual(line.rejections[0].station, "Final inspection")
        self.assertEqual(line.rejections[0].reason, "Loose or misaligned frame joints")
        self.assertEqual(line.shipped, [])

    def test_invalid_defect_rate_is_rejected(self):
        with self.assertRaises(ValueError):
            ProductionLine(component_defect_rate=1.1)


if __name__ == "__main__":
    unittest.main()
