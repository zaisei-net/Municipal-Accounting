"""
吉田方式の計算結果 CSV → JSON に変換して jsons リポジトリへ配置するスクリプト。

使い方:
  python -m accounting.export_yoshida_json \
    --csv data/yoshida_r6.csv \
    --out path/to/jsons/yoshida/yoshida_r6.json

出力形式（団体名キー → 会計区分キー → 指標）:
  {
    "鳥取県": {
      "general": {
        "future_tax_1000yen": 1881614000,
        "future_tax_per_capita_yen": 3524192,
        "net_cost_1000yen": 123456000,
        "admin_cf_1000yen": 7890000,
        "invest_cf_1000yen": -5000000,
        "finance_cf_1000yen": -2000000,
        "total_assets_1000yen": 999999000,
        "total_liabilities_1000yen": 888888000,
        "renewal_reserve_1000yen": 777777000,
        "population": 534003
      },
      "whole": { ... },
      "consolidated": { ... }
    },
    ...
  }

entity_type が "prefecture" の行は都道府県、"municipality" は市区町村として同じ構造。
"""

from __future__ import annotations

import argparse
import json
import pathlib

import pandas as pd

NUMERIC_COLS = [
    "future_tax_1000yen",
    "future_tax_per_capita_yen",
    "net_cost_1000yen",
    "admin_cf_1000yen",
    "invest_cf_1000yen",
    "finance_cf_1000yen",
    "total_assets_1000yen",
    "total_liabilities_1000yen",
    "renewal_reserve_1000yen",
    "population",
]


def export(csv_path: str | pathlib.Path, out_path: str | pathlib.Path) -> int:
    """
    CSV を読み込んで JSON に変換する。変換した団体数を返す。
    """
    df = pd.read_csv(csv_path)

    out: dict = {}
    for _, row in df.iterrows():
        name = str(row["entity_id"])
        acct = str(row["accounting_type"])
        if name not in out:
            out[name] = {}
        entry: dict = {}
        for col in NUMERIC_COLS:
            if col in row.index:
                v = row[col]
                entry[col] = int(v) if pd.notna(v) else None
        out[name][acct] = entry

    out_path = pathlib.Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(out, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    return len(out)


def main() -> None:
    parser = argparse.ArgumentParser(description="吉田方式CSV → JSON 変換")
    parser.add_argument("--csv", required=True, help="入力 CSV パス")
    parser.add_argument("--out", required=True, help="出力 JSON パス")
    args = parser.parse_args()

    n = export(args.csv, args.out)
    print(f"{n} 団体を書き出しました: {args.out}")


if __name__ == "__main__":
    main()
