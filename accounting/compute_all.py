"""
全市区町村・都道府県の吉田方式（将来の税金）を計算してCSVに出力する。

使い方:
  python -I accounting/compute_all.py --cache-dir /path/to/cache --out yoshida_r6.csv

  --cache-dir: ダウンロード済みExcelの置き場所（なければ都度ダウンロード）
  --out      : 出力CSVパス（省略時は stdout）
  --pref     : 都道府県ファイルのパス（省略時はダウンロード）
  --muni-index: 市区町村指標一覧のパス（省略時はダウンロード）
  --pref-index: 都道府県指標一覧のパス（省略時はダウンロード）
  --prefectures: 計算対象の都道府県名をカンマ区切りで指定（省略時は全都道府県）

出力列:
  prefecture, entity_id, entity_type, fiscal_year, accounting_type,
  population, total_assets_1000yen, mayor_assets_1000yen, total_liabilities_1000yen,
  renewal_reserve_1000yen, future_tax_1000yen, future_tax_per_capita_yen,
  future_tax_otawara_1000yen, future_tax_otawara_per_capita_yen,
  net_cost_1000yen, admin_cf_1000yen, invest_cf_1000yen, finance_cf_1000yen,
  minority_interest_1000yen, loans_1000yen,
  renewal_infra_works_1000yen, renewal_abs_each_1000yen

作成していない会計区分の行は出さない。資金収支計算書がない場合、cf の列は空欄になる。
"""
from __future__ import annotations

import argparse
import csv
import sys
import urllib.request
from pathlib import Path

from .core import ActivityCostStatement, BalanceSheet, CashFlowStatement, citizen_burden_from_bs
from .population import load_muni_population, load_pref_population
from .soumu_excel import load_muni_file, load_pref_file
from .urls import MUNI_URLS, MUNI_INDEX_URL, PREF_URL, PREF_INDEX_URL


def _download(url: str, cache_dir: Path | None, filename: str) -> Path:
    if cache_dir:
        cache_dir.mkdir(parents=True, exist_ok=True)
        path = cache_dir / filename
        if path.exists():
            return path
        print(f"ダウンロード: {url}", file=sys.stderr)
        urllib.request.urlretrieve(url, path)
        return path
    # キャッシュなし: 一時ファイルに書く
    import tempfile
    tmp = tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False)
    print(f"ダウンロード: {url}", file=sys.stderr)
    urllib.request.urlretrieve(url, tmp.name)
    return Path(tmp.name)


def compute(
    cache_dir: Path | None = None,
    prefectures: list[str] | None = None,
    pref_path: Path | None = None,
    muni_index_path: Path | None = None,
    pref_index_path: Path | None = None,
) -> list[dict]:
    """
    全市区町村・都道府県のBalanceSheetを計算してdictのリストで返す。
    """
    # 人口データ
    mi = muni_index_path or _download(MUNI_INDEX_URL, cache_dir, "muni_index_r6.xlsx")
    pi = pref_index_path or _download(PREF_INDEX_URL, cache_dir, "pref_index_r6.xlsx")
    muni_pop = load_muni_population(mi)
    pref_pop = load_pref_population(pi)

    rows: list[dict] = []

    def _append(
        bs: BalanceSheet,
        pl: ActivityCostStatement,
        cf: CashFlowStatement,
        pop: int | None,
    ) -> None:
        if pop is None or pop == 0:
            return
        cb = citizen_burden_from_bs(bs, pop)
        # 大田原市の方式（道路、橋りょう、トンネルを更新引当金から除く）の近似。
        # 総務省の表には道路などだけの行がないので、インフラ資産の工作物の減価償却累計額を全部除く。
        # 河川、公園、下水道管なども除くことになり、大田原市の方式の額より小さく出る
        future_tax_otawara = cb.future_tax - bs.renewal_infra_works
        rows.append({
            "prefecture":                   bs.prefecture,
            "entity_id":                    bs.entity_id,
            "entity_type":                  bs.entity_type,
            "fiscal_year":                  bs.fiscal_year,
            "accounting_type":              bs.accounting_type,
            "population":                   pop,
            "total_assets_1000yen":         bs.total_assets,
            "mayor_assets_1000yen":         bs.mayor_assets,
            "total_liabilities_1000yen":    bs.total_liabilities,
            "renewal_reserve_1000yen":      bs.renewal_reserve,
            "future_tax_1000yen":           cb.future_tax,
            "future_tax_per_capita_yen":    round(cb.future_tax_per_capita * 1000),
            "future_tax_otawara_1000yen":   future_tax_otawara,
            "future_tax_otawara_per_capita_yen": round(future_tax_otawara / pop * 1000),
            "net_cost_1000yen":             pl.net_cost,
            "admin_cf_1000yen":             cf.admin_cf,
            "invest_cf_1000yen":            cf.invest_cf,
            "finance_cf_1000yen":           cf.finance_cf,
            "minority_interest_1000yen":    bs.minority_interest,
            "loans_1000yen":                bs.loans,
            "renewal_infra_works_1000yen":  bs.renewal_infra_works,
            "renewal_abs_each_1000yen":     bs.renewal_abs_each,
        })

    # 都道府県
    pf = pref_path or _download(PREF_URL, cache_dir, "pref_all_r6.xlsx")
    for bs, pl, cf in load_pref_file(pf):
        _append(bs, pl, cf, pref_pop.get(bs.entity_id))

    # 市区町村（都道府県別）
    target_prefs = prefectures or list(MUNI_URLS.keys())
    for pref_name in target_prefs:
        url = MUNI_URLS.get(pref_name)
        if url is None:
            print(f"不明な都道府県名: {pref_name}", file=sys.stderr)
            continue
        fname = f"muni_{pref_name}_r6.xlsx"
        path = _download(url, cache_dir, fname)
        for bs, pl, cf in load_muni_file(path):
            _append(bs, pl, cf, muni_pop.get((bs.prefecture, bs.entity_id)))

    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="吉田方式 全市区町村計算")
    parser.add_argument("--cache-dir", help="Excelキャッシュディレクトリ")
    parser.add_argument("--out", help="出力CSVパス（省略時stdout）")
    parser.add_argument("--pref", help="都道府県Excelのパス")
    parser.add_argument("--muni-index", help="市区町村指標一覧のパス")
    parser.add_argument("--pref-index", help="都道府県指標一覧のパス")
    parser.add_argument("--prefectures", help="対象都道府県（カンマ区切り）")
    args = parser.parse_args()

    cache_dir = Path(args.cache_dir) if args.cache_dir else None
    prefectures = args.prefectures.split(",") if args.prefectures else None

    rows = compute(
        cache_dir=cache_dir,
        prefectures=prefectures,
        pref_path=Path(args.pref) if args.pref else None,
        muni_index_path=Path(args.muni_index) if args.muni_index else None,
        pref_index_path=Path(args.pref_index) if args.pref_index else None,
    )

    if not rows:
        print("データなし", file=sys.stderr)
        return

    out = open(args.out, "w", newline="", encoding="utf-8") if args.out else sys.stdout
    writer = csv.DictWriter(out, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    if args.out:
        out.close()
        print(f"{len(rows)} 行を書き出しました: {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
