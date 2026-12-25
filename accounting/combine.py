"""
都道府県と、その区域の市区町村の財務書類を合算する（一層制）。

使い方:
  python -m accounting.combine --csv yoshida_r6_all.csv --jsons ../jsons --out issousei_r6.csv

内部取引の扱い（前提を一つに決めず、場合を並べる）:
  将来の税金 = 負債 + 更新引当金 - 資産
  （資産は市長の貸借対照表の資産。供用中の公共財は含めない）
  - 都道府県と市区町村の間の貸付金は、貸し手の資産と借り手の負債から同じ額を引くので、
    将来の税金は変わらない。資産と負債の総額だけが小さくなる。
  - 出資金は、出資した側の資産だけが減るので、控除した額だけ将来の税金が増える。
    相手の財務書類では他団体出資等分として現れるので、その合計を控除額の上限とする
    （都道府県と市区町村以外の者の持ち分も含むため、実際の額はこれ以下）。
  純行政コスト
  - 都道府県から市区町村への支出は、都道府県の費用と、市区町村がその財源で行う費用の
    両方に入る。市区町村の歳入の都道府県支出金（決算統計）を引いた場合と、
    さらに税交付金（都道府県の目的別歳出）を引いた場合を並べる。
    税交付金が都道府県の行政コストに入っているかは団体ごとには確かめていない。

更新引当金の範囲も2通りを出す。彦根市の例はインフラ資産を含み、大田原市の例（注記21）は
道路・橋りょうを除く。総務省の表では道路と橋りょうだけを分けられないので、
インフラ資産の工作物をすべて除いた額を下限の目安とする（下水道管なども除かれる）。

財務書類が公表されていない市区町村は合算に入らない。1人当たりの額は、
都道府県の人口で割った場合（未公表の団体を0とみなす）と、市区町村の分を
公表した団体の人口で割った場合の2通りを出す。
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import pandas as pd


def _transfers(jsons_dir: Path) -> tuple[dict[str, list[str]], dict[str, int], dict[str, int]]:
    """({都道府県: 全市区町村名}, {都道府県: 市区町村が受けた都道府県支出金}, {都道府県: 税交付金})。金額は千円。"""
    names: dict[str, list[str]] = {}
    grants: dict[str, int] = {}
    data = json.loads((jsons_dir / "json" / "all_datasets_R6.json").read_text(encoding="utf-8"))
    for d in data:
        names[d["prefecture"]] = list(d["municipalities"])
        grants[d["prefecture"]] = sum(
            r["amount"] for m in d["municipalities"].values()
            for r in m["revenue_detail"] if r["label"] == "都道府県支出金")
    pref = json.loads((jsons_dir / "pref_json" / "all_pref_datasets_R6.json").read_text(encoding="utf-8"))
    taxes = {
        name: sum(r["amount"] for r in p["expenditure_by_purpose"] if r["label"].endswith("交付金"))
        for name, p in pref[0]["municipalities"].items()}
    return names, grants, taxes


def combine(csv_path: Path, jsons_dir: Path) -> list[dict]:
    df = pd.read_csv(csv_path)
    names, grants, taxes = _transfers(jsons_dir)
    rows = []
    for (pref, acct), g in df.groupby(["prefecture", "accounting_type"], sort=False):
        p = g[g["entity_type"] == "prefecture"].iloc[0]
        m = g[g["entity_type"] == "municipality"]
        # 決算カードと財務書類では「ヶ」と「ケ」の表記が違う
        have = {n.replace("ヶ", "ケ") for n in m["entity_id"]}
        listed = {n.replace("ヶ", "ケ") for n in names[pref]}
        missing = [n for n in names[pref] if n.replace("ヶ", "ケ") not in have]
        if have - listed:
            raise ValueError(f"団体名が合いません: {pref} {have - listed}")
        pop, mpop = int(p["population"]), int(m["population"].sum())
        ft_p, ft_m = int(p["future_tax_1000yen"]), int(m["future_tax_1000yen"].sum())
        minority = int(g["minority_interest_1000yen"].sum())
        cost = int(g["net_cost_1000yen"].sum())
        rows.append({
            "prefecture": pref,
            "accounting_type": acct,
            "population": pop,
            "municipalities": len(m),
            "missing_municipalities": "、".join(missing),
            "missing_population": pop - mpop,
            "total_assets_1000yen": int(g["total_assets_1000yen"].sum()),
            "mayor_assets_1000yen": int(g["mayor_assets_1000yen"].sum()),
            "total_liabilities_1000yen": int(g["total_liabilities_1000yen"].sum()),
            "renewal_reserve_1000yen": int(g["renewal_reserve_1000yen"].sum()),
            "future_tax_pref_1000yen": ft_p,
            "future_tax_muni_1000yen": ft_m,
            "future_tax_1000yen": ft_p + ft_m,
            "future_tax_max_equity_removed_1000yen": ft_p + ft_m + minority,
            "future_tax_excl_infra_works_1000yen": ft_p + ft_m - int(g["renewal_infra_works_1000yen"].sum()),
            "future_tax_per_capita_yen": round((ft_p + ft_m) * 1000 / pop),
            "future_tax_per_capita_covered_yen": round(ft_p * 1000 / pop + ft_m * 1000 / mpop),
            "pref_loans_1000yen": int(p["loans_1000yen"]),
            "net_cost_simple_1000yen": cost,
            "net_cost_less_grants_1000yen": cost - grants[pref],
            "net_cost_less_grants_and_tax_1000yen": cost - grants[pref] - taxes[pref],
        })
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description="都道府県と市区町村の財務書類の合算")
    ap.add_argument("--csv", required=True, type=Path)
    ap.add_argument("--jsons", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args()
    rows = combine(a.csv, a.jsons)
    with open(a.out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} 行を書き出しました: {a.out}")


if __name__ == "__main__":
    main()
