"""
総務省「財務書類から得られる各種指標」一覧Excel（市区町村・都道府県）から
人口データを取得する。

列構成（市区町村・都道府県とも共通）:
  col0: 団体コード, col1: 都道府県名, col2: 団体名（都道府県ファイルでは col1=都道府県名のみ）
  col5: 人口
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd


def _to_int_pop(v) -> int | None:
    """人口セルを整数に変換。'－' や NaN は None。"""
    if pd.isna(v):
        return None
    s = str(v).strip()
    if s in ("－", "-", ""):
        return None
    try:
        return int(float(s))
    except (ValueError, TypeError):
        return None


def load_muni_population(path: str | Path) -> dict[tuple[str, str], int]:
    """
    市区町村指標一覧 Excel から {(都道府県名, 団体名): 人口} の辞書を返す。
    同名の市町村（府中市、池田町など24組）があるので、団体名だけをキーにしない。
    人口が取得できない団体は除外する。
    """
    df = pd.read_excel(path, header=None, engine="openpyxl")
    result: dict[tuple[str, str], int] = {}
    for _, row in df.iterrows():
        pref, name = row.iloc[1], row.iloc[2]
        pop  = _to_int_pop(row.iloc[5])
        if isinstance(pref, str) and isinstance(name, str) and name.strip() and pop is not None:
            result[(pref.strip(), name.strip())] = pop
    return result


def load_pref_population(path: str | Path) -> dict[str, int]:
    """
    都道府県指標一覧 Excel から {都道府県名: 人口} の辞書を返す。
    """
    df = pd.read_excel(path, header=None, engine="openpyxl")
    result: dict[str, int] = {}
    for _, row in df.iterrows():
        name = row.iloc[1]
        pop  = _to_int_pop(row.iloc[4])
        if isinstance(name, str) and name.strip() and pop is not None:
            result[name.strip()] = pop
    return result
