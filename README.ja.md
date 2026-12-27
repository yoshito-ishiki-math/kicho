# Kicho

[English](README.md) | 日本語

Kichoは、LaTeXによる研究プロジェクトのワークフローを管理するコマンドラインツールです。

標準的なLaTeXの作業環境との互換性を保ちながら、プロジェクトの作成から学術誌への投稿準備まで、数学論文の執筆全体を支援することを目指しています。

現在は、プロジェクトの初期化、ビルド、生成ファイルの削除、環境診断、プロジェクトの検査、ソースの分割・統合、スナップショットの保存、ローカルでの投稿用パッケージ作成に対応しています。

---

## 機能

### 実装済み

- LaTeX研究プロジェクトの新規作成
- 英語・日本語の組み込み論文テンプレートの選択
- `latexmk`によるビルド
- ビルドで生成されたファイルの削除
- `doctor`によるローカル環境の診断
- `check`によるプロジェクトのファイルと参照先の検査
- `archive`によるソース・PDF・メタデータのスナップショット保存
- `split`による、明示的なマーカーを付けたソースブロックの分割
- `flatten`による、行全体を占める`\input`と`\include`コマンドの展開
- `submit`によるローカルの投稿用パッケージ作成
- `submit --arxiv`によるarXiv投稿用ソースZIPとメタデータ記入用ファイルの作成
- `proofread`による修正箇所の赤字表示と著者承認後の赤字解除
- `help COMMAND`または`COMMAND --help`によるコマンド別ヘルプの表示
- `--help`による全体のヘルプ表示
- `--version`によるバージョン情報の表示

### 今後の予定

- TeXの構文をより詳しく考慮したソース変換
- 投稿先に応じた設定プロファイル
- プロジェクト管理用の補助機能

---

## インストール

```bash
git clone https://github.com/yoshito-ishiki-math/kicho.git
cd kicho

chmod +x bin/kicho
```

---

## クイックスタート

新しいプロジェクトを作成します。

```bash
./bin/kicho init MyPaper
```

日本語のプロジェクトには、`jlreq`、LuaLaTeX-ja、およびTeX Liveに含まれる原ノ味フォントを使用するLuaLaTeXテンプレートを選べます。

```bash
./bin/kicho init --template japanese MyJapanesePaper
```

作成したプロジェクトのディレクトリに移動します。

```bash
cd MyPaper
```

プロジェクトをビルドします。

```bash
../bin/kicho build
```

生成されたファイルを削除します。

```bash
../bin/kicho clean
```

インストール済みのツールを診断し、ビルドせずにプロジェクトを検査します。

```bash
../bin/kicho doctor
../bin/kicho check
```

診断には参照元のファイル名と行番号を表示します。`../bin/kicho check --json`でJSON形式の出力を得られます。図の検索パスと入力ファイルの循環参照にも対応しています。

ソース、コンパイル済みPDF、プロジェクトのメタデータをスナップショットとして保存します。

```bash
../bin/kicho archive
```

PDFより新しい原稿や依存ファイルがある場合、警告を出して現状のPDFを保存します。
判定結果と該当する入力ファイル名は `metadata/archive.json` で確認できます。

arXivへのアップロード用ZIPを作成します。`--build`でPDF・文献出力・依存ファイルの記録を更新してからパッケージ化します。

```bash
../bin/kicho submit --arxiv --build
```

文献を使用する原稿では、アップロード用ZIPに`.bib`ファイルを含めず、`main.bbl`を含めます。
図やスタイルは、原稿の参照とTeXの依存ファイル記録（`.fls`）から選びます。
`figures/` に置いただけのファイルは入りません。マクロでファイル名を指定する
原稿では、`--build --verify` で依存ファイルの記録を更新し、ZIP単体で組版を確認してください。
また、プロジェクト直下に、確認・再利用のための`arxiv-metadata.txt`の草稿を作成します。
Kicho自身はアップロードを行いません。

