import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from pipeline import ROOT,run,build,rows

class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.fixtures = self.folder/"fixtures"
        shutil.copytree(ROOT/"fixtures",self.fixtures)
        self.out = self.folder/"out"
        run(self.fixtures,self.out,"2026-11-10")
        self.lines = {(r["po"],r["line"]):r for r in rows(self.out/"reconciliation.csv")}

    def test_split_and_replayed_receipts(self):
        self.assertEqual(self.lines["PO100","1"]["received"],"10")

    def test_carrier_receipt_gap(self):
        self.assertEqual(self.lines["PO100","2"]["delivery_receipt_variance"],"2")

    def test_partial_late_and_future(self):
        self.assertEqual([self.lines[k]["on_time_in_full"] for k in [("PO100","2"),("PO101","1"),("PO103","1")]],["0","0",""])
        self.assertEqual(self.lines["PO103","1"]["delivered"],"0")

    def test_missing_mismatch_orphan(self):
        self.assertEqual(self.lines["PO104","1"]["edi_status"],"missing EDI")
        self.assertEqual(self.lines["PO102","1"]["edi_status"],"EDI quantity mismatch")
        self.assertEqual(rows(self.out/"unmatched.csv"),[dict(source="wms",po="PO999",line="1",sku="BAT-A")])

    def test_repeatable_snapshot(self):
        original = (self.out/"reconciliation.csv").read_bytes()
        run(self.fixtures,self.out,"2026-11-10")
        self.assertEqual(original,(self.out/"reconciliation.csv").read_bytes())

    def test_conflict_preserves_warehouse(self):
        with (self.fixtures/"wms.csv").open("a") as f:
            f.write("R1,PO100,1,BAT-A,20,2026-11-05\n")
        with self.assertRaises(ValueError):
            build(self.fixtures,self.out/"warehouse.sqlite","2026-11-10")
        with sqlite3.connect(self.out/"warehouse.sqlite") as db:
            self.assertEqual(db.execute("SELECT count(*) FROM reconciliation").fetchone()[0],6)
