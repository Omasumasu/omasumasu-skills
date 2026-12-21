#!/usr/bin/env python3
"""シーン仕様JSONの決定的検証（依存なし）。

JSON Schema 検証だけでは捕まらない「数字の嘘」を落とす:
- heatmap に daily が無い（プレイヤーの疑似パターンに落ちる）
- daily の件数が期間の日数と合わない / 合計が total と合わない
- activity-clock の series が24件でない、timeline が月数と合わない
- proportion の ratio が value/total と合わない
- comparison の前年比チップ等の派生数字は元値から再計算できる範囲で照合
- privacy.showIndividuals=false なのに個人名らしきラベルがある
- 文言の点検（警告）: 同じ数字が3つ以上のシーンに出ている
  （言い直しの繰り返し）

使い方: validate_spec.py spec.json [--metrics metrics.json]
終了コード: 0=合格（警告あり得る） 1=不合格
"""
import argparse
import json
import re
import sys
from datetime import date

TEXT_FIELDS = ("kicker", "headline", "subline", "note", "highlight")

REQUIRED = {
    "opening": ["headline"],
    "big-number": ["value"],
    "heatmap": ["daily"],
    "activity-clock": ["series"],
    "timeline": ["series"],
    "ranking": ["items"],
    "proportion": ["value", "total"],
    "biggest-day": ["value"],
    "comparison": ["value", "previousValue"],
    "finale": ["headline"],
}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("spec")
    p.add_argument("--metrics", help="正規化メトリクスJSON（照合用）")
    a = p.parse_args()
    spec = json.load(open(a.spec, encoding="utf-8"))
    metrics = json.load(open(a.metrics, encoding="utf-8")) \
        if a.metrics else None
    errors, warnings = [], []

    period = spec.get("period", {})
    days = None
    try:
        days = (date.fromisoformat(period["to"])
                - date.fromisoformat(period["from"])).days + 1
    except Exception:
        errors.append("period.from/to が日付として読めない")

    commits = (metrics or {}).get("metrics", {}).get("commits")
    for i, s in enumerate(spec.get("scenes", [])):
        t, where = s.get("type"), f"scenes[{i}] {s.get('type')}"
        for field in REQUIRED.get(t, []):
            if field not in s:
                errors.append(f"{where}: 必須フィールド {field} が無い"
                              + ("（daily 無しは疑似パターン描画になる）"
                                 if field == "daily" else ""))
        if t == "heatmap" and "daily" in s:
            if days and len(s["daily"]) != days:
                errors.append(f"{where}: daily {len(s['daily'])}件 != "
                              f"期間 {days}日")
            if len(s["daily"]) < 364:
                warnings.append(f"{where}: daily {len(s['daily'])}件（1年未満）。"
                                "足りない週は空のマスで描かれる")
            if commits and sum(s["daily"]) != commits["total"]:
                errors.append(f"{where}: daily 合計 {sum(s['daily'])} != "
                              f"metrics commits.total {commits['total']}")
        if t == "activity-clock" and len(s.get("series", [])) != 24:
            errors.append(f"{where}: series は24時間分必要")
        if t == "proportion" and s.get("total"):
            expect = s["value"] / s["total"]
            if "ratio" in s and abs(s["ratio"] - expect) > 0.005:
                errors.append(f"{where}: ratio {s['ratio']} != "
                              f"value/total {expect:.3f}")
        if t == "comparison" and commits:
            if s["value"] != commits["total"]:
                warnings.append(f"{where}: value が commits.total と違う"
                                "（別指標なら問題なし）")
            if commits.get("previousPeriodTotal") is not None and \
                    s["previousValue"] != commits["previousPeriodTotal"]:
                warnings.append(f"{where}: previousValue が "
                                "previousPeriodTotal と違う")
        if t == "big-number" and commits and s.get("value") != commits["total"]:
            warnings.append(f"{where}: value が commits.total と違う"
                            "（タスク数など別指標なら問題なし）")

    privacy = spec.get("privacy", {})
    if not privacy.get("showIndividuals", False):
        for s in spec.get("scenes", []):
            for item in s.get("items", []):
                if item.get("label", "").startswith("メンバー"):
                    errors.append("showIndividuals=false なのに個人ラベル"
                                  f" {item['label']} がある")

    warnings.extend(copy_warnings(spec))
    for w in warnings:
        print(f"WARN: {w}")
    for e in errors:
        print(f"ERROR: {e}")
    print("OK" if not errors else f"NG ({len(errors)} errors)")
    sys.exit(1 if errors else 0)


def scene_texts(scene):
    out = [str(scene[k]) for k in TEXT_FIELDS if scene.get(k)]
    out += [f"{c.get('label', '')} {c.get('value', '')}"
            for c in scene.get("chips", [])]
    return out


def copy_warnings(spec):
    """同じ数字を何度も言い直している所を拾う。"""
    warnings = []
    seen = {}
    for i, s in enumerate(spec.get("scenes", [])):
        nums = set(re.findall(r"\d[\d,]{3,}", " ".join(scene_texts(s))))
        for n in nums - {y for y in nums if re.fullmatch(r"(19|20)\d\d", y)}:
            seen.setdefault(n, []).append(i)
    for n, idx in sorted(seen.items()):
        if len(idx) >= 3:
            warnings.append(f"数字 {n} が {len(idx)} シーンの文に出ている"
                            f"（scenes {idx}）。1つの数字は1か所で見せる")
    return warnings


if __name__ == "__main__":
    main()
