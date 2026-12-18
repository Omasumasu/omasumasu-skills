#!/usr/bin/env python3
"""タスク管理ツールの CSV エクスポート用汎用アダプタ。

Jira / Linear / Backlog / GitHub Issues / Asana … はどれも CSV を
出せる。ツール固有の概念（何をもって完了か、ポイントの意味、
スプリント／サイクル／マイルストーンの列名）はマッピングJSONで
明示し、ここで正規化メトリクス v1 の tasks に吸収する。

マッピング例は examples/task-mapping.example.json。
ポイント列が無い／空の場合は pointsCompleted=null（0 と偽らない）。
担当者列は読まない（個人パフォーマンスを既定で持ち込まない）。
"""
import argparse
import csv
import json
import os
import sys
from collections import defaultdict
from datetime import date, datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import base_metrics, dump


def parse_dt(value, tz):
    value = (value or "").strip()
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        for fmt in ("%Y/%m/%d %H:%M", "%Y/%m/%d", "%m/%d/%Y %H:%M",
                    "%d/%b/%y %I:%M %p"):
            try:
                dt = datetime.strptime(value, fmt)
                break
            except ValueError:
                continue
        else:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    return dt.astimezone(tz)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--csv", required=True)
    p.add_argument("--mapping", required=True, help="マッピングJSON")
    p.add_argument("--year", type=int)
    p.add_argument("--from", dest="start")
    p.add_argument("--to", dest="end")
    p.add_argument("--timezone", default="Asia/Tokyo")
    p.add_argument("--source-name", default="task-csv")
    p.add_argument("--out", default="-")
    a = p.parse_args()
    if a.year:
        start, end = date(a.year, 1, 1), date(a.year, 12, 31)
    elif a.start and a.end:
        start, end = date.fromisoformat(a.start), date.fromisoformat(a.end)
    else:
        p.error("--year か --from/--to のどちらかが必要")
    tz = ZoneInfo(a.timezone)
    with open(a.mapping, encoding="utf-8") as f:
        m = json.load(f)
    cols = m["columns"]
    completed_statuses = {s.lower() for s in m["completedStatuses"]}

    completed = created = 0
    points, points_seen = 0.0, False
    by_month = defaultdict(lambda: {"completed": 0, "points": 0.0})
    by_cycle = defaultdict(lambda: {"completed": 0, "points": 0.0})
    with open(a.csv, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            created_dt = parse_dt(row.get(cols.get("createdAt", "")), tz) \
                if cols.get("createdAt") else None
            if created_dt and start <= created_dt.date() <= end:
                created += 1
            status = (row.get(cols["status"], "") or "").strip().lower()
            done_dt = parse_dt(row.get(cols.get("completedAt", "")), tz) \
                if cols.get("completedAt") else None
            # 完了日が無いツールでは「完了ステータス＋期間内作成」で数える
            # しかない。その場合は mapping で completedAt を省略し、
            # ここで作成日を代用する（近似であることは availability に残す）。
            effective = done_dt or created_dt
            if status not in completed_statuses or effective is None:
                continue
            if not (start <= effective.date() <= end):
                continue
            completed += 1
            pts = None
            if cols.get("points"):
                raw = (row.get(cols["points"], "") or "").strip()
                if raw:
                    try:
                        pts = float(raw)
                        points += pts
                        points_seen = True
                    except ValueError:
                        pass
            key = f"{effective.year:04d}-{effective.month:02d}"
            by_month[key]["completed"] += 1
            by_month[key]["points"] += pts or 0
            if cols.get("cycle"):
                cycle = (row.get(cols["cycle"], "") or "").strip()
                if cycle:
                    by_cycle[cycle]["completed"] += 1
                    by_cycle[cycle]["points"] += pts or 0

    privacy = {"showIndividuals": False, "anonymize": True,
               "minGroupSize": 5}
    data = base_metrics(start, end, a.timezone, privacy)
    data["sources"].append({"kind": "task-csv", "name": a.source_name})
    approx = not cols.get("completedAt")
    data["availability"]["tasks"] = {
        "available": True,
        **({"reason": "completedAt column not mapped; completion date "
                      "approximated by createdAt"} if approx else {}),
    }
    data["metrics"]["tasks"] = {
        "completed": completed,
        "created": created if cols.get("createdAt") else None,
        "pointsCompleted": points if points_seen else None,
        "byMonth": [{"label": k, "completed": v["completed"],
                     "points": v["points"] if points_seen else None}
                    for k, v in sorted(by_month.items())],
        "byCycle": [{"label": k, "completed": v["completed"],
                     "points": v["points"] if points_seen else None}
                    for k, v in sorted(by_cycle.items())],
    }
    dump(data, a.out)


if __name__ == "__main__":
    main()
