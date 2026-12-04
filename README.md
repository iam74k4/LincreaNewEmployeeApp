# LincreaNewEmployeeApp

新入社員向けの IT パスポート／基本情報技術者試験の過去問テストを、紙で実施して OCR で採点する Web アプリ（研修担当者向け）。

- 要件定義: [`docs/requirements.md`](docs/requirements.md)
- 運用: 研修担当者がテスト回を作成して印刷 → 新人が紙で解く → 回収した解答用紙をまとめてスキャン → 丸つけ済み答案と個人成績表を印刷して返却

## 見本とモック

| パス | 内容 |
|---|---|
| `samples/output/question_booklet.pdf` | 問題冊子（全員共通） |
| `samples/output/answer_sheets.pdf` | 解答用紙（受講者ごとに氏名・QR 入り） |
| `samples/output/scan/scanned_batch.pdf` | まとめてスキャンした PDF の見本（順不同・上下逆・二重スキャンを含む） |
| `samples/output/graded_results.pdf` | 丸つけ済み答案＋個人成績表（1 人 2 ページ） |
| `mock/index.html` | 研修担当者向け画面のモック（ブラウザで開く） |

見本の問題はオリジナル問題（IPA の過去問ではありません）、受講者は架空です。

### 再生成

```sh
python3 tools/generate_sample_pdfs.py     # 問題冊子・解答用紙・OCR 用の座標データ
python3 tools/simulate_scan_and_grade.py  # 記入→スキャン→補正→QR 特定→読取→採点→印刷物
python3 tools/build_mock.py               # モック用の画像とデータ
```

必要なもの: Python 3、reportlab、Pillow、numpy、opencv-python-headless、poppler-utils（pdftoppm）、IPA ゴシックフォント。

見本の読取は、手書きの代わりにフォントの数字を使い、字形の照合で読んでいます。実際の手書きを読むには、手書き数字で学習した分類モデルが必要です（要件定義書 §8・フェーズ 0 の PoC）。
