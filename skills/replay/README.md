# replay

YouTube Recap / Apple Music Replay のような「1年の振り返り」コンテンツを、
AIエージェントのスキルとして簡単に作るための汎用基盤。

エンジニアチームの共通基盤である Git を一次データとして、
「何をリリースしたか」「どれくらいコミット／PRされたか」を物語化し、
Three.js を使った映像表現で再生する。

## 設計の核：3層分離

```
[Collector]        [Story / Scene Spec]       [Player]
Git / タスク管理  →  AIが集計・構成して    →   Three.js（3Dステーション＋カメラワーク）
ツール等のアダプタ    シーン仕様JSONを生成       で再生・動画化
```

- **Collector**: データ取得。Git が標準装備。タスク管理ツール（Jira / Linear /
  GitHub Issues / Backlog 等）はアダプタとして差し替え可能。
  会社・チームごとに違うツール事情はここで吸収する。
- **Scene Spec**: 中間表現のJSON。AIはこのJSONを作ることだけに集中する。
  スキーマは `schema/scene-spec.schema.json`。
- **Player**: シーン仕様を受け取って再生する汎用プレイヤー。
  表現エンジンはデータ源から独立しているので、どの会社でも共通で使える。

## プライバシー設計

個人パフォーマンスを見せたくない組織は多い。デフォルトは安全側に倒す。

- `privacy.showIndividuals: false` がデフォルト。個人ランキングは出さない
- 個人を出す場合も `privacy.anonymize: true` で匿名化できる
- `privacy.minGroupSize` 未満のグループ集計は表示しない（個人特定の防止）
- 公開リポジトリには汎用部分だけを置き、業務データ・固有ロジックは含めない

設定例は `examples/config.example.yaml`。

## 使い方（MVP）

1. Git リポジトリで集計する
   ```bash
   python3 collectors/git_stats.py --repo /path/to/repo --year 2026 --out stats.json
   ```
2. AIエージェントに `skill/SKILL.md` を読ませ、stats.json から
   シーン仕様JSONを生成させる（手書きでもよい。例は `examples/scene-spec.example.json`）
3. プレイヤーで再生する
   ```bash
   cd skills/replay && python3 -m http.server 8000
   # http://localhost:8000/player/?spec=../examples/scene-spec.example.json
   ```
   `?spec=` を付けなければ内蔵サンプル spec で再生される。プレイヤーは
   Three.js を同梱（`player/assets/three.min.js`、MIT）しているので
   オフラインでも同じ画で再生できる。

## シーンの型

| 型 | 用途 |
|---|---|
| `opening` | タイトル・導入 |
| `big-number` | 数字がドンと出る（総コミット数など） |
| `ranking` | トップNが順に現れる（リリース、リポジトリ等） |
| `timeline` | 月ごとの推移 |
| `finale` | 締め・来年への一言 |

## ロードマップ

- [ ] タスク管理アダプタ（GitHub Issues / Jira / Linear）のリファレンス実装
- [ ] スプリント／ベロシティのシーン型
- [ ] ヘッドレスフレーム書き出し → ffmpeg で MP4 化
- [ ] テーマ（配色・フォント）の差し替え

## ライセンス

MIT（予定）
