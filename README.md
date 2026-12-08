# news_video_maker

海外テックニュース・論文を日本語ナレーション付きの YouTube Shorts に自動変換・投稿するツール。

## アーキテクチャ

```
scripts/run_pipeline.py
  1. Codex CLI で情報収集を進め、台本と背景画像を生成
  2. Python で音声合成・動画合成・技術検証
  3. Codex CLI で映像を確認し、メタデータ生成と投稿を進める
```

### ニュースモード（デフォルト）

| ステージ | 処理内容 | 実装 |
|---|---|---|
| 1 | RSS からニュース記事を取得 | Python (feedparser) |
| 2 | 記事選定・日本語要約 | Codex |
| 3 | 日本語ナレーション台本の生成 | Codex |
| 4 | 背景画像の生成・動画合成と検証 | Codex ImageGen・VOICEVOX・Playwright・MoviePy・FFmpeg |
| 5 | メタデータの生成、YouTube へのアップロードとコメント投稿 | Codex・YouTube Data API v3 |

### 論文モード（`--mode paper`）

ステージ1で arXiv や Hugging Face Daily Papers から論文を取得し、ステージ2〜3で論文を選定・要約して台本にする。ステージ4以降はニュースモードと共通。

ステージ間のデータは `.cache/pipeline/<run_id>/` 以下の JSON ファイルで受け渡す。

## セットアップ

### 前提条件

- Python 3.12+
- [uv](https://docs.astral.sh/uv/)
- [VOICEVOX](https://voicevox.hiroshiba.jp/)（ローカルで起動しておく、または自動起動）
- [Codex CLI](https://learn.chatgpt.com/docs/cli)（実行するユーザーで `codex login`。内蔵 ImageGen を利用できる ChatGPT アカウントを使用）
- [FFmpeg](https://ffmpeg.org/download.html)（`ffmpeg` と `ffprobe` を PATH に追加）

### インストール

```bash
uv sync
uv run playwright install chromium
codex login status
```

### 環境変数

`.env.example` をコピーして `.env` を作成し、各キーを設定する。

```bash
cp .env.example .env
```

| 変数名 | 説明 |
|---|---|
| `YOUTUBE_CLIENT_SECRET_PATH` | OAuth 2.0 クライアントシークレットのパス |
| `YOUTUBE_PRIVACY` | 公開設定 (`public` / `unlisted` / `private`) |
| `CHANNEL_NAME` | チャンネル名 |
| `CHANNEL_HASHTAGS` | ハッシュタグ |
| `CHANNEL_DESCRIPTION_FOOTER` | 説明欄のフッター |
| `VOICEVOX_URL` | VOICEVOX エンジンの URL（デフォルト: `http://localhost:50021`） |

Codex CLI の設定は[スケジューラーの手順](docs/codex_scheduler.md)を参照。内蔵 ImageGen は Codex のログインを使用する。

## 使い方

### パイプライン一括実行

```bash
# ニュースモード（デフォルト）
uv run python scripts/run_pipeline.py

# 論文モード
uv run python scripts/run_pipeline.py --mode paper

# YouTube 投稿をスキップ（動画生成まで）
uv run python scripts/run_pipeline.py --dry-run

# 翌日 08:00 JST に公開予約
uv run python scripts/run_pipeline.py --publish-time 8:00

# 同じ実行のステージ3（台本生成）から再開して、動画を検証する
uv run python scripts/run_pipeline.py --run-id <run_id> --from-stage 3 --dry-run
```

### 定期スケジューラー

指定した時刻スロットに動画が予約済みかチェックし、不足分を自動生成・投稿する。

```bash
uv run python scripts/scheduler.py --once --config config/schedule.yml
```

Windows タスクスケジューラーからは `scripts\scheduler.bat` で同じ処理を実行できる。定期実行と個別実行のどちらも、従来の Claude Code 経路を使う場合は `--engine claude` を指定する。

## プロジェクト構成

```
src/news_video_maker/
  config.py             # 設定読み込み
  pipeline_codex.py     # Codex CLI パイプライン制御
  pipeline.py           # Claude Code 用パイプライン制御
  history.py            # 投稿履歴管理
  fetcher/
    rss.py              # RSS フィード取得
    paper.py            # arXiv / HuggingFace 論文取得
    models.py           # データモデル
    post_comments.py    # YouTube コメント取得
  video/
    tts.py              # VOICEVOX 音声合成
    visuals.py          # Playwright + HTML/CSS による映像素材生成
    composer.py         # 動画合成
    background.py       # Claude Code 用の Stable Diffusion 背景画像生成
    validator.py        # 動画バリデーション
  uploader/
    youtube.py          # YouTube アップロード
scripts/
  run_pipeline.py       # パイプライン実行エントリーポイント
  scheduler.py          # 定期スケジューラー
specs/                  # 仕様書
.claude/commands/       # Claude Code カスタムコマンド
output/                 # 生成動画
.cache/                 # 中間ファイル（音声・画像・パイプラインデータ）
```

## 動画生成の仕組み

- **音声合成**: VOICEVOX（ローカル実行、高品質日本語 TTS）
- **映像**: Playwright + HTML/CSS でフレームをレンダリング → moviepy で合成
  - 字幕: 黄色テキスト＋黒縁取り（YouTube Shorts セーフゾーン準拠）
  - タイトル: 白テキスト＋左赤ボーダー
  - Ken Burns 効果（ズームイン＋左右パン）
- **背景画像**: セクションごとの台本をもとに Codex の内蔵 ImageGen で生成。`.cache/images/<run_id>/codex/` に保存して動画の背景に使い、末尾の案内には最後の画像を再利用する。

## 仕様書

各モジュールの詳細な仕様は `specs/` ディレクトリを参照。

## ライセンス

Private
