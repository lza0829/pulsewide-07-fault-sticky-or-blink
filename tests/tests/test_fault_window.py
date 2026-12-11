"""故障灯窗口径的纯 Python 回归测试（无需 iverilog/yosys）。

运行：PYTHONPATH=. python3 -m unittest discover -s tests -v
RTL 级逐拍证据由 scripts/run_fault.sh 产出并由 parse_mode_log 对账。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from harness import dual_slot, fault_window as fw

ROOT = Path(__file__).resolve().parents[1]


class GoldenWindowTests(unittest.TestCase):
    def test_clean_control_stays_off_in_both_modes(self):
        clean = fw.SEQ_BY_KEY["clean"]["vectors"]
        self.assertEqual(fw.golden_window(fw.KEEP, clean), [0] * 8)
        self.assertEqual(fw.golden_window(fw.PULSE, clean), [0] * 8)

    def test_shared_one_fault_then_clean_is_opposite(self):
        vec = fw.SEQ_BY_KEY["one_long_clean"]["vectors"]
        keep = fw.golden_window(fw.KEEP, vec)
        pulse = fw.golden_window(fw.PULSE, vec)
        # 故障当拍（cyc=1）两种口径都亮
        self.assertEqual(keep[1], 1)
        self.assertEqual(pulse[1], 1)
        # 紧随的干净拍（cyc=2）起：挂住仍亮，只露立即灭；长干净末端依旧
        self.assertEqual(keep[2], 1)
        self.assertEqual(pulse[2], 0)
        self.assertEqual(keep[-1], 1)
        self.assertEqual(pulse[-1], 0)
        self.assertNotEqual(keep[2], pulse[2])

    def test_two_consecutive_faults_flip_afterward(self):
        vec = fw.SEQ_BY_KEY["two_fault"]["vectors"]
        keep = fw.golden_window(fw.KEEP, vec)
        pulse = fw.golden_window(fw.PULSE, vec)
        self.assertEqual(keep[:3], [0, 1, 1])
        self.assertEqual(pulse[:3], [0, 1, 1])
        # 两连触发后的干净观察点：挂住不灭 vs 当拍过后即灭
        self.assertEqual((keep[3], pulse[3]), (1, 0))
        self.assertEqual((keep[-1], pulse[-1]), (1, 0))

    def test_clear_hold_extinguishes_and_stays(self):
        vec = fw.SEQ_BY_KEY["clear_hold"]["vectors"]
        for mode in fw.MODES:
            w = fw.golden_window(mode, vec)
            self.assertEqual(w, [1, 1, 0, 0, 0, 0], mode)

    def test_clear_then_immediate_retrigger(self):
        vec = fw.SEQ_BY_KEY["clear_retrigger"]["vectors"]
        keep = fw.golden_window(fw.KEEP, vec)
        pulse = fw.golden_window(fw.PULSE, vec)
        self.assertEqual(keep, [1, 0, 1, 1, 1, 1])
        self.assertEqual(pulse, [1, 0, 1, 0, 0, 0])

    def test_clear_has_priority_on_same_cycle(self):
        vec = fw.SEQ_BY_KEY["clear_same_cycle"]["vectors"]
        for mode in fw.MODES:
            self.assertEqual(fw.golden_window(mode, vec), [1, 0, 0], mode)

    def test_neighbor_channels_are_independent(self):
        ka, kb = fw.golden_neighbor(fw.KEEP)
        pa, pb = fw.golden_neighbor(fw.PULSE)
        self.assertEqual(ka, [1, 1, 1, 1, 1, 0, 0, 1, 1])
        self.assertEqual(kb, [0, 0, 0, 0, 0, 1, 1, 0, 0])
        self.assertEqual(pa, [1, 0, 0, 0, 0, 0, 0, 1, 0])
        self.assertEqual(pb, [0, 0, 0, 0, 0, 1, 0, 0, 0])
        # 一路的状态不依赖另一路：交叉激励拍上各自符合本口径
        self.assertEqual((ka[5], kb[5]), (0, 1))
        self.assertEqual((pa[7], pb[7]), (1, 0))


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.saved_mode = fw.resolve_mode()

    def tearDown(self):
        fw.persist_mode(self.saved_mode)

    def test_persist_and_resolve_survives_cold_read(self):
        fw.persist_mode(fw.PULSE)
        self.assertEqual(fw.resolve_mode(), fw.PULSE)
        data = json.loads(fw.MODE_FILE.read_text(encoding="utf-8"))
        self.assertEqual(data["mode"], "pulse")
        conf = fw.POLICY_CONF.read_text(encoding="utf-8")
        self.assertIn("mode=pulse", conf)
        fw.persist_mode(fw.KEEP)
        self.assertEqual(fw.resolve_mode(), fw.KEEP)


class LogReconcileTests(unittest.TestCase):
    """若已跑过 scripts/run_fault.sh both，日志必须与黄金模型完全对账。"""

    @unittest.skipUnless((fw.RUNS / "fault_keep.log").exists(), "缺 fault_keep.log")
    def test_keep_log_matches_golden(self):
        d = fw.parse_mode_log(fw.KEEP)
        self.assertTrue(d["tb_pass"])
        self.assertTrue(d["all_match"])
        self.assertEqual(len(d["cases"]), len(fw.SEQUENCES))
        self.assertEqual(len(d["neighbor"]), len(fw.NEIGHBOR_STEPS))

    @unittest.skipUnless((fw.RUNS / "fault_pulse.log").exists(), "缺 fault_pulse.log")
    def test_pulse_log_matches_golden(self):
        d = fw.parse_mode_log(fw.PULSE)
        self.assertTrue(d["tb_pass"])
        self.assertTrue(d["all_match"])

    @unittest.skipUnless(fw.REPORT_FILE.exists(), "缺报告")
    def test_report_contrast_and_flip(self):
        rep = json.loads(fw.REPORT_FILE.read_text(encoding="utf-8"))
        c = rep["contrast"]
        self.assertTrue(c["available"])
        self.assertTrue(c["opposite"])
        self.assertTrue(c["flip_all"])
        self.assertTrue(c["clean_control_ok"])
        self.assertTrue(c["neighbor_isolated"])
        self.assertTrue(rep["ok"])
        keys = {g["key"] for g in c["flip_groups"]}
        self.assertEqual(keys, {"two_fault", "one_long_clean"})


class DualSlotProbeTests(unittest.TestCase):
    def test_parallel_slots_isolated(self):
        probe = dual_slot.probe_parallel()
        self.assertTrue(probe["ok"])
        self.assertTrue(probe["sync"])
        self.assertNotEqual(probe["a"], probe["b"])
        self.assertFalse(probe["cross_alias"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