`kicho submit --arxiv --strip-notes --verify` で、共著者向けの `\paranote` を
コメントアウト済みの分も含めて除き、完成したZIPを手元で組版してから保存できます。
メモの削除と組版の確認は個別にも指定できます。

以前のパッケージを残す場合や改訂版を準備する場合は、プロジェクト内の別の出力先を指定します。

```bash
../bin/kicho submit --arxiv --build --output submissions/revision-2
```

出力先のディレクトリがすでに存在する場合、Kichoは処理を拒否します。強制的に上書きするオプションはありません。

利用可能なコマンドを表示します。

```bash
../bin/kicho --help
```

---

## テスト

macOSでは、開発用のシェルコード検査ツールをインストールします。

```bash
brew install shellcheck
```

リポジトリのルートディレクトリで、コード検査・構文検査・統合テストをまとめて実行します。

```bash
bash tests/run.sh
```

pushとプルリクエスト時にも、macOS 14のシステム標準`/bin/bash`で同じテストを実行し、Bash 3.2との互換性を確認します。

---

## VS CodeとiCloud Drive

生成されるワークスペース設定では、LaTeX Workshopが手動ビルドと保存時の自動ビルドの両方で`latexmk`を使用します。
TeXプログラムを指定するマジックコメントを無効にし、相対ファイル名`%DOCFILE_EXT%`を渡します。これにより、空白や`~`を含むiCloud Driveの絶対パスをLuaLaTeXに直接渡すことを避けています。

PDFビューアーは`build/main.pdf`を開く設定です。Kichoはプロジェクト直下には`main.pdf`を生成しません。

`TEXMFVAR`が明示的に設定されていない場合、LuaTeXのフォントキャッシュは`build/texmf-var/`に保存されます。
これは、権限が制限されたシェルやエージェントの実行環境で、フォントキャッシュへの書き込みが失敗する問題を避けるためです。
この設定は、`kicho build`、直接実行する`latexmk`、生成されたLaTeX Workshop設定で共通です。
`kicho doctor`でキャッシュの書き込み可否を確認できます。明示的に設定済みの`TEXMFVAR`は維持されます。

コンパイルエンジンは`.latexmkrc`で指定してください。`main.tex`には、次のような行を追加しないでください。

```tex
% !TEX program = lualatex
```

古いプロジェクトでエンジン選択の問題が起きる場合は、マジックコメントを削除し、新しく生成したKichoプロジェクトのワークスペース設定を使用してください。

---

## 生成されるプロジェクト構成

```text
MyPaper/
├── main.tex
├── preamble/
├── sections/
├── bib/
├── figures/
├── build/
└── .latexmkrc
```

---

## ワークフロー

Kichoは、次の作業の流れを想定しています。

```text
init
 ↓
write
 ↓
build
 ↓
split
 ↓
flatten
 ↓
archive
 ↓
submit
```

現在のリリースでは、基本的なプロジェクト操作、スナップショット保存、マーカーによる分割、安全性を考慮したソース統合、ローカルでの投稿用パッケージ作成を実装しています。

---

## v0.4.0-alpha.1 の原稿操作

Python 3.9 以上を使用し、原稿のルートで実行します。先行公開版のため、
編集機能は原稿の作業用コピーで試してください。

```bash
kicho status --json
kicho outline --theorems --json
kicho context p0001 p0002 --before 1 --after 1 --definitions --references --json
kicho refs thm:main --json
kicho cites --json
kicho macros --json
kicho build --strict --summary --json
kicho log --overfull --context 2
```

赤字提案は段落内で修正前の文字列が一意に決まる場合に挿入できます。
組版には `kichoproof` を導入し、プリアンブルで読み込んでください。

```bash
printf '%s\n' '{"paragraph":"p0001","kind":"replace","old":"主張","new":"補題"}' |
    kicho proofread propose --stdin --dry-run --json
kicho batch --input changes.jsonl --dry-run --json
```

