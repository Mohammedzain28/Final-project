import tempfile
import unittest
from pathlib import Path

from mes import LineStatus, MES, write_production_report
from prod import ProductionLine, Rejection
from work_orders import WorkOrder


class ChairMESTests(unittest.TestCase):
    def test_orders_track_target_yield_and_chair_genealogy(self):
        order = WorkOrder(1, "Comfort batch", 1)
        mes = MES()
        mes.configure([order])
        line = ProductionLine(
            component_defect_rate=0,
            assembly_defect_rate=0,
            component_variants=order.parts,
            defect_multipliers=order.multipliers(),
            order_number=order.order_number,
            order_name=order.name,
        )

        chair = line.produce_one()
        self.assertIsNotNone(chair)
        self.assertTrue(mes.record_produced(order.order_number, chair))

        data = mes.data(order.order_number)
        self.assertEqual(data.status, LineStatus.DONE)
        self.assertEqual(data.produced, 1)
        self.assertEqual(data.yield_pct(), 100)
        self.assertEqual(len(mes.report_snapshot()["chairs"]), 1)
        self.assertEqual(chair.order_name, "Comfort batch")
        self.assertEqual(chair.components["seat"].variant, order.parts["seat"])

    def test_rejections_are_counted_and_kept_for_reports(self):
        order = WorkOrder(1, "Standard batch", 2)
        mes = MES()
        mes.configure([order])
        rejection = Rejection(
            "Seat #3",
            "QC seat",
            "Seat dimensions out of tolerance",
            order_number=1,
            order_name=order.name,
        )

        mes.record_rejected(1, rejection)

        self.assertEqual(mes.data(1).rejected, 1)
        self.assertEqual(mes.totals(), (0, 1))
        self.assertEqual(mes.report_snapshot()["rejections"][0].reason, rejection.reason)

    def test_report_is_a_complete_pdf_with_order_and_rejection_history(self):
        order = WorkOrder(4, "Outdoor chair batch", 3)
        mes = MES()
        mes.configure([order])
        for index in range(60):
            mes.record_rejected(
                4,
                Rejection(
                    f"Legs #{index + 1}",
                    "QC legs",
                    "Leg length mismatch",
                    order_number=4,
                    order_name=order.name,
                ),
            )

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "chair-report.pdf"
            write_production_report(path, mes.report_snapshot(), runtime_seconds=61)
            content = path.read_bytes()

        self.assertTrue(content.startswith(b"%PDF-1.4"))
        self.assertIn(b"CHAIR PRODUCTION REPORT", content)
        self.assertIn(b"Outdoor chair batch", content)
        self.assertIn(b"Leg length", content)
        self.assertIn(b"mismatch", content)
        self.assertIn(b"/Count 3", content)
        self.assertTrue(content.rstrip().endswith(b"%%EOF"))
        xref_offset = int(content.split(b"startxref\n")[-1].splitlines()[0])
        self.assertEqual(content[xref_offset : xref_offset + 4], b"xref")
        xref_lines = content[xref_offset:].splitlines()
        object_count = int(xref_lines[1].split()[1])
        for object_number in range(1, object_count):
            entry = xref_lines[2 + object_number]
            object_offset = int(entry[:10])
            self.assertTrue(content[object_offset:].startswith(f"{object_number} 0 obj".encode()))

    def test_work_order_rejects_unknown_chair_component_variant(self):
        with self.assertRaises(ValueError):
            WorkOrder(
                1,
                "Invalid chair",
                1,
                {"seat": "Unknown seat style"},
            )


if __name__ == "__main__":
    unittest.main()
