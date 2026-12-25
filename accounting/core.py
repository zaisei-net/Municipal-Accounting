"""
吉田方式公会計の中核データ型。
団体種別・会計区分に依存しない。金額単位は千円。
"""
from __future__ import annotations

from dataclasses import dataclass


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
    # 所在する都道府県名（同名の市町村を区別するため）
    prefecture: str = ""
    # 他団体出資等分（純資産のうち他団体の持ち分。連結だけに現れる）
    minority_interest: int = 0
    # 長期貸付金と短期貸付金の合計
    loans: int = 0
    # 供用中の公共財（建設仮勘定を除く有形固定資産の帳簿価額）。市民の貸借対照表の資産で、
    # 市長の貸借対照表の資産には入らない
    public_assets: int = 0
    # 更新引当金のうち、インフラ資産の工作物（道路、橋りょう、下水道管など）の分
    renewal_infra_works: int = 0
    # 減価償却累計額を行ごとに絶対値にして足した額。符号が混じる原本では renewal_reserve と違う
    renewal_abs_each: int = 0

    @property
    def total_assets(self) -> int:
        return self.current_assets + self.fixed_assets + self.investment_assets

    @property
    def mayor_assets(self) -> int:
        """市長の貸借対照表の資産（現金預金、基金、投資、建設仮勘定、無形固定資産など）"""
        return self.total_assets - self.public_assets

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
    mayor_assets: int

    @property
    def future_tax(self) -> int:
        """将来の税金 = 負債 + 更新引当金 - 市長の資産

        「将来の税金」は「市長の貸借対照表」の負債から資産を除いた金額
        （公会計研究所「彦根市 令和5年度 貸借対照表書」3ページ）。
        供用中の公共財は市民の資産なので引かない。同書の3つの会計区分の額を再現する。
        """
        return self.total_liabilities + self.renewal_reserve - self.mayor_assets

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
    goods_service_cost: int      # 物件費等（row104。減価償却費を含む）
    depreciation: int            # うち減価償却費（row107）
    transfer_expenditure: int    # 移転費用（row113）
    financial_cost: int          # 支払利息（row110）
    # 収益
    fee_revenue: int             # 使用料及び手数料（row119）
    other_revenue: int           # その他収益（row120）
    # 地方の財務書類で純行政コストに含まれるもの。国の読み込み口では使わない
    other_operating_cost: int = 0   # 徴収不能引当金繰入額とその他の業務費用（row111, 112）
    extraordinary_loss: int = 0     # 臨時損失（row122）
    extraordinary_gain: int = 0     # 臨時利益（row128）

    @property
    def net_cost(self) -> int:
        """純行政コスト = 経常費用 - 経常収益 + 臨時損失 - 臨時利益"""
        total_cost = (self.personnel_cost + self.goods_service_cost
                      + self.transfer_expenditure + self.financial_cost
                      + self.other_operating_cost)
        total_rev = self.fee_revenue + self.other_revenue
        return total_cost - total_rev + self.extraordinary_loss - self.extraordinary_gain


@dataclass
class CashFlowStatement:
    """資金収支計算書（CF）。作成していない団体は3つとも None"""
    entity_id: str
    entity_type: str
    fiscal_year: int
    accounting_type: str
    admin_cf: int | None    # 業務活動収支（row181）
    invest_cf: int | None   # 投資活動収支（row194）
    finance_cf: int | None  # 財務活動収支（row201）

    @property
    def total_cf(self) -> int | None:
        if None in (self.admin_cf, self.invest_cf, self.finance_cf):
            return None
        return self.admin_cf + self.invest_cf + self.finance_cf


def citizen_burden_from_bs(bs: BalanceSheet, population: int) -> CitizenBurden:
    return CitizenBurden(
        entity_id=bs.entity_id,
        fiscal_year=bs.fiscal_year,
        accounting_type=bs.accounting_type,
        population=population,
        total_liabilities=bs.total_liabilities,
        renewal_reserve=bs.renewal_reserve,
        mayor_assets=bs.mayor_assets,
    )
