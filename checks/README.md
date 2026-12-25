# 公開前検査

このリポジトリは修正後の commit・push まで自動で行う公開サイトなので、push の前に `.githooks/pre-push` が
`checks/check_publish.py` を実行し、誤りがあれば push を止める。

## 準備（clone ごとに一度）

- `git config core.hooksPath .githooks`
- データのリポジトリ zaisei-net/jsons を同じ階層（`../jsons`）に置く。別の場所なら環境変数 `MUNI_DATA_REPO` で指定。

## 運用

- 検査を飛ばす `git push --no-verify` は使わない。止まったら `.git/publish-check-report.md` を読んで直す。
- ネットワークに接続できないときだけ `MUNI_CHECK_LINKS=off` でリンク検査を省ける。
- 手で実行するとき: `python -I checks/check_publish.py --report 結果.md`
- 壊したデータで試すとき: `python -I checks/check_publish.py --data-dir <json/ と pref_json/ のあるフォルダ> --links off`

## 検査の内容

1. index.html: インライン JavaScript の構文（node がある場合）、id の重複、ページ内リンクの行き先。
2. データの形式: サイトが読み込む jsons の main の全ファイルについて、JSON として厳密に読めるか（NaN 等は誤り）、
   必須項目、型、値の範囲、団体数（市区町村 1741、都道府県 47）、年度表記、団体名。
3. データ内部の合計の照合: 差引 = 歳入 - 歳出、歳入内訳の和 = 歳入、目的別・性質別歳出の和 = 歳出、
   税目内訳の合計 = 地方税 など。
   東京都の歳入内訳の地方税は、都が特別区の区域で徴収する市町村税を含むので、道府県税の額より大きくても誤りとしない。
4. 元の統計（総務省 決算状況調）との照合: `source_totals.csv` にある値だけを照合する。
   出典の値が手元にない項目は推測で埋めず、「照合できない項目」として報告に一覧する。
   列は `kind,year,prefecture,name,field,value,source`（kind は muni / pref、value は千円、source に出典の URL か表名）。
5. リンク切れ: データの取得先 URL と index.html の外部 URL に接続する。データと zaisei-net の URL は誤り、他社は警告。

## 既知のデータの問題

検査を入れた時点（2026-12-05、jsons fd4bfc2）で既にあったデータの問題は `known_issues.json` に
検査の種類ごとに記録してあり、push は止めずに毎回報告される。記録にない新しい問題は push を止める。
記録の更新（`--write-baseline`）は、直した後か、直せない理由をユーザーに確認した後に行う。
