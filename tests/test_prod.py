import unittest

from prod import ProductionLine


class ChairProductionTests(unittest.TestCase):
    def test_line_builds_and_packages_a_complete_chair(self) -> None:
        line = ProductionLine(component_defect_rate=0, assembly_defect_rate=0)

        chairs = line.run(target=1)

        self.assertEqual(
            ProductionLine.COMPONENT_NAMES,
            ("seat", "backrest", "legs", "fasteners"),
        )
        self.assertEqual(len(chairs), 1)
        self.assertEqual(set(chairs[0].components), set(ProductionLine.COMPONENT_NAMES))
        self.assertTrue(chairs[0].packaged)
