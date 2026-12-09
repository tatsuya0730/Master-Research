# Master Research

RPG戦闘のドラマ性に関する修士研究の作業フォルダです。

## フォルダ構成

| フォルダ | 内容 |
|---|---|
| `rpg_gui/` | 現在開発中のレトロなRPG戦闘GUI |
| `archive/YYYY-MM-DD/` | 過去の実験コード、分析、テスト、対応する説明書 |
| `out/YYYY-MM-DD/` | 対応する実験結果、図表、実行ログ |
| `image/` | 画像素材 |
| `ipynb/` | ノートブック |
| `mp4/` | 動画 |
| `data/csv/` | CSVデータ |
| `data/clean_data/` | AGAINの加工済みデータ |
| `data/recordings/` | 操作ログと動画をまとめた記録セッション |
| `docs/datasets/again/` | AGAINの説明と項目資料 |
| `docs/notes/` | 研究メモ |
| `docs/reference/` | 参照資料。元のDeepFace READMEを含む |
| `docs/organization/` | 整理記録、移動対応表、参照調整前のコード |

日付が確定できない出力（`out/0702/`）、AGAIN分析、複数実験の横断比較
（`out/RPG_three_experiments/`）は、元の名前で`out/`に残しています。
`.git`、`.venv`、描画用依存ライブラリ、その他の隠しキャッシュは元の場所を維持しています。
PowerPointのグラフ変換作業フォルダ`.chart-data-*`は、`out/2026-11-11/chart_work/`にまとめています。

## RPG GUI

`rpg_gui/start.bat`をダブルクリック、またはルートで`python rpg_gui/main.py`を実行します。
追加ライブラリ不要。詳しくは[rpg_gui/README.md](rpg_gui/README.md)。

## 過去の実験

ルートを作業ディレクトリにし、日付フォルダのスクリプトを指定します。
Windowsの既存仮想環境は`.venv/Scripts/python.exe`です。

例：`.venv/Scripts/python.exe archive/2026-11-24/RPG_20261124.py --verify`

出力フォルダ名自体は維持し、その一段上に実験日を追加しました。
日付をまたぐimportと出力参照は`archive/_paths.py`で解決します。

## 整理と再現性について

2026年12月9日に整理しました。[移動対応表](docs/organization/2026-12-09.json)を参照してください。
実験の戦闘・推定・制御ロジックは変更せず、importとファイル参照を調整しています。
ノートブックは参照パスのみを変更し、保存済みの出力セルは保持しています。

**過去の結果・manifest・protocol・実行ログは、その時点の記録として保持しています。**
これらの中にある旧パスは移動対応表で読み替えてください。
参照調整でソースのバイト列が変わるため、過去の凍結済みハッシュと現行コードの比較は一致しません。
ハッシュ検査を無効化したり、記録済みハッシュを新しい値へ置き換えたりはしていません。
元コードは`docs/organization/original_sources/`に保持しています。
新規実験のプロトコル・結果は、過去の出力を上書きしない別フォルダに作成してください。

Dockerfile・docker-compose.yml・requirements.txtは、従来の研究用環境の設定として残しています。
