from dataclasses import dataclass


@dataclass(frozen=True)
class ThemeTokens:
    """全站 Midnight Analyst 設計系統 Token（表面階層、語意色、字級、間距與控制項規格）。"""

    app_bg: str
    surface_1: str
    surface_2: str
    surface_3: str
    border: str
    text_primary: str
    text_secondary: str
    text_muted: str
    accent: str
    accent_hover: str
    # 舊版相容欄位（#22c55e）；新狀態指示請一律改用 status_success（#2dd4bf）。
    success: str
    warning: str
    danger: str
    info: str
    status_success: str = "#2dd4bf"
    status_error: str = "#e879f9"
    status_warning: str = "#f6b44b"
    status_info: str = "#77aef5"
    status_success_bg: str = "#0b2624"
    status_error_bg: str = "#27162d"
    status_warning_bg: str = "#221a10"
    status_info_bg: str = "#0b1c27"
    status_neutral_bg: str = "#111827"
    accent_warm: str = "#d97706"
    # 台股市場方向色（紅漲、綠跌、平盤中性）
    market_up: str = "#ef4444"
    market_down: str = "#22c55e"
    market_flat: str = "#a8b3c2"
    # 舊版通用資料色保留相容；市場方向請使用 market_*。
    data_positive: str = "#22c55e"
    data_negative: str = "#ef4444"
    data_neutral: str = "#a8b3c2"
    # 互動與狀態表面
    table_hover: str = "#20334a"
    table_selected: str = "#16324a"
    focus_ring: str = "#75cdf5"
    disabled_bg: str = "#101722"
    disabled_fg: str = "#909aaa"
    border_subtle: str = "#1f2937"
    # 圓角規格（px）
    radius_sm: int = 4
    radius_md: int = 6
    radius_lg: int = 8
    radius_panel: int = 6
    radius_badge: int = 4
    # 間距規格（px）
    space_xs: int = 4
    space_sm: int = 8
    space_md: int = 12
    space_lg: int = 16
    # 控制項與表格規格（px）
    control_height: int = 28
    control_height_compact: int = 24
    table_row_height: int = 30
    table_row_height_compact: int = 28
    icon_size_sm: int = 14
    icon_size_md: int = 16
    # 字體與字級規格（pt）
    font_size_page_title: int = 19
    font_size_section_title: int = 11
    font_size_kpi: int = 15
    font_size_body: int = 10
    font_size_caption: int = 9
    font_family: str = "'Microsoft JhengHei UI', 'Segoe UI', Arial"
    mono_family: str = "Consolas, 'Cascadia Mono', monospace"


MIDNIGHT_ANALYST = ThemeTokens(
    app_bg="#070b12",
    surface_1="#101722",
    surface_2="#182231",
    surface_3="#223047",
    border="#2a3548",
    text_primary="#eef3f8",
    text_secondary="#a8b3c2",
    # 次要／未知文字仍須在最亮的共用底色 surface_3 上達到一般文字對比。
    text_muted="#909aaa",
    accent="#4fb7e5",
    accent_hover="#75cdf5",
    success="#22c55e",
    warning="#f6b44b",
    danger="#f05b5b",
    info="#77aef5",
    status_success="#2dd4bf",
    status_error="#e879f9",
    status_warning="#f6b44b",
    status_info="#77aef5",
    status_success_bg="#0b2624",
    status_error_bg="#27162d",
    status_warning_bg="#221a10",
    status_info_bg="#0b1c27",
    status_neutral_bg="#111827",
    accent_warm="#d97706",
    market_up="#ef4444",
    market_down="#22c55e",
    market_flat="#a8b3c2",
    data_positive="#22c55e",
    data_negative="#ef4444",
    data_neutral="#a8b3c2",
    table_hover="#20334a",
    table_selected="#16324a",
    focus_ring="#75cdf5",
    disabled_bg="#101722",
    disabled_fg="#909aaa",
    border_subtle="#1f2937",
    radius_panel=10,
)
