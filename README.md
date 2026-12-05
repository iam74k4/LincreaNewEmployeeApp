# LincreaNewEmployeeApp

新入社員向けの IT パスポート／基本情報技術者試験の過去問テストを、紙で実施して OCR で採点する Windows アプリ（研修担当者 1 名で使う。スタンドアロン）。

- 要件定義: [`docs/requirements.md`](docs/requirements.md)
- 技術検討: [`docs/technical-study.md`](docs/technical-study.md)（読取方式・PoC 計画）
- 構成案: [`docs/architecture-proposal.md`](docs/architecture-proposal.md)（Windows のスタンドアロン構成）
- レビュー記録: [`docs/review-2026-12.md`](docs/review-2026-12.md)（デザインと技術検討の指摘と対応状況）
- デザインレビュー（簡素化）: [`docs/design-review-simplicity.md`](docs/design-review-simplicity.md)（モダンでシンプルな画面にする提案）
- 運用: 研修担当者がテスト回を作成して印刷 → 新人が紙で解く → 回収した解答用紙をまとめてスキャン → 丸つけ済み答案と個人成績表を印刷して返却
- 出題: IT パスポートと基本情報（科目A）の問題を混ぜて出すのが既定。IT パスポートのみ・基本情報のみ、年度を指定した出題もできる

## 本番のアプリ（`src/examapp`）

Windows のスタンドアロンアプリ（pywebview ＋ Python ＋ SQLite）。画面は `src/examapp/ui`（モックの見た目を引き継ぐ）で、Python の `Api` を呼ぶ。

```sh
pip install -e ".[dev]"                                   # 依存（pyproject.toml）
python -m examapp                                         # Windows のアプリとして起動
python -m examapp --home ./demo --seed-demo               # 見本の名簿 12 名・問題 30 問を入れる
python -m examapp --home ./demo --dev --port 8765         # 開発用: ブラウザで http://127.0.0.1:8765/ を開く
```

| パス | 内容 |
|---|---|
| `db/` | SQLite の表（SQLAlchemy）。起動時に Alembic で自動更新し、更新の前にバックアップを取る |
| `services/` | 名簿（CSV 取込）・問題（両方の分野・正解の訂正）・テスト回（出題・冊子と解答用紙の PDF）・取込（QR で特定・二重・読めないページ）・結果（採点・修正・印刷・分析）・設定・バックアップ |
| `sheets.py`・`recognize.py` | 解答用紙の配置と QR、スキャンの補正と欄の切り出し |
| `handwriting.py`・`models/digits.onnx` | 解答欄の読取モデル（小さな CNN を ONNX Runtime の CPU で動かす）。空欄・1〜4・ア〜エ・複数記入・その他に分ける。前処理は学習と共通 |
| `booklet.py`・`reports.py` | 問題冊子（IPA の PDF の問題はベクターのまま切り出して配置・各問に出典）、採点済み答案と個人成績表 |
| `contentimport/` | IPA の過去問の取込: 回の判定（ファイル名）、問題冊子の切り出し（`問N` の並び・2 段組み・ページまたぎ・中問の文章）、解答例の読み取り（正解・分野・中分類）、分野の付与（解答例 → 問番号の範囲 `data/ipa_rules.json` → 本文の語）、同一問題の検出（MinHash） |
| `desktop/` | アプリの外枠: 二重起動の防止、監視フォルダ、毎日のバックアップ、開発用サーバー |

- データは `%LOCALAPPDATA%\過去問テスト採点`（`--home` か環境変数 `EXAMAPP_HOME` で変更）。DB・スキャン原本・作成した PDF・ログ・バックアップが入る
- 点数は保存せず、表示のたびに読取・修正・正解から計算する（正解の訂正や分野の体系の切り替えがすぐ反映される）
- 読取・修正・操作の記録は追記のみ（誰がいつ何を直したかが残る）

配布物は Windows で作る: `pip install ".[build]"` → `pyinstaller packaging/examapp.spec` → `iscc packaging/installer.iss`（Inno Setup）。日本語フォントは Windows の標準フォントを使う（`src/examapp/assets/fonts/ipaexg.ttf` を置くとそちらを優先）。

