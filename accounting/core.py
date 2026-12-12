"""
吉田方式公会計の中核データ型。
団体種別・会計区分に依存しない。金額単位は千円。
"""
from dataclasses import dataclass, field


@dataclass
class BalanceSheet:
    """市長のBS（貸借対照表）"""
    entity_id: str
    entity_type: str       # "municipality" | "prefecture" | "combined" | "consolidated"
    fiscal_year: int
    accounting_type: str   # "general" | "whole" | "consolidated"
    current_assets: int
    fixed_assets: int
    investment_assets: int
    current_liabilities: int
    bonds: int
    retirement_reserve: int
    other_long_liabilities: int
    net_assets: int
    # 更新引当金（減価償却累計額の合計。符号は正）
    renewal_reserve: int = 0

    @property
    def total_assets(self) -> int:
        return self.current_assets + self.fixed_assets + self.investment_assets

    @property
    def total_liabilities(self) -> int:
        return (self.current_liabilities + self.bonds
                + self.retirement_reserve + self.other_long_liabilities)


@dataclass
class CitizenBurden:
    """市民のBS（将来の税金）"""
    entity_id: str
    fiscal_year: int
    accounting_type: str
    population: int
    total_liabilities: int
    renewal_reserve: int
    total_assets: int

    @property
    def future_tax(self) -> int:
        return self.total_liabilities + self.renewal_reserve - self.total_assets

    @property
    def future_tax_per_capita(self) -> float:
        if self.population == 0:
            return 0.0
        return self.future_tax / self.population  # 千円/人


def citizen_burden_from_bs(bs: BalanceSheet, population: int) -> CitizenBurden:
    return CitizenBurden(
        entity_id=bs.entity_id,
        fiscal_year=bs.fiscal_year,
        accounting_type=bs.accounting_type,
        population=population,
        total_liabilities=bs.total_liabilities,
        renewal_reserve=bs.renewal_reserve,
        total_assets=bs.total_assets,
    )
