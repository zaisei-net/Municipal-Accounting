# CLAUDE.md — municipal-accounting 作業ルール

## 再発防止策（2026-08-08 策定）

### ルール1: 作業開始前に必ず最新 origin/main を確認する

セッション開始時、または編集前に必ず以下を実行:

```bash
git fetch origin
git log --oneline -3 origin/main HEAD
```

ローカルが origin/main より**古い場合** (diverged) は、先に以下でリセットしてから作業:

```bash
git reset --hard origin/main   # 未コミット変更がない場合
# または
git stash && git pull --rebase origin main && git stash pop
```

### ルール2: 変更前に「最新版」を確認してから判断する

ファイルを読む前に必ず `git log --oneline -1 origin/main` で最新コミットを確認し、
ローカルの index.html がその版であることを保証する。

### ルール3: push 前に diverge チェック

```bash
git log --oneline --graph origin/main HEAD -5
```

で分岐がないことを確認してから push。

### ルール4: 古いコミット履歴から判断しない

自分が書いたコードでも、それが古いコミットベースなら**捨てる**。
常に origin/main の最新内容を真とする。

### ルール5: push の前に公開前検査を通す（2026-12-05 追加）

このリポジトリは修正後の commit・push まで自動で行う公開サイトなので、push の前に `.githooks/pre-push` が
`checks/check_publish.py` を実行し、誤りがあれば push を止める。

- clone し直したら一度だけ `git config core.hooksPath .githooks` を実行する（hook を有効にする）。
- データのリポジトリ zaisei-net/jsons を同じ階層（`../jsons`）に置く。別の場所なら `MUNI_DATA_REPO` で指定。
- 検査を飛ばす `git push --no-verify` は使わない。止まったら `.git/publish-check-report.md` を読んで直す。
- 検査の内容: index.html（JS 構文、id 重複、ページ内リンク）、データの形式（列・型・欠損・団体数）、
  データ内部の合計の照合、元の統計との照合（`checks/source_totals.csv` にある値だけ。無い項目は「照合できない」と報告）、
  リンク切れ（データの取得先と外部 URL）。
- 検査を入れた時点で既にあったデータの問題は `checks/known_issues.json` に記録してあり、push は止めずに毎回報告される。
  記録を増やす（`--write-baseline`）のは、新しい問題を直せない理由をユーザーに確認してからにする。
- 手で実行するとき: `python -I checks/check_publish.py --report 結果.md`

---

## プロジェクト構成

- `index.html` — シングルファイル HTML アプリ（~3000行）
- ローカル開発サーバー: `python -m http.server 8765 --directory .`
- リポジトリ: `zaisei-net/Municipal-Accounting`、ブランチ `main`