過去問の取込（名簿・問題 →「過去問を更新」または「PDF を取り込む」）:

- IPA のページ（`src/examapp/data/ipa_sources.json`）を見て、まだ取り込んでいない回を示し、ダウンロードから取込までを続けて行う。つながらない場合は、IPA の PDF（問題冊子と解答例。ファイル名は IPA のまま）を選んで取り込む
- 問題冊子から問題ごとの範囲を切り出し、冊子にはベクターのまま置く。元の問番号は隠してこの冊子の番号を印字し、出典に元の問番号を残す。中問の文章は続く問題に 1 回だけ置く
- 切り出しや正解の読み取りで確かめが必要な問題は「確かめが必要」に出す（正解がない問題は出題の対象にしない）。取り込み直すと、正解と問題数の差を示し、確認してから反映する
- **本物の IPA の PDF ではまだ試していない**（この開発環境からは IPA のサイトにつながらない）。テストは IPA の冊子に似せて作った PDF（`tests/python/ipafake.py`）で行っている。最初に本物を取り込んだら、「確かめが必要」の件数と切り出しの画像を確かめること

解答欄の読取（技術検討書 §4）:

- 欄を 32×32 にそろえ（切り抜きに入った枠線を消す・インクの濃さをならす・重心を中央に）、学習済みのモデルで 空欄・1〜4・ア〜エ・複数記入・その他 に分ける。インクがほとんどない欄だけはモデルに回さず空欄にする
- カタカナは文字のまま記録し、設定（カタカナを数字として採点）に従って採点する。「その他」（数字として読めない字）は、次に確からしい値を仮に入れて「要確認」にする。確信度が 0.80 未満の欄と複数記入も「要確認」
- **同梱のモデルは、合成データと MNIST（手書き数字の公開データ）だけで学習したもの**。社内の新人の筆跡では測っていない。精度の目標（誤読 0.1% 以下）を示すには、社内で筆跡を集めて測る（PoC）
- 同梱のモデル（1.2MB）の学習: 合成 30 万欄・8 周、CPU で約 40 分。学習に使っていない評価用の 3 万欄（MNIST は学習に使っていない人の字）で、正しく読んだ割合 98.6%、数字どうしの取り違え（×→○ になりうる誤り）は自動確定の中で 8 欄（数字の 0.05%）。本番に近い配分（数字 96%）に重み付けすると、要確認に回る欄は 3.7%、自動確定の誤読は 0.26%。誤読の大半は、合成の白黒二値化で字が消えた画像を空欄と読んだもの。読取は 100 欄で約 0.06 秒
- 薄く書いた数字を消し跡と取り違えて無解答にしないよう、インクが残っている欄を空欄と読んだときは必ず要確認にする
- データフォルダに `models/digits.onnx` を置くと、同梱のものより優先する（社内の筆跡で学習し直したモデルを、アプリを更新せずに入れ替えられる）。設定の画面に、使っているモデルが出る

まだないもの: 信頼度の低い欄の二次判定（外部 AI など）、抜き取り確認（F-314）、AI による分類（いまは解答例・問番号の範囲・本文の語で決める）。

### 読取モデルの学習と、社内の筆跡での評価（`tools/handwriting`）

```sh
pip install -e ".[dev,train]"                                    # PyTorch と onnx（学習するときだけ）
cd tools
python -m handwriting.collect sheets --writers 120 --boxes 50 --out 筆跡用紙.pdf   # 枠ごとに書く字を指定した用紙（人ごとに並びが違う）
python -m handwriting.collect read 筆跡用紙.json スキャン.pdf --out 筆跡データ    # 欄を切り出してラベルを付ける（review.html で書き間違いを確かめる）
python -m handwriting.evaluate ../src/examapp/models/digits.onnx 筆跡データ        # 誤読率・自動確定の誤読・数字の取り違え・混同行列・書いた人の単位の 95% 上限
python -m handwriting.train --real 筆跡データ --out digits.onnx                    # 社内の筆跡を足して学習し直す（書いた人の単位で 学習・調整・評価 に分ける）
```

