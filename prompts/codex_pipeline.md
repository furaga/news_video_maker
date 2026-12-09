# Codex 動画生成パイプライン

末尾の実行パラメータの `phase` に対応する手順だけを実行する。
`prepare` は取得・選定・台本・背景画像を担当する。準備が終わると、呼び出し元の Python が動画合成と技術検証を行う。
`review` は技術検証の結果と映像を確認し、必要に応じて公開処理を行う。
これはソースコード変更の依頼ではない。Pythonツールと生成データを扱う運用タスクである。

## 共通ルール

- 作業ディレクトリは起動時のプロジェクトルート。古い絶対パスへの `cd` は行わない。
- `PIPELINE_RUN_ID` は設定済み。全手順の `.cache/pipeline/` を
  `.cache/pipeline/{run_id}/` と読み替える。すでにrun_idが含まれるパスに二重追加しない。
- `.claude/commands/` の参照先は品質基準とデータ形式の共通仕様として読む。
  スラッシュコマンド、Skill、Claude SDK、Claude専用サブエージェントは呼ばず、
  読み書き・検索・画像表示・シェル実行をCodexのツールで直接行う。
  Readによる画像確認は必ず画像表示ツールで行う。WebSearch/WebFetchは利用可能な検索・取得機能で行う。
- 参照先の確認要求は生成結果の自己検証として処理する。必要な機能や権限がなく完了できない場合は
  成功扱いせず `failed` とする。手順の省略や検証結果の捏造は禁止。
- シェルの構文は実際のOSに合わせる。Pythonは `uv run python` で実行する。
- ソースコード、設定、認証ファイルの内容を表示・変更しない。既存ツールによる認証更新は許容する。
- 各処理の要点を `logs/<yyyymmdd>/` に記録する。`review` の終了時、または `prepare` で新規コンテンツがないか失敗した場合は
  `report.md` に run_id、mode、結果、取得件数、選定内容、動画パス・尺、YouTube URL、コメント結果、エラーのうち判明した内容を記録する。
- 一つのフェーズ内の必要な手順をすべて実行してから最終応答を返す。失敗時は後続の生成・投稿を止める。

## prepare

1. `from_stage <= 1` の場合のみ取得する。
   - news: `uv run python -m news_video_maker.fetcher.rss`。
     標準出力が「新規記事なし」で始まる場合は `no_content` として終了する。
     選定には `01_articles_index.json` を使い、大きな `01_articles.json` 全体は読まない。
   - paper: `uv run python -m news_video_maker.fetcher.paper`。
     `01_papers.json` が空配列の場合は `no_content` として終了する。
   - コマンド失敗時は `failed`。新規なしでもreport.mdを記録する。
2. `from_stage <= 2` の場合のみ選定・日本語要約を行う。
   newsは `.claude/commands/process-article.md`、paperは `process-paper.md` を読み実行する。
   `02_selected.json` が生成され、参照先のスキーマを満たすことを確認する。
3. `from_stage <= 3` の場合のみ台本を生成する。
   newsは `.claude/commands/generate-script.md`、paperは `generate-script-paper.md` を読み実行する。
   `bg_prompt` は Codex の画像生成ツールに渡す構図の説明として書く。背景の表示枠は約5:4の横長。
   `03_script.json` を検証して次に進む。
