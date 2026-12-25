"""
総務省「統一的な基準による財務書類」Excelの読み込み口。
対象: https://www.soumu.go.jp/iken/kokaikei/R06_chihou_zaimusyorui.html

ファイル構造（都道府県・市区町村ファイルとも共通）:
  pandas index 3  : 団体名（3列ごとに1団体）
  pandas index 6  : 会計区分（一般会計等 / 全体 / 連結）
  col 0〜4        : 科目（5階層）
  col 5           : 空列（区切り）
  col 6〜         : 団体×3会計区分

金額単位: 百万円（Excelの原単位）→ 千円に変換して返す（× 1000）
減価償却累計額: Excelでは負値で記録 → abs() で正に戻す
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Generator

import pandas as pd

from .core import ActivityCostStatement, BalanceSheet, CashFlowStatement

# --- 行インデックス（pandas 0-based） ---
_ROW_ENTITY   = 3   # 団体名
_ROW_ACCT     = 6   # 会計区分
_ROW_ASSETS   = 66  # 資産合計
_ROW_CURRENT_ASSETS     = 55  # 流動資産
_ROW_FIXED_ASSETS       = 8   # 固定資産
_ROW_INVEST_ASSETS      = 42  # 投資その他の資産
_ROW_LIAB     = 86  # 負債合計
_ROW_CURRENT_LIAB       = 75  # 流動負債
_ROW_BONDS              = 68  # 地方債（固定負債内）
_ROW_RETIRE             = 72  # 退職手当引当金
_ROW_NET      = 90  # 純資産合計
_ROW_MINORITY = 89  # 他団体出資等分
_ROW_TANGIBLE = 9   # 有形固定資産
_ROW_CIP      = (25, 34)  # 建設仮勘定（事業用資産、インフラ資産）
_ROW_INFRA_WORKS_DEPR = 31  # インフラ資産の工作物減価償却累計額
_ROW_LOANS    = (49, 58)  # 長期貸付金、短期貸付金

# 更新引当金を構成する減価償却累計額の行（11行）
_RENEWAL_ROWS = [
    14,   # 事業用 建物
    16,   # 事業用 工作物
    18,   # 事業用 船舶
    20,   # 事業用 浮標等
    22,   # 事業用 航空機
    24,   # 事業用 その他
    29,   # インフラ 建物
    31,   # インフラ 工作物
    33,   # インフラ その他
    36,   # 所有外管理資産
    38,   # 物品
]

# --- PL 行インデックス ---
_ROW_PERSONNEL   = 99   # 人件費
_ROW_GOODS       = 104  # 物件費等
_ROW_DEPREC      = 107  # 減価償却費
_ROW_TRANSFER    = 113  # 移転費用
_ROW_INTEREST    = 110  # 支払利息
_ROW_FEE_REV     = 119  # 使用料及び手数料
_ROW_OTHER_REV   = 120  # その他収益
_ROW_OTHER_COST  = (111, 112)  # 徴収不能引当金繰入額、その他（その他の業務費用の内訳）
_ROW_EXT_LOSS    = 122  # 臨時損失
_ROW_EXT_GAIN    = 128  # 臨時利益

# --- CF 行インデックス ---
_ROW_ADMIN_CF    = 181  # 業務活動収支
_ROW_INVEST_CF   = 194  # 投資活動収支
_ROW_FINANCE_CF  = 201  # 財務活動収支

_ACCT_MAP = {
    "一般会計等": "general",
    "全体":       "whole",
    "連結":       "consolidated",
}


def _to_int(v) -> int:
    """百万円の値を千円整数に変換。'-' / '‐' / NaN は 0。"""
    if pd.isna(v):
        return 0
    s = str(v).strip()
    if not s or s in ("-", "‐", "－", "−", "ー"):
        return 0
    try:
        return int(float(s) * 1000)
    except ValueError:
        return 0


def _has_value(v) -> bool:
    """セルに数値があるか（空欄と横棒は、作成していないことを示す）。"""
    if pd.isna(v):
        return False
    try:
        float(str(v).strip())
    except ValueError:
        return False
    return True


# 原本で減価償却累計額の行がずれている団体の正しい値（百万円）。
# どれも令和6年度で、値が1行から2行下にずれている。新城市は前年度の表と照合し、
# ほかは団体が公表した財務書類と照合した（共和町は公表がなく、原本の1行下の値を使う）。
# 出典は zaisei/local_finance/docs/減価償却累計額の照合_R6.md
_DEPR_CORRECTIONS: dict[tuple[str, str, int, str], dict[int, float]] = {
    ("愛知県", "新城市", 2024, "whole"): {14: -45344, 16: -2360, 18: 0},
    ("北海道", "倶知安町", 2024, "consolidated"): {16: -399},
    ("北海道", "共和町", 2024, "consolidated"): {16: -1214},
    ("北海道", "苫前町", 2024, "consolidated"): {16: -304},
    ("北海道", "中標津町", 2024, "consolidated"): {16: -4170, 31: -45428},
    ("岩手県", "田野畑村", 2024, "general"): {29: -32, 31: -23870, 33: 0},
    ("千葉県", "芝山町", 2024, "whole"): {14: -8308, 16: -651, 18: 0},
    ("千葉県", "芝山町", 2024, "consolidated"): {14: -9676, 16: -735, 18: 0},
}


def _depreciation(df: pd.DataFrame, col: int, row: int, fix: dict[int, float]) -> int:
    """減価償却累計額の大きさ（千円、正）を返す。

    正の値は、取得価額があり累計額がそれ以下なら符号の誤りとして数える。
    取得価額の行が空か累計額より小さいときは、取得価額が入っているとみなして数えない。
    """
    d = _to_int(fix.get(row, df.iloc[row, col]))
    if d <= 0:
        return -d
    gross = _to_int(df.iloc[row - 1, col])
    return d if d <= gross else 0


def _renewal(df: pd.DataFrame, col: int, fix: dict[int, float]) -> int:
    """更新引当金（減価償却累計額の合計）を千円で返す。"""
    return sum(_depreciation(df, col, r, fix) for r in _RENEWAL_ROWS)


def read_sheet(
    df: pd.DataFrame,
    entity_type: str,
    fiscal_year: int,
    prefecture: str = "",
) -> Generator[tuple[BalanceSheet, ActivityCostStatement, CashFlowStatement], None, None]:
    """
    シートのDataFrameから全団体×全会計区分の(BS, PL, CF)タプルを生成する。

    entity_type: "municipality" または "prefecture"
    prefecture: 市区町村ファイルの都道府県名（都道府県ファイルでは団体名を使う）

    資産合計に数値がない会計区分は、その団体が作成していないので返さない。
    """
    n_cols = df.shape[1]
    entity_start_cols = range(6, n_cols, 3)

    for start_col in entity_start_cols:
        entity_name = df.iloc[_ROW_ENTITY, start_col]
        if pd.isna(entity_name) or str(entity_name).strip() == "":
            continue
        entity_id = str(entity_name).strip()

        for offset, acct_ja in enumerate(["一般会計等", "全体", "連結"]):
            col = start_col + offset
            if col >= n_cols:
                break
            acct_en = _ACCT_MAP[acct_ja]

            if not _has_value(df.iloc[_ROW_ASSETS, col]):
                continue

            # BS
            assets       = _to_int(df.iloc[_ROW_ASSETS, col])
            cur_assets   = _to_int(df.iloc[_ROW_CURRENT_ASSETS, col])
            inv_assets   = _to_int(df.iloc[_ROW_INVEST_ASSETS, col])
            fixed_assets = assets - cur_assets - inv_assets
            liab         = _to_int(df.iloc[_ROW_LIAB, col])
            cur_liab     = _to_int(df.iloc[_ROW_CURRENT_LIAB, col])
            bonds        = _to_int(df.iloc[_ROW_BONDS, col])
            retire       = _to_int(df.iloc[_ROW_RETIRE, col])
            other_long   = liab - cur_liab - bonds - retire
            net          = _to_int(df.iloc[_ROW_NET, col])
            fix          = _DEPR_CORRECTIONS.get(
                (prefecture or entity_id, entity_id, fiscal_year, acct_en), {})
            renewal      = _renewal(df, col, fix)

            bs = BalanceSheet(
                entity_id=entity_id,
                entity_type=entity_type,
                fiscal_year=fiscal_year,
                accounting_type=acct_en,
                current_assets=cur_assets,
                fixed_assets=fixed_assets,
                investment_assets=inv_assets,
                current_liabilities=cur_liab,
                bonds=bonds,
                retirement_reserve=retire,
                other_long_liabilities=other_long,
                net_assets=net,
                renewal_reserve=renewal,
                prefecture=prefecture or entity_id,
                minority_interest=_to_int(df.iloc[_ROW_MINORITY, col]),
                loans=sum(_to_int(df.iloc[r, col]) for r in _ROW_LOANS),
                public_assets=(_to_int(df.iloc[_ROW_TANGIBLE, col])
                               - sum(_to_int(df.iloc[r, col]) for r in _ROW_CIP)),
                renewal_infra_works=_depreciation(df, col, _ROW_INFRA_WORKS_DEPR, fix),
                renewal_abs_each=sum(abs(_to_int(df.iloc[r, col])) for r in _RENEWAL_ROWS),
            )

            # PL
            pl = ActivityCostStatement(
                entity_id=entity_id,
                entity_type=entity_type,
                fiscal_year=fiscal_year,
                accounting_type=acct_en,
                personnel_cost=_to_int(df.iloc[_ROW_PERSONNEL, col]),
                goods_service_cost=_to_int(df.iloc[_ROW_GOODS, col]),
                depreciation=_to_int(df.iloc[_ROW_DEPREC, col]),
                transfer_expenditure=_to_int(df.iloc[_ROW_TRANSFER, col]),
                financial_cost=_to_int(df.iloc[_ROW_INTEREST, col]),
                fee_revenue=_to_int(df.iloc[_ROW_FEE_REV, col]),
                other_revenue=_to_int(df.iloc[_ROW_OTHER_REV, col]),
                other_operating_cost=sum(_to_int(df.iloc[r, col]) for r in _ROW_OTHER_COST),
                extraordinary_loss=_to_int(df.iloc[_ROW_EXT_LOSS, col]),
                extraordinary_gain=_to_int(df.iloc[_ROW_EXT_GAIN, col]),
            )

            # CF（業務活動収支に数値がなければ、作成していないとみなす）
            has_cf = _has_value(df.iloc[_ROW_ADMIN_CF, col])
            cf = CashFlowStatement(
                entity_id=entity_id,
                entity_type=entity_type,
                fiscal_year=fiscal_year,
                accounting_type=acct_en,
                admin_cf=_to_int(df.iloc[_ROW_ADMIN_CF, col]) if has_cf else None,
                invest_cf=_to_int(df.iloc[_ROW_INVEST_CF, col]) if has_cf else None,
                finance_cf=_to_int(df.iloc[_ROW_FINANCE_CF, col]) if has_cf else None,
            )

            yield bs, pl, cf


def _parse_year(sheet_name: str) -> int:
    """'R6_鳥取県' → 2024（令和6年度）"""
    m = re.match(r"R(\d+)_", sheet_name)
    if m:
        reiwa = int(m.group(1))
        return 2018 + reiwa  # 令和1年=2019、令和6年=2024
    raise ValueError(f"シート名から年度を読み取れません: {sheet_name}")


def load_muni_file(
    path: str | Path,
    sheet_prefix: str = "R6",
) -> list[tuple[BalanceSheet, ActivityCostStatement, CashFlowStatement]]:
    """
    市区町村ファイル（例: tottori_r6.xlsx）を読み込む。
    各団体×会計区分の (BS, PL, CF) タプルのリストを返す。
    """
    xl = pd.ExcelFile(path, engine="openpyxl")
    sheets = [s for s in xl.sheet_names if s.startswith(f"{sheet_prefix}_")]
    if not sheets:
        raise ValueError(f"シート '{sheet_prefix}_*' が見つかりません: {path}")

    result = []
    for sheet in sheets:
        df = xl.parse(sheet, header=None)
        year = _parse_year(sheet)
        result.extend(read_sheet(df, "municipality", year, sheet.split("_", 1)[1]))
    return result


def load_pref_file(
    path: str | Path,
    sheet_prefix: str = "R6",
) -> list[tuple[BalanceSheet, ActivityCostStatement, CashFlowStatement]]:
    """
    都道府県ファイル（例: pref_all_r6.xlsx）を読み込む。
    """
    xl = pd.ExcelFile(path, engine="openpyxl")
    sheets = [s for s in xl.sheet_names if s.startswith(f"{sheet_prefix}_")]
    if not sheets:
        raise ValueError(f"シート '{sheet_prefix}_*' が見つかりません: {path}")

    result = []
    for sheet in sheets:
        df = xl.parse(sheet, header=None)
        year = _parse_year(sheet)
        result.extend(read_sheet(df, "prefecture", year))
    return result