提案を挿入するには `--dry-run` を外し、一括処理では `--apply` に置き換えます。
プレビューのIDは仮の値です。著者承認は別の操作です。本文を直接変更する場合は
`context` が返す `sha256` を `edit replace ID --stdin --expect-sha256 HASH` に
渡すと、読み取り後の変更を検出できます。原文と操作履歴は `archives/edits/` に残ります。

`kicho index` で基準を記録すると、`kicho check --changed` で未変更ファイルの
解析結果を再利用でき、`kicho diff --paragraphs` で段落ごとの差分を確認できます。
`kicho concordance ../EnglishPaper --record` で日英の対応を記録し、次回は
`--record` を外して変更を確認します。比較するのはIDと本文の変化で、翻訳の正確さは
判定しません。`.kicho/` には原稿の内容が保存されるため、公開対象から外してください。
投稿前には `kicho check --log` で全件を検査してください。

## 設計思想

Kichoは、LaTeXテンプレートの提供にとどまらず、`latexmk`、LuaLaTeX、Biberなどの標準的なツールを活用して、再現可能で軽量な数学論文の執筆環境を提供することを目指しています。

既存のツールを連携させ、一貫したプロジェクトのワークフローを構成します。

---

## 原稿名とビルド先の設定

原稿名とビルド先は、プロジェクト直下の `kicho.conf` で指定できます。

```text
main = paper.tex
build_dir = output
```

グローバルオプション `--main`・`--build-dir` は、環境変数と設定ファイルより
優先されます。`kicho check --log --json` は TeX ログの未定義引用・参照も報告し、
`kicho build --strict` はそれらが残る場合に失敗します。保存物の manifest には
ファイルの SHA-256 と TeX 関連ツールのバージョンも記録します。
実行ファイルに変更がなければ、取得済みのバージョンを最長24時間再利用します。
毎回取得するには `KICHO_NO_CACHE=1` を指定します。保存先は `KICHO_CACHE_DIR` で
プロジェクト外の絶対パスに変更できます。
設定の優先順位・制約・記録形式は [SPEC.md](SPEC.md) にまとめています。

## ライセンス

MIT License

## 段落IDと編集注記

Kichoがパッケージと補助ツールを管理します。既存原稿のIDとパッケージの版を保持し、明示的な導入時だけコピーします。

```bash
kicho paraids install --root MyPaper
kicho paraids new --root MyPaper --count 3
kicho paraids check --root MyPaper
```

`submit` と `submit --arxiv` は提出用コピーのID・赤字注記を無効化します。ID・注記を含む通常の提出では、注記を除いたPDFを再ビルドします。`submit --build`で、どちらの提出形式でも作業版の生成物を更新できます。Python 3.9以上が必要です。[利用方法](docs/paragraphids.md)を参照してください。

## 校正用の赤字と著者承認

パッケージを導入し、原稿のプリアンブルに `\usepackage{kichoproof}` を追加します。
次の `new` が出力する修正コマンドを原稿の該当箇所へ貼り付けます。

```bash
kicho proofread install --root MyPaper
kicho proofread new --root MyPaper --kind replace --old '元の文章' --new '修正後の文章'
kicho proofread list --root MyPaper
kicho proofread show 0001 --root MyPaper
kicho proofread check --root MyPaper
```

PDFからコピーした数字を `show` に渡すと、修正箇所のファイル名と行番号、変更前後の文章を読めます。
章のフォルダで実行しても、採番と検索の対象は同じ原稿全体です。著者の承認を得たら、`new` または
`list` に表示されたIDを指定して赤字を解除し、PDFを再ビルドします。

```bash
kicho proofread approve r0001 --author '著者名' --root MyPaper
cd MyPaper
kicho build
```

承認した箇所だけを修正後の通常本文にし、原稿の変更前の内容と承認者名を含む
記録を `archives/proofread/` に保存します。未承認の箇所は赤字のまま残り、
`submit` と `submit --arxiv` は未承認の修正があると停止します。
明示的なコマンドを対象とし、TeXのマクロ展開や承認者の本人認証は行いません。
Python 3.9以上が必要です。[利用手順と対応構文](docs/proofread.md)を参照してください。
