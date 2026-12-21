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


def make_repo(path, commits, tags=()):
    """commits: [(author, iso_date)], tags: [(name, iso_date)]"""
    def git(*args, author="A", date=None):
        e = {**os.environ, "GIT_AUTHOR_NAME": author,
             "GIT_AUTHOR_EMAIL": "x@x", "GIT_COMMITTER_NAME": author,
             "GIT_COMMITTER_EMAIL": "x@x"}
        if date:
            e["GIT_AUTHOR_DATE"] = e["GIT_COMMITTER_DATE"] = date
        subprocess.run(["git", "-C", path, *args], env=e,
                       capture_output=True, check=True)
    git("init", "-q")
    for i, (author, d) in enumerate(commits):
        with open(os.path.join(path, "f.txt"), "a") as f:
            f.write(f"line{i}\n")
        git("add", ".", author=author)
        git("commit", "-q", "-m", f"c{i}", author=author, date=d)
    for name, d in tags:
        git("tag", name, date=d)


class MultiRepoTest(unittest.TestCase):
    """複数 repo・部分期間・bot・リリース以外の tag の扱い。"""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.a = os.path.join(self.tmp.name, "repo-a")
        self.b = os.path.join(self.tmp.name, "repo-b")
        os.makedirs(self.a)
        os.makedirs(self.b)
        make_repo(self.a, [("A", "2025-03-01T10:00:00+09:00"),
                           ("A", "2026-03-01T10:00:00+09:00"),
                           ("dependabot[bot]", "2026-03-02T10:00:00+09:00")],
                  tags=[("v1.0", "2026-03-03T10:00:00+09:00"),
                        ("backup/old", "2026-03-04T10:00:00+09:00")])
        make_repo(self.b, [("A", "2026-04-01T10:00:00+09:00"),
                           ("B", "2026-12-30T10:00:00+09:00")])

    def tearDown(self):
        self.tmp.cleanup()

    def collect(self, *extra):
        r = run(os.path.join(ROOT, "collectors/git_stats.py"),
                "--repo", self.a, "--repo", self.b, *extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_contributors_deduped_across_repos(self):
        c = self.collect("--year", "2026")["metrics"]["commits"]
        # A は両方の repo にいるが1人。A / bot / B の3人
        self.assertEqual(c["contributorCount"], 3)

    def test_exclude_authors(self):
        d = self.collect("--year", "2026", "--exclude-authors", r"\[bot\]$")
        c = d["metrics"]["commits"]
        self.assertEqual(c["total"], 3)
        self.assertEqual(c["contributorCount"], 2)
        self.assertEqual(d["privacy"]["excludedAuthorsPattern"], r"\[bot\]$")

    def test_tag_pattern_and_repo_on_release(self):
        c = self.collect("--year", "2026")["metrics"]["commits"]
        self.assertEqual(len(c["releases"]), 2)
        c = self.collect("--year", "2026", "--tag-pattern", r"^v\d")[
            "metrics"]["commits"]
        self.assertEqual([(r["label"], r["repo"]) for r in c["releases"]],
                         [("v1.0", "repo-a")])

    def test_partial_period_compares_same_dates_last_year(self):
        d = self.collect("--from", "2026-01-01", "--to", "2026-12-21")
        c = d["metrics"]["commits"]
        self.assertEqual(len(c["daily"]), 355)
        self.assertEqual(c["total"], 3)  # 12/30 は期間外
        self.assertEqual(c["previousPeriod"],
                         {"from": "2025-01-01", "to": "2025-12-21"})
        self.assertEqual(c["previousPeriodTotal"], 1)
        by_repo = {s["name"]: s for s in d["sources"]}
        self.assertEqual(by_repo["repo-a"]["commits"], 2)
        self.assertEqual(by_repo["repo-a"]["releases"], 2)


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


class TaskCountsTest(unittest.TestCase):
    def counts(self, data):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "counts.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f)
            return run(os.path.join(ROOT, "collectors/task_counts.py"),
                       "--counts", path, "--from", "2026-01-01",
                       "--to", "2026-12-21", "--source-name", "jira:ABC")

    def test_example_counts(self):
        r = run(os.path.join(ROOT, "collectors/task_counts.py"), "--counts",
                os.path.join(ROOT, "examples/task-counts.example.json"),
                "--from", "2026-01-01", "--to", "2026-12-31")
        self.assertEqual(r.returncode, 0, r.stderr)
        d = json.loads(r.stdout)
        t = d["metrics"]["tasks"]
        self.assertEqual(t["completed"], 1200)
        self.assertIsNone(t["pointsCompleted"])
        self.assertIn("byMonth not counted", d["availability"]["tasks"]["reason"])

    def test_missing_counts_stay_null(self):
        r = self.counts({"completed": 5})
        self.assertEqual(r.returncode, 0, r.stderr)
        t = json.loads(r.stdout)["metrics"]["tasks"]
        self.assertIsNone(t["created"])
        self.assertIsNone(t["closedNotCompleted"])

    def test_by_month_must_add_up(self):
        r = self.counts({"completed": 5, "byMonth": [
            {"label": "2026-01", "completed": 2}]})
        self.assertNotEqual(r.returncode, 0)

    def test_assignee_counts_refused(self):
        r = self.counts({"completed": 5, "byAssignee": [{"label": "x"}]})
        self.assertNotEqual(r.returncode, 0)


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

    def write_spec(self, tmp, spec):
        path = os.path.join(tmp, "spec.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(spec, f, ensure_ascii=False)
        return path

    def test_partial_year_daily_passes_with_warning(self):
        spec = {"title": "X 2026", "period": {"from": "2026-01-01",
                                              "to": "2026-01-31"},
                "scenes": [{"type": "heatmap", "durationSec": 5,
                            "daily": [1] * 31}]}
        with tempfile.TemporaryDirectory() as tmp:
            r = run(os.path.join(ROOT, "tools/validate_spec.py"),
                    self.write_spec(tmp, spec))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("1年未満", r.stdout)

    def test_repeated_numbers_warned(self):
        spec = {"title": "X 2026", "period": {"from": "2026-01-01",
                                              "to": "2026-12-31"},
                "scenes": [
                    {"type": "opening", "durationSec": 5, "headline": "X",
                     "subline": "1,500回"},
                    {"type": "big-number", "durationSec": 5, "value": 1500,
                     "headline": "今年のコミット数",
                     "note": "全1,500ドット"},
                    {"type": "finale", "durationSec": 5,
                     "headline": "1,500回"}]}
        with tempfile.TemporaryDirectory() as tmp:
            r = run(os.path.join(ROOT, "tools/validate_spec.py"),
                    self.write_spec(tmp, spec))
        self.assertEqual(r.returncode, 0, r.stdout)  # 警告であり不合格ではない
        self.assertIn("数字 1,500", r.stdout)


class BundleHtmlTest(unittest.TestCase):
    def test_embeds_spec_and_three_in_one_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec = {"title": "a</script>b", "scenes": []}
            spec_path = os.path.join(tmp, "spec.json")
            with open(spec_path, "w", encoding="utf-8") as f:
                json.dump(spec, f)
            out = os.path.join(tmp, "replay.html")
            subprocess.run(
                [sys.executable, os.path.join(ROOT, "tools", "bundle_html.py"),
                 spec_path, "-o", out, "--title", "T"],
                check=True, capture_output=True)
            with open(out, encoding="utf-8") as f:
                html = f.read()
            self.assertNotIn('src="assets/three.min.js"', html)
            self.assertIn('id="replay-spec"', html)
            self.assertIn("<title>T</title>", html)
            embedded = html.split('id="replay-spec">', 1)[1].split("</script>", 1)[0]
            self.assertEqual(json.loads(embedded), spec)


if __name__ == "__main__":
    unittest.main()
