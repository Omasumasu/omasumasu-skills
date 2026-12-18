#!/usr/bin/env python3
"""複数の Collector 出力（正規化メトリクス v1）を1つに統合する。

例: git_stats.py の出力 + task_csv.py の出力 → AI に渡す1ファイル。
期間が食い違う入力はエラーにする（黙って混ぜない）。
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import dump


def main():
    p = argparse.ArgumentParser()
    p.add_argument("inputs", nargs="+")
    p.add_argument("--out", default="-")
    a = p.parse_args()
    merged = None
    for path in a.inputs:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if data.get("schemaVersion") != 1:
            sys.exit(f"{path}: schemaVersion 1 ではない")
        if merged is None:
            merged = data
            continue
        if data["period"] != merged["period"]:
            sys.exit(f"{path}: period が他と食い違う "
                     f"({data['period']} vs {merged['period']})")
        merged["sources"].extend(data["sources"])
        for key, value in data["metrics"].items():
            if value is not None:
                if merged["metrics"].get(key) is not None:
                    sys.exit(f"{path}: metrics.{key} が重複している")
                merged["metrics"][key] = value
        for key, value in data["availability"].items():
            if value.get("available"):
                merged["availability"][key] = value
        if data.get("individuals"):
            merged.setdefault("individuals", []).extend(data["individuals"])
    dump(merged, a.out)


if __name__ == "__main__":
    main()
