#!/usr/bin/env python3
"""player と scene-spec を、ダブルクリックで開ける1枚の HTML にまとめる。

Three.js と spec を埋め込むので、Web サーバーも Claude のアカウントも要らない。
フォントは Google Fonts から読む（オフラインでは代わりのフォントで表示される）。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PLAYER_DIR = Path(__file__).resolve().parent.parent / "player"
THREE_TAG = '<script src="assets/three.min.js"></script>'


def bundle(spec: dict, title: str | None) -> str:
    html = (PLAYER_DIR / "index.html").read_text(encoding="utf-8")
    three = (PLAYER_DIR / "assets" / "three.min.js").read_text(encoding="utf-8")
    if html.count(THREE_TAG) != 1:
        raise SystemExit("player/index.html に three.min.js の読み込みが1つだけ見つかりません")
    # </script> で埋め込みが閉じないよう、JSON の "</" を "<\/" にする（JSON として同じ値）
    spec_json = json.dumps(spec, ensure_ascii=False).replace("</", "<\\/")
    three_safe = three.replace("</script", "<\\/script")
    html = html.replace(
        THREE_TAG,
        f"<script>{three_safe}</script>\n"
        f'<script type="application/json" id="replay-spec">{spec_json}</script>',
    )
    if title:
        start, end = html.index("<title>"), html.index("</title>")
        html = html[: start + len("<title>")] + title + html[end:]
    return html


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", help="scene-spec の JSON")
    parser.add_argument("-o", "--out", required=True, help="書き出す HTML")
    parser.add_argument("--title", help="ブラウザのタブに出す題")
    args = parser.parse_args()
    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    out = Path(args.out)
    out.write_text(bundle(spec, args.title), encoding="utf-8")
    sys.stderr.write(f"{out} ({out.stat().st_size // 1024} KB)\n")


if __name__ == "__main__":
    main()
