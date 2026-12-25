#!/usr/bin/env python3
"""公開前検査（自治体 決算・減税ビューア）。

push の前に .githooks/pre-push から呼ばれる。誤りが一つでもあれば終了コード 1 を返し、push を止める。

検査の内容
  1. データの形式: index.html が読み込む zaisei-net/jsons の全ファイルについて、
     JSON として厳密に読めるか（NaN 等は JS で読めないので誤り）、列（必須項目）、型、欠損、団体数、年度表記。
  2. 合計の照合:
     2a. データ内部の照合（内訳の和と総額、差引 = 歳入 - 歳出 など）。
     1 と 2a の所見のうち、検査を入れた時点ですでにあったものは checks/known_issues.json に
     （検査の種類ごとに団体名で）記録し、push は止めずに毎回報告する。記録にない新しい問題は誤り。
     2b. 元の統計（総務省 決算状況調）の値との照合: checks/source_totals.csv にある値だけを照合する。
         出典の値が手元にない項目は推測で埋めず、「照合できない項目」として一覧にする。
  3. リンク切れ: index.html 内の外部 URL とデータの取得先 URL に実際に接続して確かめる。
     データの取得先とこのサイト群（zaisei-net）の URL が切れていれば誤り、他社の URL は警告。
  4. index.html 自体: インライン JavaScript の構文（node がある場合）、id の重複、ページ内リンク先の存在。

使い方
  python -I checks/check_publish.py --root <index.html のあるフォルダ> --data-repo <jsons の clone>
  --data-ref   照合するデータの版（既定 origin/main。実行時に fetch する）
  --data-dir   git を使わずフォルダのファイルを直接検査する（壊したデータでの試験用）
  --links off  ネットワークに接続しない
  --report F   結果を Markdown で F に書く
  --write-baseline  現在の内部照合の不一致を known_issues.json に書き出す（内容を確かめてから commit すること）
"""
import argparse
import csv
import html.parser
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
BASELINE_PATH = os.path.join(HERE, "known_issues.json")
SOURCE_PATH = os.path.join(HERE, "source_totals.csv")

EXPECTED_COUNT = {"muni": 1741, "pref": 47}   # 市区町村 1718 + 特別区 23、都道府県 47
EXPECTED_DATASETS = {"muni": 47, "pref": 1}

DATASET_KEYS = {"label": str, "fiscal_year": str, "prefecture": str, "source": str, "municipalities": dict}

COMMON_REQUIRED = [
    "name", "unit", "area", "density", "pop_r2", "pop_juki_r5", "pop_juki_r6", "pop_juki_r6_jp",
    "revenue", "expenditure", "net_balance", "annual_balance", "real_annual_balance",
    "revenue_prev", "expenditure_prev", "annual_balance_prev",
    "base_fiscal_demand", "base_fiscal_income", "standard_tax_revenue", "standard_fiscal_scale",
    "fiscal_strength_index", "real_surplus_ratio", "debt_service_ratio", "real_debt_ratio",
    "current_expenditure_ratio", "laspeyres_index", "reserve_specific",
    "regular_general_revenue", "total_general_revenue", "local_tax",
    "revenue_detail", "expenditure_by_nature", "expenditure_by_purpose", "tax_detail", "employees",
]
REQUIRED = {
    "muni": COMMON_REQUIRED + ["pop_r2_h27", "collection_rate_total", "collection_rate_current", "public_enterprises"],
    "pref": COMMON_REQUIRED + ["pop_h27", "pop_change_pct", "real_balance", "real_balance_prev", "reserve_fund",
                               "reserve_financial_adj", "local_bond_outstanding", "future_burden_ratio", "payout_total"],
}
STR_FIELDS = {"name", "unit"}
LIST_FIELDS = {"revenue_detail", "expenditure_by_nature", "expenditure_by_purpose", "tax_detail",
               "employees", "public_enterprises"}
