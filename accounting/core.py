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


@dataclass
class ActivityCostStatement:
    """行政コスト計算書（PL相当）"""
    entity_id: str
    entity_type: str
    fiscal_year: int
    accounting_type: str
    # 費用
    personnel_cost: int          # 人件費（row99）
    goods_service_cost: int      # 物件費等（row104）
    depreciation: int            # 減価償却費（row107）
    transfer_expenditure: int    # 移転費用（row113）
    financial_cost: int          # 支払利息（row110）
    # 収益
    fee_revenue: int             # 使用料及び手数料（row119）
    other_revenue: int           # その他収益（row120）

    @property
    def net_cost(self) -> int:
        total_cost = (self.personnel_cost + self.goods_service_cost
                      + self.transfer_expenditure + self.financial_cost)
        total_rev = self.fee_revenue + self.other_revenue
        return total_cost - total_rev


@dataclass
class CashFlowStatement:
    """資金収支計算書（CF）"""
    entity_id: str
    entity_type: str
    fiscal_year: int
    accounting_type: str
    admin_cf: int    # 業務活動収支（row181）
    invest_cf: int   # 投資活動収支（row194）
    finance_cf: int  # 財務活動収支（row201）

    @property
    def total_cf(self) -> int:
        return self.admin_cf + self.invest_cf + self.finance_cf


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
