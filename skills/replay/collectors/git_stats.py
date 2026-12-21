#!/usr/bin/env python3
"""Git リポジトリから正規化メトリクス v1 を作る標準 Collector。

プレイヤーの全シーン型が要求するデータを出す:
総量 / 月別 / 日別（heatmap）/ 時間帯別（activity-clock）/
最大の1日（biggest-day）/ 前期間総量（comparison）/
リリース（ranking、変更行数つき）。

PR 数・マージ率は Git だけでは数えられないので出さない
（availability.pullRequests=false）。マージコミット数は別項目。

日付・時刻は author date を --timezone に変換して集計する。

複数 repo を渡したとき、作者数は repo をまたいで重複を除いた人数にする
（同じ人を repo の数だけ数えない）。bot などは --exclude-authors で外せる。
リリースは tag から作り、どの repo のものか分かるよう repo を付ける。
リリース以外の tag（backup/ 等）は --tag-pattern で絞る。
前期間は既定で「1年前の同じ日付」（--previous last-year）。期間が年の
途中で終わっても、去年の同じ範囲と比べられる。直前の同じ日数と
比べたいときは --previous preceding。
"""
import argparse
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import date, datetime, timedelta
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


def shift_year(d, years):
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # 2/29
        return d.replace(year=d.year + years, day=28)


def previous_period(start, end, mode):
    if mode == "last-year":
        return shift_year(start, -1), shift_year(end, -1)
    span = (end - start).days + 1
    return start - timedelta(days=span), start - timedelta(days=1)


def collect(repo, start, end, tz, prev, exclude, tag_re, repo_name):
    c = empty_commits(start, end)
    daily = {d["date"]: d for d in c["daily"]}
    monthly = {m["label"]: m for m in c["byMonth"]}
    authors = Counter()

    prev_start, prev_end = prev
    # 前後1日広めに取り、タイムゾーン変換後の日付で絞る
    log = git(repo, "log", "--all",
              f"--since={(min(prev_start, start) - timedelta(days=1)).isoformat()}",
              f"--until={(end + timedelta(days=1)).isoformat()} 23:59:59",
              "--pretty=format:%aI|%an|%P")
    prev_total = 0
    for line in log.splitlines():
        if not line.strip():
            continue
        iso, author, parents = line.split("|", 2)
        if exclude and exclude.search(author):
            continue
        dt = datetime.fromisoformat(iso).astimezone(tz)
        d = dt.date()
        if prev_start <= d <= prev_end:
            prev_total += 1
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
    c["previousPeriod"] = {"from": prev_start.isoformat(),
                           "to": prev_end.isoformat()}
    c["contributorCount"] = len(authors)

    tags = []
    for line in git(repo, "tag", "--list", "--sort=creatordate",
                    "--format=%(refname:short)|%(creatordate:iso-strict)"
                    ).splitlines():
        if "|" not in line:
            continue
        name, iso = line.rsplit("|", 1)
        if tag_re and not tag_re.search(name):
            continue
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
        c["releases"].append({"label": name, "repo": repo_name,
                              "date": d.isoformat(),
                              "changedLines": changed})
    finalize_commits(c)
    return c, authors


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
    p.add_argument("--exclude-authors", metavar="REGEX",
                   help=r"数えない作者名の正規表現（例: '\[bot\]$|MachineAccount'）")
    p.add_argument("--tag-pattern", metavar="REGEX",
                   help="リリースとして数える tag 名の正規表現（例: '^v?[0-9]'）。"
                        "既定は全 tag")
    p.add_argument("--previous", choices=["last-year", "preceding"],
                   default="last-year",
                   help="前期間の取り方。last-year=1年前の同じ日付（既定）、"
                        "preceding=直前の同じ日数")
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
    prev = previous_period(start, end, a.previous)
    exclude = re.compile(a.exclude_authors) if a.exclude_authors else None
    tag_re = re.compile(a.tag_pattern) if a.tag_pattern else None
    all_authors = Counter()
    for repo in a.repo:
        name = os.path.basename(os.path.abspath(repo))
        c, authors = collect(repo, start, end, tz, prev, exclude, tag_re,
                             name)
        add_commits(total, c)
        all_authors.update(authors)
        data["sources"].append({"kind": "git", "name": name,
                                "commits": c["total"],
                                "previousPeriodTotal":
                                    c["previousPeriodTotal"],
                                "releases": len(c["releases"])})
    # repo をまたいで同じ作者名は1人として数える
    total["contributorCount"] = len(all_authors)
    total["previousPeriod"] = {"from": prev[0].isoformat(),
                               "to": prev[1].isoformat()}
    if exclude:
        data["privacy"]["excludedAuthorsPattern"] = a.exclude_authors
    all_individuals, suppressed = apply_privacy(
        all_authors, a.show_individuals, not a.no_anonymize,
        a.min_group_size)
    data["metrics"]["commits"] = total
    data["availability"]["commits"] = {"available": True}
    if all_individuals:
        data["individuals"] = all_individuals
    elif suppressed:
        data["privacy"]["individualsSuppressedReason"] = suppressed
    dump(data, a.out)


if __name__ == "__main__":
    main()