# 金額・人数（整数であるべき項目）
INT_FIELDS = {
    "pop_r2", "pop_r2_h27", "pop_h27", "density", "pop_juki_r6", "pop_juki_r6_jp", "pop_juki_r5",
    "revenue", "expenditure", "net_balance", "real_balance", "annual_balance", "reserve_fund",
    "reserve_fund_rollover", "reserve_fund_withdrawal", "real_annual_balance", "revenue_prev",
    "expenditure_prev", "real_balance_prev", "annual_balance_prev", "base_fiscal_demand",
    "base_fiscal_income", "standard_tax_revenue", "standard_fiscal_scale", "reserve_financial_adj",
    "reserve_debt_redemption", "reserve_specific", "local_bond_outstanding", "debt_commit_purchase",
    "debt_commit_guarantee", "debt_commit_other", "regular_general_revenue", "total_general_revenue",
    "payout_total", "local_tax",
}
# 比率（数値で、範囲が明らかにおかしければ誤り）
# 実在する値の幅は広い（過年度分を含む徴収率は 100 を超える、原発事故の避難指示区域は人口増減率が数千%、
# 令和2年国勢調査の人口が 0 の町がある、小規模団体は実質収支比率が 100 を超える）。桁の誤りを拾える程度の幅にする。
RANGES = {
    "fiscal_strength_index": (0, 5), "real_surplus_ratio": (-100, 300), "debt_service_ratio": (-50, 100),
    "real_debt_ratio": (-50, 100), "future_burden_ratio": (-500, 1500), "laspeyres_index": (50, 150),
    "collection_rate_total": (0, 150), "collection_rate_current": (0, 150),
    "current_expenditure_ratio": (0, 200), "pop_change_pct": (-100, 10000), "area": (0, 100000),
}
POSITIVE = {"revenue", "expenditure", "pop_juki_r6", "standard_fiscal_scale"}

# 元の統計と照合したい主な合計項目（照合できない項目の一覧に使う）
SOURCE_FIELDS = ["revenue", "expenditure", "net_balance", "local_tax", "standard_fiscal_scale",
                 "local_bond_outstanding", "real_balance"]

ERA = {"H": "平成", "R": "令和"}


def era_label(year):
    era, num = ERA[year[0]], year[1:]
    return [f"{era}{num}年度"] + ([f"{era}元年度"] if num == "1" else [])


class Result:
    """errors / warnings は index.html とリンクの結果。data はデータの所見（既知の記録と比べて判定する）。"""

    def __init__(self):
        self.errors, self.warnings = [], []
        self.data = []   # (kind, year, check, name, msg)

    def err(self, msg):
        self.errors.append(msg)

    def warn(self, msg):
        self.warnings.append(msg)

    def finding(self, kind, year, check, name, msg):
        self.data.append((kind, year, check, name, msg))


# ───────────────────────── index.html ─────────────────────────

