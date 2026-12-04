# LincreaNewEmployeeApp

新入社員向けの IT パスポート／基本情報技術者試験の過去問テストを、紙で実施して OCR で採点する Web アプリ（研修担当者向け）。

- 要件定義: [`docs/requirements.md`](docs/requirements.md)
- 技術検討: [`docs/technical-study.md`](docs/technical-study.md)（推奨構成・読取方式・PoC 計画）
- レビュー記録: [`docs/review-2026-12.md`](docs/review-2026-12.md)（デザインと技術検討の指摘と対応状況）
- デザインレビュー（簡素化）: [`docs/design-review-simplicity.md`](docs/design-review-simplicity.md)（モダンでシンプルな画面にする提案）
- 運用: 研修担当者がテスト回を作成して印刷 → 新人が紙で解く → 回収した解答用紙をまとめてスキャン → 丸つけ済み答案と個人成績表を印刷して返却
- 出題: IT パスポートと基本情報（科目A）の問題を混ぜて出すのが既定。IT パスポートのみ・基本情報のみ、年度を指定した出題もできる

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

IPA のページから、まだ取り込んでいない回（問題冊子と解答例の組）を探します。見に行くページの一覧は `samples/data/ipa_sources.json` で、アプリと別に更新できます。

```sh
python3 tools/ipa_catalog.py --sources samples/data/ipa_sources.json --imported imported.json
python3 tools/ipa_catalog.py page.html --base <ページの URL>   # 保存したページで試す
python3 -m pytest tests/python                                 # 通信なしのテスト
```
