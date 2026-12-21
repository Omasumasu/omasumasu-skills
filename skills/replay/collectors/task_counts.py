#!/usr/bin/env python3
"""件数だけ取れるタスク管理ツール用のアダプタ。

全件の CSV を書き出せないとき（件数が多い、エージェントがコネクタ経由で
検索の件数しか取れない等）に、ツールの検索で数えた件数を正規化メトリクス
v1 の tasks にする。Jira なら JQL の件数、Linear / GitHub Issues なら
フィルタの件数を使う。

入力は件数を書いた JSON（例: examples/task-counts.example.json）:
  completed           期間内に完了した数（必須）
  created             期間内に作った数
  closedNotCompleted  完了以外で閉じた数（却下・重複など）
  previousPeriodCompleted / previousPeriod  前期間の完了数とその期間
  byMonth             [{"label": "2026-01", "completed": 10}, ...]
  byType              [{"label": "エピック", "completed": 80}, ...]
  queries             {"completed": "<JQL 等>", ...} 数えた条件（再現用）
  definition          何をもって完了とみなしたか（例: status = 対応完了）

取らなかった項目は null / 空のまま出す（0 と偽らない）。担当者別の数は
受け付けない（個人パフォーマンスを既定で持ち込まない）。
"""
import argparse
import json
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import base_metrics, dump

INT_OR_NULL = ("created", "closedNotCompleted", "previousPeriodCompleted")


def as_count(name, v, required=False):
    if v is None:
        if required:
            sys.exit(f"{name} が必要")
        return None
    if not isinstance(v, int) or isinstance(v, bool) or v < 0:
        sys.exit(f"{name} は0以上の整数: {v!r}")
    return v


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--counts", required=True, help="件数を書いた JSON")
    p.add_argument("--from", dest="start", required=True)
    p.add_argument("--to", dest="end", required=True)
    p.add_argument("--timezone", default="Asia/Tokyo")
    p.add_argument("--source-name", default="task-counts",
                   help="ツールとプロジェクト名（例: jira:SE）")
    p.add_argument("--out", default="-")
    a = p.parse_args()
    start, end = date.fromisoformat(a.start), date.fromisoformat(a.end)
    with open(a.counts, encoding="utf-8") as f:
        src = json.load(f)
    if "byAssignee" in src or "individuals" in src:
        sys.exit("担当者別の数は受け付けない（プライバシー既定）")

    tasks = {
        "completed": as_count("completed", src.get("completed"), True),
        "pointsCompleted": None,
        "byMonth": [],
        "byCycle": [],
    }
    for k in INT_OR_NULL:
        tasks[k] = as_count(k, src.get(k))
    if src.get("previousPeriod"):
        tasks["previousPeriod"] = src["previousPeriod"]
    elif tasks["previousPeriodCompleted"] is not None:
        sys.exit("previousPeriodCompleted には previousPeriod（from/to）が必要")
    for m in src.get("byMonth", []):
        tasks["byMonth"].append({"label": m["label"],
                                 "completed": as_count("byMonth", m["completed"], True),
                                 "points": None})
    if tasks["byMonth"]:
        s = sum(m["completed"] for m in tasks["byMonth"])
        if s != tasks["completed"]:
            sys.exit(f"byMonth の合計 {s} が completed {tasks['completed']} と違う")
    for t in src.get("byType", []):
        tasks.setdefault("byType", []).append(
            {"label": t["label"],
             "completed": as_count("byType", t["completed"], True)})

    privacy = {"showIndividuals": False, "anonymize": True, "minGroupSize": 5}
    data = base_metrics(start, end, a.timezone, privacy)
    source = {"kind": "task-counts", "name": a.source_name}
    if src.get("queries"):
        source["query"] = json.dumps(src["queries"], ensure_ascii=False)
    data["sources"].append(source)
    reason = "counts from tool search"
    if src.get("definition"):
        reason += f"; completed = {src['definition']}"
    if not tasks["byMonth"]:
        reason += "; byMonth not counted"
    data["availability"]["tasks"] = {"available": True, "reason": reason}
    data["metrics"]["tasks"] = tasks
    dump(data, a.out)


if __name__ == "__main__":
    main()
