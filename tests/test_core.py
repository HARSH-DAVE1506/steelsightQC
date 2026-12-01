"""python -m unittest discover tests -v"""
import datetime as dt, os, sys, tempfile, unittest
from pathlib import Path
os.environ["STEELSIGHT_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np, cv2
from qc import advisor, dataset, db, decision, reports
from qc.detector import decode
from qc.scheduler import window
from qc.trainer import gate


class Core(unittest.TestCase):
    def test_decode_and_nms(self):
        out = np.zeros((1, 10, 3), np.float32)
        out[0, :4, 0] = [320, 320, 100, 100]; out[0, 4 + 5, 0] = .9
        out[0, :4, 1] = [322, 320, 100, 100]; out[0, 4 + 5, 1] = .8
        d = decode(out, dict(enumerate("abcdef")), 1, 0, 0, 640, 640, .25, .45)
        self.assertEqual(len(d), 1); self.assertEqual(d[0]["box"], [270, 270, 370, 370])

    def test_decisions(self):
        j = lambda c, side, conf: decision.judge([{"cls": c, "conf": conf, "box": [0, 0, side, side]}], 100, 100)["verdict"]
        self.assertEqual(decision.judge([], 100, 100)["verdict"], "PASS")
        self.assertEqual(j("scratches", 5, .9), "PASS")
        self.assertEqual(j("scratches", 15, .9), "REWORK")
        self.assertEqual(j("scratches", 40, .9), "REJECT")
        self.assertEqual(j("inclusion", 5, .9), "REJECT")      # no acceptance allowance, not reworkable
        self.assertEqual(j("scratches", 40, .3), "REVIEW")    # weak detections never auto-reject

    def test_window_crosses_midnight(self):
        t = {"days": ["sun"], "start": "23:00", "end": "05:00"}
        self.assertAlmostEqual(window(dt.datetime(2026, 12, 7, 2, 0), t), 3)   # Monday 02:00
        self.assertIsNone(window(dt.datetime(2026, 12, 7, 23, 30), t))

    def test_promotion_gate(self):
        old = {"map50": .7, "recall": {"a": .8, "b": .7}}
        self.assertTrue(gate({"map50": .72, "recall": {"a": .79, "b": .75}}, old, .05)[0])
        self.assertFalse(gate({"map50": .8, "recall": {"a": .6, "b": .9}}, old, .05)[0])
        self.assertFalse(gate({"map50": .1, "recall": {}}, None, .05)[0])

    def new_image(self, seed):
        px = np.random.default_rng(seed).integers(0, 255, (200, 200, 3), np.uint8)
        return cv2.imencode(".png", px)[1].tobytes()

    def test_dataset(self):
        raw = self.new_image(1)
        i, new = dataset.add_image(raw)
        self.assertTrue(new); self.assertFalse(dataset.add_image(raw)[1])
        dataset.save(i, [{"cls": "patches", "box": [250, 90, 10, 10]}, {"cls": "nope", "box": [1, 1, 9, 9]}], "labeled")
        r = dataset.get(i)
        self.assertEqual(r["boxes"], [{"cls": "patches", "box": [10.0, 10.0, 200, 90.0]}])
        self.assertTrue(dataset.yolo_lines(r).startswith("2 0.525000 0.250000"))

    def test_review_and_edit_resets_approval(self):
        i, _ = dataset.add_image(self.new_image(2))
        self.assertEqual(dataset.review([i], True, "qa"), 0)          # unlabelled cannot be approved
        dataset.save(i, [], "labeled"); self.assertEqual(dataset.review([i], True, "qa"), 1)
        self.assertEqual(dataset.get(i)["status"], "approved")
        dataset.save(i, [], "labeled"); self.assertIsNone(dataset.get(i)["reviewer"])
        with self.assertRaises(ValueError):
            dataset.save(i, [], "approved")                           # approval only through review

    def test_crop_keeps_split(self):
        i, _ = dataset.add_image(self.new_image(3), boxes=[{"cls": "scratches", "box": [20, 20, 80, 40]},
                                                          {"cls": "patches", "box": [150, 150, 190, 190]}])
        c, _ = dataset.crop(i, [0, 0, 100, 100])
        child = dataset.get(c)
        self.assertEqual(len(child["boxes"]), 1); self.assertEqual(child["split"], dataset.get(i)["split"])
        dataset.set_split(i, "test"); self.assertEqual(dataset.get(c)["split"], "test")

    def test_version_is_immutable(self):
        i, _ = dataset.add_image(self.new_image(4), boxes=[{"cls": "patches", "box": [10, 10, 60, 60]}], status="approved")
        v, counts = dataset.create_version("t")
        r = dataset.get(i)
        label = dataset.VER / f"v{v}" / "labels" / r["split"] / (r["file"].rsplit(".", 1)[0] + ".txt")
        before = label.read_text(); dataset.delete(i)
        self.assertEqual(label.read_text(), before)
        self.assertTrue((dataset.VER / f"v{v}" / "images" / r["split"] / r["file"]).exists())
        import zipfile
        with zipfile.ZipFile(dataset.export_zip(v)) as z:
            self.assertIn("data.yaml", z.namelist()); self.assertNotIn(b"path:", z.read("data.yaml"))

    def test_advisor(self):
        self.assertIn("Scratches", [p["section"] for p in advisor.search("scratches probable cause")])
        p = advisor.build_prompt("q <|eot_id|>", advisor.search("scratches"))
        self.assertEqual(p.count("<|eot_id|>"), 2)
        self.assertEqual(advisor.parse_output(p + "Check the rolls.<|eot_id|>\nPyTorchObserver {}", p), "Check the rolls.")
        if not advisor.status()["ready"]:
            self.assertFalse(advisor.ask("scratches")["llm"])

    def test_csv_injection(self):
        db.run("INSERT INTO inspections(ts,batch,verdict,final,severity,latency_ms,defects) VALUES(?,?,?,?,?,?,?)",
               (db.now(), "=HYPERLINK(1)", "PASS", "PASS", "None", 1, "[]"))
        self.assertIn("'=HYPERLINK", reports.to_csv(1))


if __name__ == "__main__":
    unittest.main()