- `synth.py` は学習用の欄の画像を作る（MNIST・線で描いた字・フォント × 紙の色・鉛筆のかすれ・枠線の残り・消し跡・ごみ・ぼけ・白黒二値・JPEG・低い解像度）。`dataset.py` はアプリと同じ前処理を通す
- 100 問用の小さな枠（6.7mm）も測るため、`--boxes 100` の用紙も作る。用紙には氏名を書かない。筆跡を学習に使うことへの同意を先に取る
- 学習し直したモデルは、同じ評価データで前のモデルより悪くないことを確かめてから、データフォルダの `models/digits.onnx` に置く

## 見本とモック

| パス | 内容 |
|---|---|
| `samples/data/question_bank.json` | 見本の問題（IT パスポート 20 問・基本情報 10 問、試験・年度・分野つき） |
| `samples/output/question_booklet.pdf` | 問題冊子（全員共通・混合出題。各問題に試験と年度を表示） |
| `samples/output/answer_sheets.pdf` | 解答用紙（受講者ごとに氏名・QR 入り） |
| `samples/output/scan/scanned_batch.pdf` | まとめてスキャンした PDF の見本（順不同・上下逆・二重スキャンを含む） |
| `samples/output/graded_results.pdf` | 丸つけ済み答案＋個人成績表（1 人 2 ページ） |
| `samples/output/graded_sample_100q.pdf` | 100 問用の丸つけ見本（小さな枠で ○×・読取・正解が重ならないかの確認用） |
| `mock/index.html` | 研修担当者向け画面のモック（ブラウザで開く。本番は Windows のアプリで、この HTML を画面として発展させる）。ナビは テスト／分析／名簿・問題 の 3 つ、右上に「テストを作成」「スキャンを取り込む」。[シンプル化の提案](docs/design-review-simplicity.md)を反映済み。スマホ（360px〜）にもレスポンシブ対応し、カメラでの撮影から取り込める。分野は新制度（2027 年度〜）と現行を切り替えて表示し、問題には出典を表示する（見本の問題はオリジナルなので出典は表示例） |

見本の問題はオリジナル問題（IPA の過去問ではありません）、受講者は架空です。試験区分と年度は見本用の仮の値です。

### 再生成

```sh
python3 tools/generate_sample_pdfs.py     # 問題冊子・解答用紙・OCR 用の座標データ
python3 tools/simulate_scan_and_grade.py  # 記入→スキャン→補正→QR 特定→読取→採点→印刷物
python3 tools/build_mock.py               # モック用の画像とデータ
```

必要なもの: Python 3、reportlab、Pillow、numpy、opencv-python-headless、poppler-utils（pdftoppm）、IPA ゴシックフォント。

取込処理の速度と QR 読取の比較（技術検討 §5.4）: `pip install pypdfium2 zxing-cpp` のあと `python3 tools/spikes/bench_ingest.py`。

スマホで撮影した写真の補正と読取（技術検討 §5.5）: `python3 tools/spikes/photo_spike.py`（1 分ほどかかります）。

見本の読取は、手書きの代わりにフォントの数字を使い、字形の照合で読んでいます。実際の手書きを読むには、手書き数字で学習した分類モデルが必要です（要件定義書 §8・フェーズ 0 の PoC）。

### 過去問の年次更新（要件 §2.5）

アプリの「過去問を更新」と同じ処理を手で試せます。見に行くページの一覧は `src/examapp/data/ipa_sources.json` で、アプリと別に更新できます。

```sh
python3 tools/ipa_catalog.py --sources src/examapp/data/ipa_sources.json --imported imported.json
python3 tools/ipa_catalog.py page.html --base <ページの URL>   # 保存したページで試す
```

## コアとテスト

採点・出題数の割り振り・問題の選択・分野別の分析は、画面やデータベースに依存しない関数として `src/examcore` にあります（本番のアプリもこれを使う）。