class _Scan(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids, self.anchors, self.urls, self.scripts = [], [], [], []
        self._in_script = False
        self._buf = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.append(a["id"])
        for k in ("href", "src"):
            v = a.get(k)
            if not v:
                continue
            if v.startswith("#") and len(v) > 1:
                self.anchors.append(v[1:])
            elif v.startswith(("http://", "https://")):
                self.urls.append(v)
        if tag == "script" and not a.get("src"):
            self._in_script, self._buf = True, []

    def handle_endtag(self, tag):
        if tag == "script" and self._in_script:
            self.scripts.append("".join(self._buf))
            self._in_script = False

    def handle_data(self, data):
        if self._in_script:
            self._buf.append(data)


def check_index(root, res):
    path = os.path.join(root, "index.html")
    if not os.path.exists(path):
        res.err("index.html がありません")
        return None
    text = open(path, encoding="utf-8").read()
    scan = _Scan()
    scan.feed(text)

    dup = sorted({i for i in scan.ids if scan.ids.count(i) > 1})
    if dup:
        res.err(f"index.html: id が重複しています: {', '.join(dup)}")
    ids = set(scan.ids)
    missing = sorted({a for a in scan.anchors if a not in ids})
    if missing:
        res.err(f"index.html: ページ内リンクの行き先 id がありません: {', '.join(missing)}")

    node = shutil.which("node")
    if node:
        for i, js in enumerate(scan.scripts):
            if not js.strip():
                continue
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
                f.write(js)
                tmp = f.name
            try:
                p = subprocess.run([node, "--check", tmp], capture_output=True, text=True, encoding="utf-8")
                if p.returncode != 0:
                    lines = (p.stderr or "").strip().splitlines()
                    where = next((l.split(":")[-1] for l in lines if tmp in l or l.endswith(".js")), "?")
                    what = next((l for l in lines if "Error" in l), lines[-1] if lines else "")
                    res.err(f"index.html: {i + 1} 番目のインライン script（その script の {where} 行目付近）に構文の誤り: {what}")
            finally:
                os.unlink(tmp)
    else:
        res.warn("node が見つからないため、インライン JavaScript の構文検査を省きました")

    m = re.search(r"const\s+GITHUB_RAW_BASE\s*=\s*'([^']+)'", text)
    years = {}
    for kind, var in (("muni", "MUNI_YEARS"), ("pref", "PREF_YEARS")):
        mm = re.search(var + r"\s*=\s*\[([^\]]*)\]", text)
        years[kind] = re.findall(r"'([HR]\d+)'", mm.group(1)) if mm else []
        if not years[kind]:
            res.err(f"index.html: {var} を読み取れません")
    if not m:
        res.err("index.html: GITHUB_RAW_BASE を読み取れません")
        return None

    # 外部 URL（属性に書かれたもの + script 内の文字列。例示コメントの example.com は除く）
    urls = set(scan.urls)
    for js in scan.scripts:
        for u in re.findall(r"['\"`](https?://[^'\"`\s$]+)['\"`]", js):
            urls.add(u)
    urls = {u for u in urls if "example.com" not in u and u != m.group(1)}
    return {"base": m.group(1), "years": years, "urls": sorted(urls)}


# ───────────────────────── データ ─────────────────────────

def _no_const(name):
    raise ValueError(f"JSON に {name} があります（ブラウザの JSON.parse で読めません）")


def _pairs(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise ValueError(f"キー「{k}」が重複しています")
        d[k] = v
    return d


def parse_strict(raw):
    return json.loads(raw, parse_constant=_no_const, object_pairs_hook=_pairs)


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def check_detail_rows(f, kind, year, name, field, rows):
    for i, r in enumerate(rows):
        if not isinstance(r, dict):
            f(kind, year, f"{field} の行の形式", name, f"{field}[{i}] が表の行（object）ではありません")
            continue
        if not isinstance(r.get("label"), str) or not r["label"]:
            f(kind, year, f"{field} の label 欠落", name, f"{field}[{i}] に label がありません")
        key = "count" if field == "employees" else "amount"
        if not is_num(r.get(key)):
            f(kind, year, f"{field} の {key} が数値でない", name,
              f"{field}[{i}]（{r.get('label')}）の {key} が数値ではありません: {r.get(key)!r}")


ZEN = str.maketrans("０１２３４５６７８９", "0123456789")


def check_shape(kind, year, data, res):
    f = res.finding
    if not isinstance(data, list):
        f(kind, year, "最上位が配列でない", "*", "最上位が配列ではありません")
        return []
    if len(data) != EXPECTED_DATASETS[kind]:
        f(kind, year, "データセット数", "*", f"データセット数が {len(data)}（想定 {EXPECTED_DATASETS[kind]}）")
    count, entities, seen = 0, [], {}
    for di, ds in enumerate(data):
        if not isinstance(ds, dict):
            f(kind, year, "データセットの形式", "*", f"{di} 番目のデータセットが object ではありません")
            continue
        dsname = str(ds.get("label", di))
        for k, t in DATASET_KEYS.items():
            if not isinstance(ds.get(k), t):
                f(kind, year, f"データセットの {k} 欠落・型違い", dsname, f"データセット {dsname} の {k} がない、または型が違います")
        fy = ds.get("fiscal_year", "")
        if isinstance(fy, str):
            if fy.translate(ZEN) not in era_label(year):
                f(kind, year, "年度表記がファイル名と違う", dsname, f"年度表記が「{fy}」（ファイル名は {year}）")
            elif fy != fy.translate(ZEN):
                f(kind, year, "年度表記に全角数字", dsname, f"年度表記「{fy}」に全角数字（他の年度は半角）")
        munis = ds.get("municipalities") if isinstance(ds.get("municipalities"), dict) else {}
        if not munis:
            f(kind, year, "団体が空", dsname, f"データセット {dsname} に団体がありません")
        pref = ds.get("prefecture", "")
        for name, m in munis.items():
            count += 1
            who = f"{pref} {name}"
            if not isinstance(m, dict):
                f(kind, year, "団体データの形式", who, "団体のデータが object ではありません")
                continue
            entities.append((pref, name, m))
            if re.match(r"\d", name):
                f(kind, year, "団体名の先頭に番号", who, f"団体名「{name}」の先頭に番号が付いています")
            plain = name.lstrip("0123456789")
            if (pref, plain) in seen:
                f(kind, year, "団体の重複", who, f"同じ団体が2回あります（{seen[(pref, plain)]} と {name}）")
            seen[(pref, plain)] = name
            if m.get("name") != name:
                f(kind, year, "name とキーの不一致", who, f"name が「{m.get('name')}」でキーと一致しません")
            for fld in REQUIRED[kind]:
                if fld not in m or m[fld] is None:
                    f(kind, year, f"必須項目 {fld} の欠落", who, f"必須項目 {fld} が欠けています")
            for fld, v in m.items():
                if v is None:
                    continue
                if fld in STR_FIELDS:
                    if not isinstance(v, str) or not v:
                        f(kind, year, f"{fld} が文字列でない", who, f"{fld} が文字列ではありません: {v!r}")
                elif fld in LIST_FIELDS:
                    if not isinstance(v, list):
                        f(kind, year, f"{fld} が配列でない", who, f"{fld} が配列ではありません")
                    else:
                        check_detail_rows(f, kind, year, who, fld, v)
                elif fld in INT_FIELDS:
                    if not isinstance(v, int) or isinstance(v, bool):
                        f(kind, year, f"{fld} が整数でない", who, f"{fld} が整数ではありません: {v!r}")
                elif not is_num(v):
                    f(kind, year, f"{fld} が数値でない", who, f"{fld} が数値ではありません: {v!r}")
                if fld in RANGES and is_num(v):
                    lo, hi = RANGES[fld]
                    if not lo <= v <= hi:
                        f(kind, year, f"{fld} が範囲外", who, f"{fld} = {v} が想定の範囲 {lo}〜{hi} の外です")
                if fld in POSITIVE and is_num(v) and v <= 0:
                    f(kind, year, f"{fld} が 0 以下", who, f"{fld} = {v} が 0 以下です")
            if m.get("unit") not in (None, "千円"):
                f(kind, year, "unit が千円でない", who, f"unit が「{m.get('unit')}」（想定は千円）")
    if count != EXPECTED_COUNT[kind]:
        f(kind, year, "団体数", "*", f"団体数が {count}（想定 {EXPECTED_COUNT[kind]}）")
    return entities


def _amount(rows, label):
    for r in rows or []:
        if isinstance(r, dict) and r.get("label") == label and is_num(r.get("amount")):
            return r["amount"]
    return None


def _top(rows):
    """大項目の行。字下げした行・（一般財源計）等の再掲・「うち」は除く。
    ただし H27〜H30 等は「地方特例交付金等」の親行がなく「　地方特例交付金」が字下げのまま大項目なので含める。"""
    labels = {r.get("label") for r in rows or [] if isinstance(r, dict)}
    out = []
    for r in rows or []:
        if not isinstance(r, dict) or not is_num(r.get("amount")):
            continue
        lab = r.get("label", "")
        if lab == "\u3000地方特例交付金" and "地方特例交付金等" not in labels:
            out.append(r)
            continue
        if r.get("indent") or lab.startswith(("(", "（", "\u3000", "うち")):
            continue
        out.append(r)
    return out


def internal_checks(kind, m):
    """(検査名, 左辺, 右辺) の組を返す。"""
    out = []
    rev, exp = m.get("revenue"), m.get("expenditure")
    rd, ep, en, td = (m.get(k) or [] for k in ("revenue_detail", "expenditure_by_purpose",
                                                 "expenditure_by_nature", "tax_detail"))
    if not all(is_num(x) for x in (rev, exp)):
        return out
    out.append(("差引 = 歳入 - 歳出", m.get("net_balance"), rev - exp))
    total = _amount(rd, "歳入合計")
    if total is not None:
        out.append(("歳入内訳の歳入合計 = 歳入", total, rev))
    out.append(("歳入内訳（大項目）の和 = 歳入",
                sum(r["amount"] for r in _top(rd) if r["label"] != "歳入合計"), rev))
    total = _amount(ep, "歳出合計")
    if total is not None:
        out.append(("目的別の歳出合計 = 歳出", total, exp))
    out.append(("目的別歳出の和 = 歳出",
                sum(r["amount"] for r in _top(ep) if r["label"] != "歳出合計"), exp))
    out.append(("性質別歳出（大項目）の和 = 歳出",
                sum(r["amount"] for r in _top(en) if r["label"] not in ("歳出合計", "合計")), exp))
    lt = m.get("local_tax")
    if is_num(lt):
        out.append(("税目内訳の合計 = 地方税", _amount(td, "合計"), lt))
        rt = _amount(rd, "地方税")
        # 東京都の歳入の地方税は、都が特別区の区域で徴収する市町村税を含み、local_tax（道府県税）より大きい
        if not (kind == "pref" and m.get("name") == "東京都" and rt is not None and rt > lt):
            out.append(("歳入内訳の地方税 = 地方税", rt, lt))
        if kind == "muni":
            leaf = sum(r["amount"] for r in td if isinstance(r, dict) and is_num(r.get("amount"))
                       and r.get("tax1") not in ("小計", "合計") and not str(r.get("label", "")).startswith("うち"))
            out.append(("税目（小計を除く）の和 = 税目内訳の合計", leaf, _amount(td, "合計")))
    return out


def kind_name(kind):
    return "市区町村" if kind == "muni" else "都道府県"


def run_internal(kind, year, entities, res):
    for pref, name, m in entities:
        for check, a, b in internal_checks(kind, m):
            if a is None or b is None:
                continue
            if a != b:
                res.finding(kind, year, "合計: " + check, f"{pref} {name}",
                            f"「{check}」 {a:,} ≠ {b:,}（差 {a - b:,}）")


def load_source_totals():
    rows = []
    if os.path.exists(SOURCE_PATH):
        with open(SOURCE_PATH, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r.get("value", "").strip():
                    rows.append(r)
    return rows


# ───────────────────────── データの取り出し ─────────────────────────

def git(repo, *args, binary=False):
    p = subprocess.run(["git", "-C", repo, *args], capture_output=True)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.decode("utf-8", "replace").strip())
    return p.stdout if binary else p.stdout.decode("utf-8").strip()


def data_files(meta):
    for kind in ("muni", "pref"):
        for y in meta["years"][kind]:
            path = f"json/all_datasets_{y}.json" if kind == "muni" else f"pref_json/all_pref_datasets_{y}.json"
            yield kind, y, path


# ───────────────────────── リンク ─────────────────────────

def probe(url, timeout=20):
    headers = {"User-Agent": "publish-check/1.0"}
    for method in ("HEAD", "GET"):
        try:
            req = urllib.request.Request(url, method=method, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, None
        except urllib.error.HTTPError as e:
            if method == "HEAD" and e.code in (403, 405, 501):
                continue
            return e.code, None
        except Exception as e:  # 接続できない
            if method == "HEAD":
                continue
            return None, str(e)
    return None, "応答なし"


def check_links(meta, res):
    data_urls = [f"{meta['base']}/{p}" for _, _, p in data_files(meta)]
    checked = []
    for url in data_urls + meta["urls"]:
        own = url in data_urls or "zaisei-net" in url
        status, why = probe(url)
        ok = status is not None and 200 <= status < 400
        checked.append((url, status if status else why, ok))
        if not ok:
            msg = f"リンク切れ: {url}（{status or why}）"
            (res.err if own else res.warn)(msg)
    return checked


# ───────────────────────── 本体 ─────────────────────────
def gkey(kind, year, check):
    return f"{kind}|{year}|{check}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.dirname(HERE))
    ap.add_argument("--data-repo", default=os.path.join(os.path.dirname(os.path.dirname(HERE)), "jsons"))
    ap.add_argument("--data-ref", default="origin/main")
    ap.add_argument("--data-dir", help="git を使わずこのフォルダのファイルを検査する")
    ap.add_argument("--no-fetch", action="store_true")
    ap.add_argument("--links", choices=["on", "off"], default="on")
    ap.add_argument("--report")
    ap.add_argument("--write-baseline", action="store_true")
    a = ap.parse_args()

    res = Result()
    meta = check_index(a.root, res)
    entities_all, version = {}, ""

    if meta:
        if not a.data_dir:
            if not os.path.isdir(os.path.join(a.data_repo, ".git")):
                res.err(f"データのリポジトリ {a.data_repo} がありません（--data-repo で指定）")
            else:
                if not a.no_fetch:
                    try:
                        git(a.data_repo, "fetch", "-q", "origin")
                    except RuntimeError as e:
                        res.warn(f"データのリポジトリを fetch できません（手元の {a.data_ref} で検査）: {e}")
                try:
                    version = git(a.data_repo, "rev-parse", "--short", a.data_ref)
                except RuntimeError as e:
                    res.err(f"データの版 {a.data_ref} が見つかりません: {e}")
        for kind, year, path in data_files(meta):
            label = f"{kind_name(kind)} {year}（{path}）"
            try:
                if a.data_dir:
                    raw = open(os.path.join(a.data_dir, path), "rb").read()
                elif version:
                    raw = git(a.data_repo, "show", f"{a.data_ref}:{path}", binary=True)
                else:
                    continue
            except (OSError, RuntimeError) as e:
                res.err(f"{label}: ファイルを読めません: {e}")
                continue
            try:
                data = parse_strict(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError) as e:
                res.err(f"{label}: JSON として読めません: {e}")
                continue
            ents = check_shape(kind, year, data, res)
            entities_all[(kind, year)] = ents
            run_internal(kind, year, ents, res)

    # データの所見を検査の種類ごとにまとめる
    groups = {}
    for kind, year, check, name, msg in res.data:
        groups.setdefault(gkey(kind, year, check), {})[name] = msg
    sizes = {gkey(k, y, ""): len(e) for (k, y), e in entities_all.items()}

    def compact(key, names):
        k, y, _ = key.split("|", 2)
        return "*" if len(names) >= sizes.get(gkey(k, y, ""), 1 << 30) else sorted(names)

    if a.write_baseline:
        out = {k: compact(k, v) for k, v in sorted(groups.items())}
        with open(BASELINE_PATH, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        sys.stdout.reconfigure(encoding="utf-8")
        print(f"{len(out)} 組（{sum(len(v) for v in groups.values())} 件）を {BASELINE_PATH} に書きました。"
              "内容を確かめてから commit してください。")
        return 0

    baseline = json.load(open(BASELINE_PATH, encoding="utf-8")) if os.path.exists(BASELINE_PATH) else {}
    new, known_hit = [], {}
    for key, names in groups.items():
        allowed = baseline.get(key)
        for name, msg in names.items():
            if allowed == "*" or (isinstance(allowed, list) and name in allowed):
                known_hit.setdefault(key, []).append(name)
            else:
                k, y, check = key.split("|", 2)
                new.append(f"{kind_name(k)} {y} {name}: {msg}")
    for m in new:
        res.err("データ（新しい問題）: " + m)
    resolved = 0
    for key, allowed in baseline.items():
        k, y, _ = key.split("|", 2)
        if (k, y) not in entities_all:
            continue
        now = groups.get(key, {})
        if allowed == "*":
            resolved += 0 if now else 1
        else:
            resolved += sum(1 for n in allowed if n not in now)

    # 元の統計との照合
    src = load_source_totals()
    src_ok, src_ng, covered = 0, 0, set()
    # 市区町村は同名の団体が別の都道府県にある（府中市など）ので都道府県名も合わせる。都道府県のデータは prefecture が共通なので名前だけ
    lookup = {(k, y, p if k == "muni" else "", n): m for (k, y), ents in entities_all.items() for p, n, m in ents}
    for r in src:
        k, y, n, fld = r["kind"], r["year"], r["name"], r["field"]
        pref = r.get("prefecture", "") if k == "muni" else ""
        covered.add((k, y, fld, pref, n))
        m = lookup.get((k, y, pref, n))
        if m is None or not is_num(m.get(fld)):
            res.err(f"元の統計との照合: {k} {y} {n} の {fld} がデータにありません")
            continue
        want = int(float(r["value"]))
        if want == m[fld]:
            src_ok += 1
        else:
            src_ng += 1
            res.err(f"元の統計と合いません: {kind_name(k)} {y} {n} {fld} データ {m[fld]:,} / 出典 {want:,}"
                    f"（{r.get('source', '')}）")
    unverifiable = []
    for (k, y), ents in sorted(entities_all.items()):
        for fld in SOURCE_FIELDS:
            lacking = sum(1 for p, n, m in ents
                          if fld in m and (k, y, fld, p if k == "muni" else "", n) not in covered)
            if lacking:
                unverifiable.append((k, y, fld, lacking))

    checked_links = check_links(meta, res) if (meta and a.links == "on") else []

    # ── 報告 ──
    lines = ["# 公開前検査の結果", ""]
    lines.append(f"- 判定: {'不合格（push を止める）' if res.errors else '合格'}")
    lines.append(f"- データ: {a.data_dir or (a.data_repo + ' ' + a.data_ref + ' = ' + version)}")
    lines.append(f"- 検査したファイル: {len(entities_all)} 件、団体（延べ）: {sum(len(e) for e in entities_all.values())}")
    lines.append(f"- 誤り {len(res.errors)} 件、警告 {len(res.warnings)} 件、"
                 f"既知のデータの問題 {sum(len(v) for v in known_hit.values())} 件（{len(known_hit)} 組）")
    lines.append("")
    if res.errors:
        lines += ["## 誤り（push を止めた理由）", ""] + [f"- {e}" for e in res.errors[:300]]
        if len(res.errors) > 300:
            lines.append(f"- ほか {len(res.errors) - 300} 件")
        lines.append("")
    if res.warnings:
        lines += ["## 警告", ""] + [f"- {w}" for w in res.warnings] + [""]
    lines += ["## 既知のデータの問題（checks/known_issues.json に記録済み。push は止めないが直すべきもの）", ""]
    for key in sorted(known_hit, key=lambda s: (s.split("|")[2], s)):
        k, y, check = key.split("|", 2)
        names = known_hit[key]
        ex = groups[key][names[0]]
        lines.append(f"- {kind_name(k)} {y}「{check}」: {len(names)} 件。例: {names[0]} {ex}")
    if resolved:
        lines.append(f"- 記録のうち解消したもの: {resolved} 件（--write-baseline で記録を更新できる）")
    lines += ["", "## 元の統計（総務省 決算状況調）との照合", ""]
    lines.append(f"- 出典の値（checks/source_totals.csv）: {len(src)} 件、一致 {src_ok} 件、不一致 {src_ng} 件")
    lines.append("- 照合できない項目（出典の値が手元にないため。推測では埋めていない）:")
    for k, y, fld, n in unverifiable:
        lines.append(f"  - {kind_name(k)} {y} {fld}: {n} 団体")
    if checked_links:
        lines += ["", "## リンク", ""]
        for url, st, ok in checked_links:
            lines.append(f"- {'OK' if ok else 'NG'} {st} {url}")
    text = "\n".join(lines) + "\n"
    if a.report:
        with open(a.report, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    summary = [lines[2], lines[4], lines[5]]
    summary += [f"誤り: {e}" for e in res.errors[:30]]
    if len(res.errors) > 30:
        summary.append(f"誤り: ほか {len(res.errors) - 30} 件（--report で全件）")
    summary += [f"警告: {w}" for w in res.warnings[:10]]
    summary.append(f"元の統計と照合できない項目: {len(unverifiable)} 組（出典の値が手元にない）")
    out = "\n".join(summary) + "\n"
    sys.stderr.flush()
    sys.stderr.buffer.write(out.encode("utf-8"))   # python -I では PYTHONIOENCODING が効かないので UTF-8 で直接書く
    sys.stderr.buffer.flush()
    return 1 if res.errors else 0


if __name__ == "__main__":
    sys.exit(main())
