#!/usr/bin/env python3
"""Git リポジトリから Replay 用の集計JSONを作る標準Collector。

個人名はデフォルトで出力しない（--show-individuals を付けた場合のみ、
かつ匿名化がデフォルト）。集計の契約（出力JSONの形）はアダプタ共通。
"""
import argparse
import json
import subprocess
import sys
from collections import Counter


def git(repo, *args):
    r = subprocess.run(["git", "-C", repo, *args],
                       capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"git error in {repo}: {r.stderr.strip()}")
    return r.stdout


def collect(repo, year, show_individuals, anonymize):
    since, until = f"{year}-01-01", f"{year}-12-31"
    log = git(repo, "log", f"--since={since}", f"--until={until}",
              "--pretty=format:%ad|%an", "--date=format:%Y-%m")
    months, authors = Counter(), Counter()
    total = 0
    for line in log.splitlines():
        if not line.strip():
            continue
        month, author = line.split("|", 1)
        months[month] += 1
        authors[author] += 1
        total += 1
    tags = [t for t in git(repo, "tag", "--list",
                            "--sort=creatordate").splitlines() if t.strip()]
    # 対象年のタグだけに絞る
    year_tags = []
    for t in tags:
        d = git(repo, "log", "-1", "--pretty=format:%ad",
                "--date=format:%Y", t).strip()
        if d == str(year):
            year_tags.append(t)
    result = {
        "repo": repo,
        "year": year,
        "totalCommits": total,
        "commitsByMonth": {m: months.get(f"{year}-{m:02d}", 0)
                           for m in range(1, 13)},
        "releases": year_tags,
        "contributorCount": len(authors),
    }
    if show_individuals:
        if anonymize:
            result["individuals"] = [
                {"label": f"メンバー{chr(65 + i)}", "commits": c}
                for i, (_, c) in enumerate(authors.most_common())]
        else:
            result["individuals"] = [
                {"label": a, "commits": c}
                for a, c in authors.most_common()]
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--repo", action="append", required=True,
                   help="対象リポジトリ（複数指定可）")
    p.add_argument("--year", type=int, required=True)
    p.add_argument("--out", default="-")
    p.add_argument("--show-individuals", action="store_true",
                   help="個人別集計を含める（デフォルトは含めない）")
    p.add_argument("--no-anonymize", action="store_true",
                   help="個人名をそのまま出す（デフォルトは匿名化）")
    a = p.parse_args()
    data = {"year": a.year,
            "repos": [collect(r, a.year, a.show_individuals,
                               not a.no_anonymize) for r in a.repo]}
    data["totalCommits"] = sum(r["totalCommits"] for r in data["repos"])
    out = json.dumps(data, ensure_ascii=False, indent=2)
    if a.out == "-":
        print(out)
    else:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(out + "\n")


if __name__ == "__main__":
    main()