| モジュール | 内容 |
|---|---|
| `answers.py` | 読取値の正規化（全角・カタカナ ア〜エ → 1〜4、複数記入、読めない字） |
| `grading.py` | 採点と分野別・試験別の集計。分野の体系（現行・新制度）を選んで集計する。複数正解・全員正解に対応 |
| `allocation.py` | 出題数の割り振り（最大剰余法）。混合の比率、基本情報のみは 60 問まで |
| `selection.py` | 問題の選択。対象の年度から均等に（開始の年度は毎回ランダム）、出題済み・予約済みと同一問題グループを除く |
| `analytics.py` | 下限 30% 未満の分野、目安 60% の到達、同期の平均、弱い分野 |

```sh
python3 -m pytest                  # Python のテスト（コア・本番のアプリ・見本ツールの回帰・年次更新）。通信なし
python3 -m pytest -m "not slow"    # スキャン PDF の読み直しを除く
npm install && npx playwright install chromium   # 初回のみ
npm run test:e2e                   # 画面テスト（本番のアプリとモック。主な操作・体系の切り替え・画面幅 360〜1440px）
```

| テスト | 確かめること |
|---|---|
| `tests/python/test_answers.py` ほか `test_grading`・`test_allocation`・`test_selection`・`test_analytics` | コアの関数。要件 §7.2.2 の例（50 問・混合 6:4・現行 → IP 11・6・13、FE 4・3・13）、年度の偏りがないこと、同一問題グループを 1 回のテストで重複させないこと など |
| `tests/python/test_scan_pipeline.py` | 見本の答案レイアウトの形、取込結果の点数がコアの採点と一致すること、スキャン PDF を読み直して同じ受講者・同じ向き・同じ読取値になること、白紙や別の用紙を読まないこと |
| `tests/python/test_ipa_catalog.py` | 年次更新で IPA のページから回を見つける処理（保存した HTML の代わりの文字列で） |
| `tests/python/test_contentimport.py` | IPA の冊子に似せた PDF（表紙・柱とページ番号・ページまたぎ・図・表の選択肢・中問・2 段組み・暗号化）で: 全問を自分の本文だけで切り出す、解答例の読み取り（分野の語・記号と番号・複数正解・全員正解の注記）、分野、同一問題、取込と取り込み直し（差の確認・手で直した分野の保持）、冊子の番号の付け直しと出典、IPA 以外からのダウンロードの拒否、更新の確認 |
| `tests/python/test_handwriting.py` | 読取モデル: 前処理（枠線の除去・薄い消し跡・小さな点・枠の大きさ）、分類の扱い（カタカナ・その他は仮の値で要確認）、同梱のモデルで 1〜4・空欄・複数記入・カナを読む（11mm・6.7mm の枠）、学習に使っていない合成データでの精度、データフォルダのモデルの優先と壊れたときの戻り、筆跡の用紙 → スキャン → ラベル付きの欄、評価の数え方、学習から ONNX の書き出しまで（PyTorch があるとき） |
| `tests/python/test_app.py` | 本番のアプリを一時フォルダで通す: DB の作成と更新前のバックアップ、名簿 CSV（UTF-8・Shift_JIS）、問題の取込と手で直した分野の保持、出題（出題済みを除く・不足時・取り消し）、記入してスキャンした PDF の取込（全欄の読取・上下逆・二重・白紙・別の用紙・画像ファイル）、点数がコアの採点と一致、修正と正解の訂正で採点し直し、印刷物、バックアップと復元、二重起動の防止、監視フォルダ、開発用サーバー |
| `tests/e2e/app.test.cjs` | 本番のアプリの画面（開発用サーバーを起動して）: 作成 → スキャン取込 → 二重・読めないページの対応 → 結果 → 答案の修正（数字キー）→ 分析 → 名簿・問題・設定、過去問の PDF の取込と取り込み直し、IPA につながらないときの案内、スマホ幅 |
| `tests/e2e/*.test.cjs`（ほか） | モックの画面。結果の点数が見本ツールの取込結果と同じこと、割り振りがコアと同じこと、ページのエラーがないこと |
