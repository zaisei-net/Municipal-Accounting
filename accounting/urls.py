"""
総務省「令和6年度 統一的な基準による財務書類に関する情報」のURLリスト。
出典: https://www.soumu.go.jp/iken/kokaikei/R06_chihou_zaimusyorui.html
"""

BASE = "https://www.soumu.go.jp/main_content/"

# 都道府県内市区町村ファイル（都道府県名 -> URL）
MUNI_URLS: dict[str, str] = {
    "北海道": BASE + "001091039.xlsx",
    "青森県": BASE + "001091040.xlsx",
    "岩手県": BASE + "001091041.xlsx",
    "宮城県": BASE + "001091042.xlsx",
    "秋田県": BASE + "001091043.xlsx",
    "山形県": BASE + "001091044.xlsx",
    "福島県": BASE + "001091045.xlsx",
    "茨城県": BASE + "001091046.xlsx",
    "栃木県": BASE + "001091047.xlsx",
    "群馬県": BASE + "001091048.xlsx",
    "埼玉県": BASE + "001091049.xlsx",
    "千葉県": BASE + "001091050.xlsx",
    "東京都": BASE + "001091051.xlsx",
    "神奈川県": BASE + "001091052.xlsx",
    "新潟県": BASE + "001091053.xlsx",
    "富山県": BASE + "001091054.xlsx",
    "石川県": BASE + "001091055.xlsx",
    "福井県": BASE + "001091056.xlsx",
    "山梨県": BASE + "001091057.xlsx",
    "長野県": BASE + "001091058.xlsx",
    "岐阜県": BASE + "001091059.xlsx",
    "静岡県": BASE + "001091060.xlsx",
    "愛知県": BASE + "001091061.xlsx",
    "三重県": BASE + "001091062.xlsx",
    "滋賀県": BASE + "001091063.xlsx",
    "京都府": BASE + "001091064.xlsx",
    "大阪府": BASE + "001091065.xlsx",
    "兵庫県": BASE + "001091066.xlsx",
    "奈良県": BASE + "001091067.xlsx",
    "和歌山県": BASE + "001091068.xlsx",
    "鳥取県": BASE + "001091069.xlsx",
    "島根県": BASE + "001091070.xlsx",
    "岡山県": BASE + "001091071.xlsx",
    "広島県": BASE + "001091072.xlsx",
    "山口県": BASE + "001091073.xlsx",
    "徳島県": BASE + "001091074.xlsx",
    "香川県": BASE + "001091075.xlsx",
    "愛媛県": BASE + "001091076.xlsx",
    "高知県": BASE + "001091077.xlsx",
    "福岡県": BASE + "001091078.xlsx",
    "佐賀県": BASE + "001091079.xlsx",
    "長崎県": BASE + "001091080.xlsx",
    "熊本県": BASE + "001091081.xlsx",
    "大分県": BASE + "001091082.xlsx",
    "宮崎県": BASE + "001091083.xlsx",
    "鹿児島県": BASE + "001091084.xlsx",
    "沖縄県": BASE + "001091085.xlsx",
}

# 全都道府県まとめファイル
PREF_URL: str = BASE + "001091038.xlsx"

# 指標一覧（人口データ）
PREF_INDEX_URL: str = BASE + "001094295.xlsx"
MUNI_INDEX_URL: str = BASE + "001094296.xlsx"
