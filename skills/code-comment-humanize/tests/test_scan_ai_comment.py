# -*- coding: utf-8 -*-
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import scan_ai_comment as scanner


class ScannerContextTests(unittest.TestCase):
    def scan_text(self, text, submission=True):
        with tempfile.NamedTemporaryFile("w", suffix=".md", encoding="utf-8", delete=False) as fh:
            fh.write(text)
            path = fh.name
        try:
            allowed = []
            hits = scanner.scan_md(path, prose=True, submission=submission, allowed=allowed)
            return hits, allowed
        finally:
            Path(path).unlink(missing_ok=True)

    def test_personal_reflection_allows_first_person_but_objective_section_does_not(self):
        text = "\n".join([
            "# 实验报告",
            "## 10 角色职责与实验体会",
            "### 10.1 本人角色与职责",
            "我在本次实验中担任研发工程师，收到了两条缺陷。",
            "我查看实际结果，并填写了解决版本。",
            "### 10.2 实验体会",
            "我认识到回归验证完成之后缺陷才算闭环。",
            "## 11 后续工作",
            "我修改了代码并重新运行了程序。",
        ])
        hits, allowed = self.scan_text(text)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0][1], 9)
        self.assertGreaterEqual(len(allowed), 3)
        self.assertTrue(all(h[2] == "自述·第一人称自述" for h in allowed))

    def test_first_person_process_outside_personal_heading_is_reported(self):
        hits, allowed = self.scan_text("## 实验过程\n我用脚本导出了数据，然后我修改了参数。")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0][2], "自述·第一人称自述")
        self.assertEqual(allowed, [])

    def test_third_person_self_reference_is_reported(self):
        hits, _ = self.scan_text("## 本人角色与职责\n本报告提交人在本次实验中担任研发工程师。")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0][2], "过程·第三人称自称")

    def test_delivery_and_process_meta_are_reported(self):
        lines = [
            "role_assignment.json 中保存了正式抽签结果。",
            "交付清单见附件。",
            "三份报告共用同一次实验的结果。",
            "截图未经过合成，仅作边缘裁切。",
            "管理员先为测试组补充了创建报告的权限。",
        ]
        hits, _ = self.scan_text("## 实验过程\n" + "\n".join(lines))
        self.assertEqual(len(hits), 5)
        self.assertTrue(all(h[2].startswith("过程·") for h in hits))

    def test_explicit_personal_section_first_person_is_not_a_violation_under_submission_mode(self):
        hits, allowed = self.scan_text("## 实验体会\n我在这次实验中学会了先复现问题，再确认缺陷。")
        self.assertEqual(hits, [])
        self.assertEqual(len(allowed), 1)

    def test_overprecise_environment_is_a_review_candidate_not_a_blocker(self):
        hits, _ = self.scan_text(
            "## 实验环境\nCPU 为 Intel Core Ultra 5 125H，内存 32GB，"
            "系统为 Microsoft Windows 11 专业版，Chrome 142.0.7444.177。"
        )
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0][2], "颗粒度·具体硬件型号")

    def test_simplified_environment_has_no_hit(self):
        hits, allowed = self.scan_text("## 实验环境\n操作系统 Windows 11；禅道开源版 23.0；浏览器 Google Chrome。")
        self.assertEqual(hits, [])
        self.assertEqual(allowed, [])


if __name__ == "__main__":
    unittest.main()
