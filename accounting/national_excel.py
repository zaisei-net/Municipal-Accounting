"""
財務省「国の財務書類」Excelの読み込み口。
一般会計・特別会計合算版（gassan）と一般会計単独版（ippan）に対応。
金額単位はExcel内で百万円。読み込み後に千円に変換して返す。

BSシートの列構成:
  col0=科目（資産）, col1=前年度（資産）, col2=本年度（資産）
  col3=科目（負債）, col4=前年度（負債）, col5=本年度（負債）
本年度データは col2（資産）・col5（負債・純資産）を使う。
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from .core import ActivityCostStatement, BalanceSheet, CashFlowStatement


# --- BSシート行インデックス（本年度=col2/col5）---
# 資産側（col2）
_N_ROW_ASSETS      = 35   # 資産合計
_N_ROW_FIXED_A     = 17   # 有形固定資産
_N_ROW_INVEST_A    = 34   # 出資金（投資その他相当）
# 負債側（col5）
_N_ROW_LIAB        = 29   # 負債合計（row29: 負債合計）
_N_ROW_NET         = 32   # 資産・負債差額（row32）
_N_ROW_CUR_LIAB    = 6    # 未払金（流動負債の代表）
_N_ROW_BONDS       = 15   # 公債
_N_ROW_RETIRE      = 20   # 退職給付引当金

# --- PLシート行インデックス（本年度=col2）---
_N_ROW_PERSONNEL   = 6    # 人件費
_N_ROW_SUBSIDY     = 20   # 補助金等（移転費用相当）
_N_ROW_DEPREC      = 28   # 減価償却費
_N_ROW_INTEREST    = 31   # 支払利息
_N_ROW_TOTAL_COST  = 37   # 本年度業務費用合計

# --- CFシート行インデックス（本年度=col2）---
_N_ROW_ADMIN_CF       = 44   # 業務収支
_N_ROW_INVEST_TOT     = 42   # 施設整備支出合計（投資CF代替）
_N_ROW_FINANCE_CF     = 59   # 財務収支


def _to_int_milen(val) -> int:
    """百万円の値を千円に変換（NaNや"-"は0）。"""
    if pd.isna(val) or str(val).strip() in ("-", ""):
        return 0
    return int(float(val)) * 1000


def _find_row_col(df: pd.DataFrame, keyword: str, col: int = 0) -> int | None:
    """指定列でkeywordを含む最初の行インデックスを返す。"""
    for i in range(len(df)):
        v = df.iloc[i, col]
        if not pd.isna(v) and keyword in str(v):
            return i
    return None


def read_national_excel(
    path: str | Path,
    accounting_type: str = "gassan",
    fiscal_year: int = 2024,
) -> tuple[BalanceSheet, ActivityCostStatement, CashFlowStatement]:
    """
    財務省の国の財務書類ExcelからBS・PL・CFを読み込む。

    path: fy2024gassan.xlsx または fy2024ippan.xlsx
    accounting_type: "gassan"（一般会計+特別会計）または "ippan"（一般会計）
    fiscal_year: 年度（西暦）
    """
    xl = pd.ExcelFile(path, engine="openpyxl")

    # --- BS ---
    # 資産: col2（本年度）、負債: col5（本年度）
    bs_df = xl.parse("貸借対照表", header=None)

    total_assets  = _to_int_milen(bs_df.iloc[_N_ROW_ASSETS, 2])
    fixed_assets  = _to_int_milen(bs_df.iloc[_N_ROW_FIXED_A, 2])
    invest_assets = _to_int_milen(bs_df.iloc[_N_ROW_INVEST_A, 2])
    # 流動資産 = 資産合計 - 固定資産 - 出資金
    cur_assets = total_assets - fixed_assets - invest_assets

    total_liab = _to_int_milen(bs_df.iloc[_N_ROW_LIAB, 5])
    net_assets  = _to_int_milen(bs_df.iloc[_N_ROW_NET, 5])
    cur_liab    = _to_int_milen(bs_df.iloc[_N_ROW_CUR_LIAB, 5])
    bonds       = _to_int_milen(bs_df.iloc[_N_ROW_BONDS, 5])
    retire      = _to_int_milen(bs_df.iloc[_N_ROW_RETIRE, 5])
    other_long  = total_liab - cur_liab - bonds - retire

    bs = BalanceSheet(
        entity_id="国",
        entity_type="national",
        fiscal_year=fiscal_year,
        accounting_type=accounting_type,
        current_assets=cur_assets,
        fixed_assets=fixed_assets,
        investment_assets=invest_assets,
        current_liabilities=cur_liab,
        bonds=bonds,
        retirement_reserve=retire,
        other_long_liabilities=other_long,
        net_assets=net_assets,
        renewal_reserve=0,  # 国の財務書類には更新引当金の概念なし
    )

    # --- PL（業務費用計算書）---
    # col2=本年度（col1=前年度）
    pl_df = xl.parse("業務費用計算書", header=None)
    pl = ActivityCostStatement(
        entity_id="国",
        entity_type="national",
        fiscal_year=fiscal_year,
        accounting_type=accounting_type,
        personnel_cost=_to_int_milen(pl_df.iloc[_N_ROW_PERSONNEL, 2]),
        goods_service_cost=0,  # 国PLには物件費等の単一行がないため0
        depreciation=_to_int_milen(pl_df.iloc[_N_ROW_DEPREC, 2]),
        transfer_expenditure=_to_int_milen(pl_df.iloc[_N_ROW_SUBSIDY, 2]),
        financial_cost=_to_int_milen(pl_df.iloc[_N_ROW_INTEREST, 2]),
        fee_revenue=0,  # 財源は区分別収支計算書側に記載
        other_revenue=0,
    )

    # --- CF（区分別収支計算書）---
    # col2=本年度
    cf_df = xl.parse("区分別収支計算書", header=None)
    admin_cf   = _to_int_milen(cf_df.iloc[_N_ROW_ADMIN_CF, 2])
    invest_cf  = _to_int_milen(cf_df.iloc[_N_ROW_INVEST_TOT, 2])
    finance_cf = _to_int_milen(cf_df.iloc[_N_ROW_FINANCE_CF, 2])

    cf = CashFlowStatement(
        entity_id="国",
        entity_type="national",
        fiscal_year=fiscal_year,
        accounting_type=accounting_type,
        admin_cf=admin_cf,
        invest_cf=invest_cf,
        finance_cf=finance_cf,
    )

    return bs, pl, cf
