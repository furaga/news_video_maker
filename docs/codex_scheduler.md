# Codex版スケジューラー

`scripts/scheduler.bat` と `scripts/run_pipeline.py` は既定で Codex を使います。
`scripts/scheduler_codex.bat` も使用できます。Claude Code を使う場合は `--engine claude` を指定します。
予約枠、`.env`、VOICEVOX、YouTube認証などは従来の設定を共用します。

## 準備

実行する Windows ユーザーで `codex --version` と `codex login status` を確認します。
内蔵画像生成を使えるバージョンをインストールし、未ログインなら `codex login` で ChatGPT にログインします。
背景画像の生成には Codex の内蔵 `image_gen` を使います。
PATHで見つからない場合、環境変数 `CODEX_BIN` にCodexの実行ファイルのフルパスを指定できます。
モデルを固定する場合は、ログインしたアカウントで利用可能なモデルを `CODEX_MODEL` に設定します。省略時は Codex CLI の設定を使います。
Windows で `elevated` サンドボックスの初期化に失敗する環境では、`CODEX_WINDOWS_SANDBOX=unelevated` でこのパイプラインの実行に限り切り替えられます。
`CODEX_BIN`、`CODEX_MODEL`、`CODEX_WINDOWS_SANDBOX` はプロジェクトルートの `.env` にも書けます。起動時に環境変数が渡されていれば、そちらが優先されます。

```bat
scripts\scheduler.bat
```

タスクスケジューラーからはこのバッチのフルパスを指定します。

## 確認と個別実行

```bat
rem YouTubeの予約状況確認のみ。動画生成・投稿なし（YouTube認証は必要）
scripts\scheduler.bat --dry-run

rem 個別に動画を生成・検証する。アップロードとコメント投稿はスキップ
uv run python scripts/run_pipeline.py --dry-run

rem 論文モード
uv run python scripts/run_pipeline.py --mode paper --dry-run

rem 指定実行のステージ3から再開
uv run python scripts/run_pipeline.py --run-id example_1 --from-stage 3 --dry-run
```

`scheduler` の `--dry-run` と `run_pipeline` の `--dry-run` は上記の通り動作が異なります。
スケジューラーは `config/schedule.yml` のモード・予約時刻を使います。
動画生成には PATH 上の `ffmpeg` と `ffprobe`、Playwright の Chromium、VOICEVOX が必要です。
`ffmpeg` と `ffprobe` をプロジェクトから探す場合は、両方が入ったフォルダーを `.env` の `FFMPEG_BIN_DIR` に指定できます。相対パスの基準はプロジェクトルートです。

## ログと権限

- スケジューラー: `logs/scheduler.log`（`scheduler_codex.bat` を使った場合は `logs/scheduler_codex.log`）
- Codex詳細: `logs/YYYYMMDD/pipeline_codex_<run_id>.log`
- 背景画像: `.cache/images/<run_id>/codex/bg_00.png` から台本のセクション順に保存
- シーン構成: `.cache/pipeline/<run_id>/04_scene_plan.json`
- 参考画像と出典: `.cache/images/<run_id>/codex/references/` と `.cache/pipeline/<run_id>/04_image_references.json`
- 生成結果: `report.md`
- 終了コード: 成功・新規なしは0、CLIやパイプラインの失敗は1。

Codex は workspace-write サンドボックスとネットワーク許可で実行します。
動画合成と FFmpeg による技術検証は、Python ランナーが決められたコマンドで実行します。
承認ダイアログでは待機せず、権限不足はログに残して失敗します。
UV_CACHE_DIR が未指定なら `.cache/codex-tools/uv` を使います。
独自のキャッシュ場所を指定した場合は、その場所への書き込み権限も必要です。
同じ台本でステージ4から再開すると、保存済みの背景画像を再利用できます。台本を手動で差し替えた場合は新しい実行 ID を使ってください。

台本の要点に合わせて、シーンごとに画面の主役・場所・行動を決めます。実物の外観が重要な場面は Codex が参考画像を検索し、掲載元で利用条件を確認してから、その被写体を描くシーンの ImageGen 入力に使います。繰り返し登場する被写体で利用条件を確認できない場合は、調べた特徴から無地背景の基準画像を生成します。表示義務のある素材の情報は投稿時に動画説明欄へ入れます。

[Codex の非対話実行と構造化出力](https://learn.chatgpt.com/docs/non-interactive-mode)・[Codex の画像生成](https://learn.chatgpt.com/docs/image-generation)
