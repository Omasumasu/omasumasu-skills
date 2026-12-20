#!/usr/bin/env python3
"""Collector の決定的テスト。python3 -m unittest discover tests"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
PY = sys.executable


def run(*args, **kw):
    return subprocess.run([PY, *args], capture_output=True, text=True, **kw)


class GitStatsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        repo = self.tmp.name
        env = {**os.environ, "GIT_AUTHOR_NAME": "A", "GIT_AUTHOR_EMAIL": "a@x",
               "GIT_COMMITTER_NAME": "A", "GIT_COMMITTER_EMAIL": "a@x"}
        def git(*args, date=None):
            e = dict(env)
            if date:
                e["GIT_AUTHOR_DATE"] = e["GIT_COMMITTER_DATE"] = date
            subprocess.run(["git", "-C", repo, *args], env=e,
                           capture_output=True, check=True)
        git("init", "-q")
        # 前期間（2025）に1件、2026-03-05 に2件（うち1件は深夜JST）、タグ
        for i, d in enumerate(["2025-06-01T10:00:00+09:00",
                               "2026-03-05T10:00:00+09:00",
                               "2026-03-05T23:30:00+09:00"]):
            with open(os.path.join(repo, "f.txt"), "a") as f:
                f.write(f"line{i}\n")
            git("add", ".")
            git("commit", "-q", "-m", f"c{i}", date=d)
        git("tag", "v1.0", date="2026-03-06T10:00:00+09:00")
        self.repo = repo

    def tearDown(self):
        self.tmp.cleanup()

    def collect(self, *extra):
        r = run(os.path.join(ROOT, "collectors/git_stats.py"),
                "--repo", self.repo, "--year", "2026", *extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_all_scene_data_present(self):
        d = self.collect()
        c = d["metrics"]["commits"]
        self.assertEqual(c["total"], 2)
        self.assertEqual(c["previousPeriodTotal"], 1)
        self.assertEqual(len(c["daily"]), 365)
        self.assertEqual(sum(x["value"] for x in c["daily"]), 2)
        self.assertEqual(c["biggestDay"], {"date": "2026-03-05", "value": 2})
        self.assertEqual(c["byHour"][10], 1)
        self.assertEqual(c["byHour"][23], 1)
        self.assertEqual(c["byMonth"][2], {"label": "2026-03", "value": 2})
        self.assertEqual(c["releases"][0]["label"], "v1.0")
        self.assertGreater(c["releases"][0]["changedLines"], 0)

    def test_pr_not_fabricated(self):
        d = self.collect()
        self.assertIsNone(d["metrics"]["pullRequests"])
        self.assertFalse(d["availability"]["pullRequests"]["available"])

    def test_privacy_min_group_size_enforced(self):
        d = self.collect("--show-individuals")
        self.assertNotIn("individuals", d)  # 1人 < minGroupSize 5
        self.assertIn("minGroupSize",
                      d["privacy"]["individualsSuppressedReason"])
        d = self.collect("--show-individuals", "--min-group-size", "1")
        self.assertEqual(d["individuals"][0]["label"], "メンバー1")


class TaskCsvTest(unittest.TestCase):
    def test_mapping_absorbs_tool_differences(self):
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = os.path.join(tmp, "tasks.csv")
            with open(csv_path, "w", encoding="utf-8") as f:
                f.write("Status,Created,Resolved,Story Points,Sprint\n"
                        "Done,2026-01-05,2026-01-20,3,Sprint 1\n"
                        "完了,2026-02-01,2026-02-10,5,Sprint 1\n"
                        "In Progress,2026-02-02,,8,Sprint 2\n"
                        "Done,2025-12-01,2025-12-20,2,Sprint 0\n")
            r = run(os.path.join(ROOT, "collectors/task_csv.py"),
                    "--csv", csv_path, "--mapping",
                    os.path.join(ROOT, "examples/task-mapping.example.json"),
                    "--year", "2026")
            self.assertEqual(r.returncode, 0, r.stderr)
            t = json.loads(r.stdout)["metrics"]["tasks"]
            self.assertEqual(t["completed"], 2)
            self.assertEqual(t["pointsCompleted"], 8)
            self.assertEqual(t["byCycle"],
                             [{"label": "Sprint 1", "completed": 2,
                               "points": 8}])


class ValidateSpecTest(unittest.TestCase):
    def test_example_spec_passes(self):
        # example 自体が自前の validator を通ること（daily 込みで整合済み）
        r = run(os.path.join(ROOT, "tools/validate_spec.py"),
                os.path.join(ROOT, "examples/scene-spec.example.json"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_missing_daily_is_flagged(self):
        # daily を落とした spec は ERROR として検出できること
        with open(os.path.join(ROOT, "examples/scene-spec.example.json"),
                  encoding="utf-8") as f:
            spec = json.load(f)
        for scene in spec["scenes"]:
            scene.pop("daily", None)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "spec.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(spec, f)
            r = run(os.path.join(ROOT, "tools/validate_spec.py"), path)
        self.assertEqual(r.returncode, 1)
        self.assertIn("daily", r.stdout)


if __name__ == "__main__":
    unittest.main()
