#!/usr/bin/env python3
"""Git リポジトリから正規化メトリクス v1 を作る標準 Collector。

プレイヤーの全シーン型が要求するデータを出す:
総量 / 月別 / 日別（heatmap）/ 時間帯別（activity-clock）/
最大の1日（biggest-day）/ 前期間総量（comparison）/
リリース（ranking、変更行数つき）。

PR 数・マージ率は Git だけでは数えられないので出さない
（availability.pullRequests=false）。マージコミット数は別項目。

日付・時刻は author date を --timezone に変換して集計する。
"""
import argparse
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import date, datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (add_commits, apply_privacy, base_metrics, dump,
                    empty_commits, finalize_commits)


def git(repo, *args):
    r = subprocess.run(["git", "-C", repo, *args],
                       capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"git error in {repo}: {r.stderr.strip()}")
    return r.stdout


def collect(repo, start, end, tz, show_individuals, anonymize,
            min_group_size):
    c = empty_commits(start, end)
    daily = {d["date"]: d for d in c["daily"]}
    monthly = {m["label"]: m for m in c["byMonth"]}
    authors = Counter()

    span = (end - start).days + 1
    prev_start = date.fromordinal(start.toordinal() - span)
    log = git(repo, "log", "--all",
              f"--since={prev_start.isoformat()}",
              f"--until={end.isoformat()} 23:59:59",
              "--pretty=format:%aI|%an|%P")
    prev_total = 0
    for line in log.splitlines():
        if not line.strip():
            continue
        iso, author, parents = line.split("|", 2)
        dt = datetime.fromisoformat(iso).astimezone(tz)
        d = dt.date()
        if prev_start <= d < start:
            prev_total += 1
            continue
        if not (start <= d <= end):
            continue
        c["total"] += 1
        daily[d.isoformat()]["value"] += 1
        monthly[f"{d.year:04d}-{d.month:02d}"]["value"] += 1
        c["byHour"][dt.hour] += 1
        authors[author] += 1
        if len(parents.split()) > 1:
            c["mergeCommits"] += 1
    c["previousPeriodTotal"] = prev_total
    c["contributorCount"] = len(authors)

    tags = []
    for line in git(repo, "tag", "--list", "--sort=creatordate",
                    "--format=%(refname:short)|%(creatordate:iso-strict)"
                    ).splitlines():
        if "|" not in line:
            continue
        name, iso = line.rsplit("|", 1)
        d = datetime.fromisoformat(iso).astimezone(tz).date()
        tags.append((name, d))
    for i, (name, d) in enumerate(tags):
        if not (start <= d <= end):
            continue
        base = tags[i - 1][0] if i > 0 else None
        stat = git(repo, "diff", "--shortstat",
                   *([base, name] if base else
                     ["4b825dc642cb6eb9a060e54bf8d69288fbee4904", name]))
        changed = sum(int(n) for n in
                      re.findall(r"(\d+) (?:insertion|deletion)", stat))
        c["releases"].append({"label": name, "date": d.isoformat(),
                              "changedLines": changed})
    finalize_commits(c)
    individuals, suppressed = apply_privacy(
        authors, show_individuals, anonymize, min_group_size)
    return c, individuals, suppressed


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--repo", action="append", required=True,
                   help="対象リポジトリ（複数指定可）")
    p.add_argument("--year", type=int, help="対象年（--from/--to の省略形）")
    p.add_argument("--from", dest="start")
    p.add_argument("--to", dest="end")
    p.add_argument("--timezone", default="Asia/Tokyo",
                   help="日付・時刻の集計タイムゾーン（既定 Asia/Tokyo）")
    p.add_argument("--out", default="-")
    p.add_argument("--show-individuals", action="store_true",
                   help="個人別集計を含める（デフォルトは含めない）")
    p.add_argument("--no-anonymize", action="store_true",
                   help="個人名をそのまま出す（デフォルトは匿名化）")
    p.add_argument("--min-group-size", type=int, default=5,
                   help="これ未満の人数では個人別を出さない（既定 5）")
    a = p.parse_args()
    if a.year:
        start, end = date(a.year, 1, 1), date(a.year, 12, 31)
    elif a.start and a.end:
        start = date.fromisoformat(a.start)
        end = date.fromisoformat(a.end)
    else:
        p.error("--year か --from/--to のどちらかが必要")
    tz = ZoneInfo(a.timezone)
    privacy = {"showIndividuals": a.show_individuals,
               "anonymize": not a.no_anonymize,
               "minGroupSize": a.min_group_size}
    data = base_metrics(start, end, a.timezone, privacy)
    total = empty_commits(start, end)
    all_individuals, suppressed = [], None
    for repo in a.repo:
        c, individuals, sup = collect(
            repo, start, end, tz, a.show_individuals,
            not a.no_anonymize, a.min_group_size)
        add_commits(total, c)
        data["sources"].append(
            {"kind": "git", "name": os.path.basename(
                os.path.abspath(repo))})
        if individuals:
            all_individuals.extend(individuals)
        suppressed = suppressed or sup
    data["metrics"]["commits"] = total
    data["availability"]["commits"] = {"available": True}
    if all_individuals:
        data["individuals"] = all_individuals
    elif suppressed:
        data["privacy"]["individualsSuppressedReason"] = suppressed
    dump(data, a.out)


if __name__ == "__main__":
    main()
