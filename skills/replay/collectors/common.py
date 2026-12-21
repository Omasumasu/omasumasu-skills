"""正規化メトリクス v1 の共通部品。

アダプタ（Git / Jira / Linear / Backlog / GitHub Issues / CSV …）は
ツール固有の概念をここで吸収し、同じ形のメトリクスを出す。
「取れない数字」は 0 ではなく availability=false + 理由で表す。
AI がシーン仕様を作るときに数字を捏造しないための契約。
"""
import json
from collections import Counter
from datetime import date, timedelta


def daterange(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def empty_commits(start: date, end: date):
    return {
        "total": 0,
        "previousPeriodTotal": None,
        "byMonth": [{"label": f"{y:04d}-{m:02d}", "value": 0}
                    for y, m in _months(start, end)],
        "daily": [{"date": d.isoformat(), "value": 0}
                  for d in daterange(start, end)],
        "byHour": [0] * 24,
        "biggestDay": None,
        "mergeCommits": 0,
        "contributorCount": 0,
        "releases": [],
    }


def _months(start: date, end: date):
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        yield y, m
        m += 1
        if m == 13:
            y, m = y + 1, 1


def finalize_commits(c):
    """daily から biggestDay を確定させる（同数は早い日）。"""
    best = max(c["daily"], key=lambda x: x["value"], default=None)
    c["biggestDay"] = ({"date": best["date"], "value": best["value"]}
                       if best and best["value"] > 0 else None)
    c["releases"].sort(key=lambda r: r["date"])
    return c


def add_commits(dst, src):
    dst["total"] += src["total"]
    dst["mergeCommits"] += src["mergeCommits"]
    # 作者数は repo をまたいで重複を除く必要があるため、合算せず
    # 呼び出し側（作者の集合を持つ側）で確定させる
    dst["contributorCount"] = max(dst["contributorCount"],
                                  src["contributorCount"])
    if src.get("previousPeriodTotal") is not None:
        dst["previousPeriodTotal"] = (dst["previousPeriodTotal"] or 0) \
            + src["previousPeriodTotal"]
    for a, b in zip(dst["byMonth"], src["byMonth"]):
        a["value"] += b["value"]
    for a, b in zip(dst["daily"], src["daily"]):
        a["value"] += b["value"]
    for i in range(24):
        dst["byHour"][i] += src["byHour"][i]
    dst["releases"].extend(src["releases"])
    return finalize_commits(dst)


def base_metrics(start, end, timezone, privacy):
    return {
        "schemaVersion": 1,
        "period": {"from": start.isoformat(), "to": end.isoformat(),
                   "timezone": timezone},
        "sources": [],
        "privacy": privacy,
        "availability": {
            "commits": {"available": False, "reason": "no git collector run"},
            "pullRequests": {
                "available": False,
                "reason": "git alone cannot count PRs; needs a hosting "
                          "adapter (GitHub/GitLab/Bitbucket). Merge-commit "
                          "count is reported separately and is not a PR count."},
            "tasks": {"available": False, "reason": "no task adapter run"},
        },
        "metrics": {"commits": None, "pullRequests": None, "tasks": None},
    }


def apply_privacy(authors: Counter, show_individuals, anonymize,
                  min_group_size):
    """個人別集計をプライバシー設定で強制する。

    minGroupSize 未満の集団では、show_individuals が真でも出さない
    （少人数だと匿名化しても特定できるため）。匿名ラベルは
    人数が何人でも壊れない連番にする。
    戻り値: (individuals or None, suppressed_reason or None)
    """
    if not show_individuals:
        return None, "showIndividuals=false"
    if len(authors) < min_group_size:
        return None, (f"contributorCount {len(authors)} < "
                      f"minGroupSize {min_group_size}")
    ranked = authors.most_common()
    if anonymize:
        return ([{"label": f"メンバー{i + 1}", "commits": c}
                 for i, (_, c) in enumerate(ranked)], None)
    return ([{"label": a, "commits": c} for a, c in ranked], None)


def dump(data, out):
    text = json.dumps(data, ensure_ascii=False, indent=2)
    if out == "-":
        print(text)
    else:
        with open(out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
