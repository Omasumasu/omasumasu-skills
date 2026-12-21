# replay

YouTube Recap / Apple Music Replay のような「1年の振り返り」コンテンツを、
AIエージェントのスキルとして簡単に作るための汎用基盤。

エンジニアチームの共通基盤である Git を一次データとして、
「何をリリースしたか」「どれくらいコミット／PRされたか」を物語化し、
Three.js を使った映像表現で再生する。

## 設計の核：3層分離

```
[Collector]        [Story / Scene Spec]       [Player]
Git / タスク管理  →  AIが集計・構成して    →   Three.js（紙の街の地区をカメラが旅する）
ツール等のアダプタ    シーン仕様JSONを生成       単一世界観で再生・動画化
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

1. Git リポジトリで集計する（出力は正規化メトリクス v1。
   契約は `schema/metrics.schema.json`）
   ```bash
   python3 collectors/git_stats.py --repo /path/to/repo --year 2026 --out metrics.json
   ```
   タスク管理ツール（Jira / Linear / Backlog / GitHub Issues 等）は
   CSV エクスポートをマッピングで吸収して統合できる:
   ```bash
   python3 collectors/task_csv.py --csv tasks.csv \
     --mapping examples/task-mapping.example.json --year 2026 --out tasks.json
   python3 collectors/merge_metrics.py metrics.json tasks.json --out all.json
   ```
   複数 repo は `--repo` を並べる。bot は `--exclude-authors`、
   リリース以外の tag は `--tag-pattern` で外せる。年の途中までの集計は
   `--from 2026-01-01 --to 2026-12-21`（前期間は1年前の同じ日付）。
   CSV を書き出せないツールは、検索の件数を `collectors/task_counts.py`
   に渡す（例 `examples/task-counts.example.json`）。
   取れない数字（Git だけでは数えられない PR 数など）は 0 ではなく
   `availability` に理由つきで残る。AI はそこにある数字だけを使う。
2. AIエージェントに `skill/SKILL.md` を読ませ、metrics.json から
   シーン仕様JSONを生成させる（手書きでもよい。例は `examples/scene-spec.example.json`）。
   生成後は決定的に検証する:
   ```bash
   python3 tools/validate_spec.py spec.json --metrics metrics.json
   ```
3. プレイヤーで再生する
   ```bash
   cd skills/replay && python3 -m http.server 8000
   # http://localhost:8000/player/?spec=../examples/scene-spec.example.json
   ```
   配るときは `python3 tools/bundle_html.py spec.json -o replay.html` で
   1枚の HTML にする（Three.js と spec を埋め込むので、ファイルを
   ダブルクリックで開ける）。Web に置くなら `player/` を丸ごとコピーして
   同じフォルダに `spec.json` を置く（`?spec=` なしでそれを再生する。
   iframe 表示でも動く）。
   `?spec=` も `spec.json` も無ければ `examples/scene-spec.example.json` を読み、
   読めない配置では内蔵サンプル spec（example と同一内容）で再生される。
   プレイヤーは Three.js を同梱（`player/assets/three.min.js`、MIT）して
   いるのでオフラインでも再生できる（Webフォントが読めない環境では
   システムフォントにフォールバックする）。
   音は WebAudio 生成ビート（BPM126、外部音源なし）。シーン尺を小節に
   量子化して遷移を小節頭に同期させる。♪ボタンで切替、`?sound=0` で無音。
   ⬇ポスターボタンで今のシーンを縦型9:16（1080×1920）PNGとして保存できる。
   カウンターとメーターは滑らかなイージングで上がり、文字は静止する。
   見出し・数字・説明などの文字は紙のプレートに載せ、3D景色と被って
   読めなくならないようにする。最初／最後のシーンでは前へ／次へボタンが
   無効になり、終幕で自動再生は止まる（繰り返しは「もう一度」ボタン）。
   フィナーレでは全地区の実績（月別ビル＝月別値の実比例、ドーナツ、時計、
   52週、比較柱、リリース駅）が1つの街に再構成されて滑らかに育つ。
   画面とポスターで紙グレイン／ハーフトーン／影色を統一している。

## シーンの型

単一世界観「紙の街（Paper City）」の10地区をカメラが旅する。
テーマ切替はなく、配色はクリーム×インクネイビー×イエロー/ティール/
コーラルの独自パレット。可視化は全て実比例（ドット数=値、ビルの高さ、
ドーナツの割合、柱の高さなど）。

| 型 | 景色 | 用途 |
|---|---|---|
| `opening` | 朝の紙の街 | タイトル・導入 |
| `big-number` | 夜空のドット壁 | 総量（1ドット=1コミット） |
| `heatmap` | 棚田のヒートマップ | 365日の足あと（`daily` の濃淡） |
| `activity-clock` | 黄色い空の時計塔 | 24時間の活動分布（放射バー） |
| `timeline` | 夕焼けのバー都市 | 月ごとの推移（ビルの高さ） |
| `ranking` | リリース列車 | リリース等（積み木の高さ=変更数） |
| `proportion` | ティールの海 | マージ率など（ドーナツが割合で満ちる） |
| `biggest-day` | 祭りの夜 | 最大の1日（花火） |
| `comparison` | 方眼紙の柱 | 前年比（柱の実比例＋増えた分） |
| `finale` | 夜明けのパノラマ | 締め・来年への一言 |

進捗セグメント（クリックで移動）・前後ボタン・一時停止・もう一度再生・
キーボード（←/→/Space）・モバイル表示に対応。

## ロードマップ

- [x] 正規化メトリクス v1 + 汎用タスクCSVアダプタ（マッピング方式）
- [ ] ホスティング側アダプタ（GitHub PR 数・マージ率）
- [ ] スプリント／ベロシティのシーン型
- [x] 音（ビート同期）と縦型9:16／ポスター書き出し
- [ ] ヘッドレスフレーム書き出し → ffmpeg で MP4 化
- [ ] 別テーマ（色替えではなく世界観ごと深く作る場合のみ）

## ライセンス

MIT（予定）