4. Codex の内蔵画像生成ツール `image_gen` で背景を作る。
   - 台本と選定記事から、正確な外観が重要な製品・機器・建物などを特定する。製品名や型番を使ってウェブ検索し、元記事、メーカーの製品ページ、Wikimedia Commons などで実物の画像を探す。同じ被写体はまとめて調べる。
   - 参考画像の利用条件は、検索結果の表示ではなく掲載元の対象画像のページで確認する。AI への入力と公開用の加工・商用利用に使える素材を選ぶ。CC0、パブリックドメイン、CC BY、または用途を明示的に認めた素材が候補。条件を確認できない画像は、形状・色・部品の位置など事実上の特徴を調べる資料にとどめる。
   - 利用できる参考画像を `.cache/images/{run_id}/codex/references/` 配下へ保存し、正常に開けることを確認する。画像ファイルの取得には既存の Python 環境の `httpx` を使い、公開 HTTPS の配布先から取得する。取得できなければ別の候補を探す。`image_gen` の `referenced_image_paths` に保存した画像の絶対パスを渡して生成する。被写体の形状や特徴を保ち、構図や背景は動画用に新しく作る。
   - 同じ被写体が複数のセクションに出る場合は、背景を生成する前に共通の参照画像を1枚用意する。利用できる実物写真が見つからない場合は、調べた特徴から、無地の背景に被写体だけを置いた基準画像を `references/` に別途生成する。その被写体を描く全シーンで、最初のシーンから共通画像を `referenced_image_paths` に指定する。完成したシーンの背景 PNG は後続シーンの参照に使わない。説明図など実物の外観を再現する必要がないセクションは文章から生成してよい。
   - 生成前に全セクションの画角・視点・動作・場所を決める。セリフごとに何を見せたいかを変え、隣り合うシーンは画角または視点を明確に変えたうえで、動作・場所・注目する部品のいずれかも変える。各シーンの `image_gen` プロンプトに、その画角・視点・動作を具体的に指示する。参照画像は被写体の外観に使い、ポーズ・配置・背景はシーンに合わせて作り直す。例として、配送ロボットなら階段を上る低い横位置からの全景、車両から出発する引きの画、車輪と段差に寄った接写、玄関に荷物を置く斜め後方の画を使い分ける。
   - 大きい参照画像は Pillow で縦横比を保って長辺1200px以下に縮小し、JPEG として `references/` に保存してから入力する。後続シーン用に縮小する場合も、合成用の背景 PNG とは別ファイルにする。
   - `03_script.json` の `sections` の順に、各 `bg_prompt` から背景画像を1枚生成する。
     `bg_prompt` が空の場合は、そのセクションの内容をもとに被写体を決める。
     複数の `bg_prompt` が似た構図を指定している場合は、台本の内容を保ったうえで、上で決めた画角・視点・動作を優先する。
     背景の表示枠（1080×880）に近い横長の構図を指定し、縦横比は約5:4を目安にする。
     被写体全体を中央付近に配置し、上下左右に余裕を取る。字幕が重なる下側は見やすくする。
     文字、字幕、透かし、余白の枠は画像に入れない。観測画像や資料写真の代わりに使う場合は、説明用のイラストとして描く。
   - ツールが返すファイルを `.cache/images/{run_id}/codex/` へコピーする。
     PNG として、0始まりのセクション番号で `bg_00.png`、`bg_01.png` のように保存する。
     CTA は動画合成時に最後の背景を再利用する。別途生成しない。
   - `from_stage == 4` で同じ台本から再開するときは、保存済みの正常な PNG を再利用してよい。
     台本を生成し直した場合は全枚数を新しく生成する。ツールを使えない場合や必要な画像がそろわない場合は `failed` とする。
   - 参照素材は、各生成画像を `bg_NN.png` として保存する前に `.cache/pipeline/{run_id}/04_image_references.json` に記録する。`sections` に `index`（0始まり）、入力に渡した `references`（ローカルのパスの配列）、外部画像を渡せなかった場合の `notes` を記録する。`sources` には実際に入力した外部画像ごとの `path`、`source_url`、`creator`、`license`、`license_url` を記録する。再開では既存の記録を保持し、記録のない既存画像に出典を推定で付けない。
   - 生成した画像を並べて表示し、隣接シーンで構図がほぼ同じ場合は、後のシーンの画角と被写体の配置を変えて生成し直す。
     同じ被写体を描く新規シーンで、参照記録に共通の画像が記録されていない場合は、共通画像を入力して生成し直す。
   - 全セクション分の PNG を確認できたら準備完了として `success` を返す。

## review

1. `.cache/pipeline/{run_id}/04_validation.json` の `ok` がtrueで、`frames` が空でないことを確認する。
   - `.claude/commands/validate-video.md` を読み、全フレームを画像表示して視覚検証する。
     `04_validation.json` の `ok` と `visual_check.ok` が両方trueであることを確認する。
     画像表示機能が使えない場合も停止する。
2. `dry_run=true` ならアップロードとコメント投稿を一切行わず、検証済み動画の報告で終了する。
3. `dry_run=false` なら次を順に行う。
   - `.claude/commands/generate-metadata.md` の手順で `05_metadata.json` と `05_comment.txt` を生成・検証する。
   - `04_image_references.json` に表示義務のある参照素材があれば、`05_metadata.json` の説明欄に作者、出典、ライセンス名とリンク、AI 生成の参考に使用した旨を記載する。
   - `uv run python -m news_video_maker.uploader.youtube` を実行する。
     `publish_at` が空でなければ `--publish-at` にその値を引用して渡す。
   - 成功後、`05_youtube_url.txt` から動画IDを、`03_script.json` からtitleを取得し、
     `uv run python scripts/post_comments.py --video-id <ID> --comment-file <05_comment.txtのパス> --title <title>`
     を実行する。引数はシェルに合わせて適切に引用する。
     `.cache/youtube_comments.md` は読み書きしない。コメントだけの失敗は警告を記録し、全体は成功とする。

## 最終応答

指定されたJSONスキーマに従い最終応答する。
`status` は担当するフェーズが完了したら `success`、新規コンテンツなしなら `no_content`、
それ以外の失敗・中断なら `failed`。`summary` に日本語で結果・エラーを短く記載する。
