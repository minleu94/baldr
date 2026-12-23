"""第三批（項目 9–11）測試：綜合選股版本化 Preset、個股最新身分／Markdown 匯出。"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from app_module.research_session import ResearchStockContextDTO
from app_module.screener_preset_store import (
    SCREENER_PRESET_SCHEMA_VERSION,
    delete_screener_preset,
    load_screener_presets,
    save_screener_preset,
    validate_preset_criteria,
)
from app_module.stock_research_markdown_export import (
    format_stock_research_report_markdown,
    write_stock_research_report_markdown,
)
from app_module.stock_research_report_dtos import (
    StockPricePointDTO,
    StockReportSourceDTO,
    StockResearchReportDTO,
)
from ui_qt.widgets.screener_custom_filter_panel import ScreenerCustomFilterWorkspace


@pytest.fixture
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


def test_screener_preset_store_roundtrip_legacy_and_stale_fields(tmp_path: Path) -> None:
    store_path = tmp_path / "presets" / "screener_custom_presets.json"

    # 1) 儲存版本化 Preset 並重開讀回
    rec = save_screener_preset(
        store_path,
        "我的動能選股",
        horizon_mode="short",
        criteria={"momentum_20d": {"checked": True, "op": ">=", "val": 8.5}},
    )
    assert rec.schema_version == SCREENER_PRESET_SCHEMA_VERSION
    loaded = load_screener_presets(store_path)
    assert loaded.status == "ok"
    assert len(loaded.presets) == 1
    assert loaded.presets[0].name == "我的動能選股"
    assert loaded.presets[0].criteria["momentum_20d"]["val"] == 8.5

    # 2) 舊版扁平格式相容載入
    legacy_path = tmp_path / "legacy.json"
    legacy_path.write_text(
        json.dumps(
            {
                "舊版配方": {
                    "momentum_20d": {"checked": True, "op": ">=", "val": 5.0},
                    "removed_old_metric": {"checked": True, "op": ">=", "val": 1.0},
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    legacy_loaded = load_screener_presets(legacy_path)
    assert legacy_loaded.status == "ok"
    assert legacy_loaded.migrated_legacy_count == 1
    assert legacy_loaded.warnings
    valid, stale = validate_preset_criteria(
        legacy_loaded.presets[0].criteria,
        valid_keys={"momentum_20d", "volume_20d_lots"},
    )
    assert "momentum_20d" in valid
    assert stale == ("removed_old_metric",)

    # 3) 刪除 Preset
    assert delete_screener_preset(store_path, "我的動能選股") is True
    assert load_screener_presets(store_path).presets == ()


@pytest.mark.parametrize("original", ["{", '{"schema_version":"future.v2","presets":[]}'])
def test_screener_preset_refuses_to_overwrite_unreadable_store(tmp_path: Path, original: str) -> None:
    path = tmp_path / "presets.json"
    path.write_text(original, encoding="utf-8")
    with pytest.raises(ValueError):
        save_screener_preset(path, "新條件", horizon_mode="all", criteria={})
    assert path.read_text(encoding="utf-8") == original


def test_screener_custom_workspace_preset_reopen_and_stale_warning(
    qapp: QApplication, tmp_path: Path
) -> None:
    preset_file = tmp_path / "user_presets.json"
    ws1 = ScreenerCustomFilterWorkspace(
        db_path_resolver=lambda: tmp_path / "missing.db",
        preset_store_path=preset_file,
    )
    first_key = next(iter(ws1._criteria_rows.keys()))
    ws1._criteria_rows[first_key].set_value(checked=True, op=">=", val=12.0)
    expected_specs = ws1.active_criteria()
    ws1.save_current_preset("測試配方A")
    ws1.close()
    ws1.deleteLater()

    # 模擬重開新工作區並載入剛剛儲存的配方 -> 產出完全一致的 active_criteria
    ws2 = ScreenerCustomFilterWorkspace(
        db_path_resolver=lambda: tmp_path / "missing.db",
        preset_store_path=preset_file,
    )
    ok, stale = ws2.load_saved_preset("測試配方A")
    assert ok is True
    assert stale == ()
    assert ws2.active_criteria() == expected_specs

    # 寫入含失效欄位的 Preset 並確認 UI 顯示略過警告不崩潰
    save_screener_preset(
        preset_file,
        "含舊欄位配方",
        horizon_mode="all",
        criteria={
            first_key: {"checked": True, "op": ">=", "val": 3.0},
            "obsolete_field_xyz": {"checked": True, "op": ">=", "val": 99.0},
        },
    )
    ws2.reload_saved_presets()
    ok2, stale2 = ws2.load_saved_preset("含舊欄位配方")
    assert ok2 is True
    assert stale2 == ("obsolete_field_xyz",)
    assert "obsolete_field_xyz" in ws2.preset_status_label.text()
    ws2.close()
    ws2.deleteLater()
    qapp.processEvents()


def test_stock_research_markdown_export_preserves_identity_dates_and_limitations(
    tmp_path: Path,
) -> None:
    report = StockResearchReportDTO(
        stock_code="2330",
        stock_name="台積電",
        market="TWSE",
        industry="半導體",
        as_of="2026-12-03",
        generated_at="2026-12-03T18:00:00+08:00",
        sources=(StockReportSourceDTO("prices", "日線", data_as_of="2026-12-02", quality="degraded"),),
        sections=(),
        available_modules=("price", "fundamental"),
        attention_reasons=("均線多頭排列",),
        key_risks=("短線乖離偏高",),
        limitations=("不含歷史 PIT 季報修訂",),
        price_points=(
            StockPricePointDTO(
                data_date="2026-12-03",
                open_price=Decimal("1000"),
                high_price=Decimal("1015"),
                low_price=Decimal("995"),
                close_price=Decimal("1010"),
                volume=32000,
                turnover=Decimal("32000000"),
                change=Decimal("10"),
                available_at="2026-12-03T16:00:00+08:00",
                source_id="sqlite.daily_prices",
                source_snapshot_hash="sha256:abc",
                quality="observed",
            ),
        ),
    )

    # 1) 一般個股最新查詢模式
    latest_ctx = ResearchStockContextDTO(
        stock_code="2330",
        stock_name="台積電",
        source_kind="explicit_latest_stock_research",
        data_date="2026-12-03",
    )
    md_latest = format_stock_research_report_markdown(
        report,
        context=latest_ctx,
        exported_at=datetime(2026, 12, 22, 17, 0, tzinfo=ZoneInfo("Asia/Taipei")),
    )
    assert "# 個股研究報告：2330 台積電" in md_latest
    assert "一般個股研究（最新可用本機資料，非歷史推薦快照）" in md_latest
    assert "2026-12-03" in md_latest
    assert "不含歷史 PIT 季報修訂" in md_latest
    assert "均線多頭排列" in md_latest
    assert "| 日線 | available／degraded／unknown | 2026-12-02 |" in md_latest

    # 2) 歷史快照下鑽模式並實際寫檔
    hist_ctx = ResearchStockContextDTO(
        stock_code="2330",
        stock_name="台積電",
        source_kind="saved_recommendation",
        source_label="每日推薦",
        decision_date="2026-12-01",
        data_date="2026-12-01",
        result_id="rec_demo_001",
        source_snapshot_id="snap_001",
        source_snapshot_hash="sha256:deadbeef",
    )
    out_md = tmp_path / "2330_report.md"
    write_stock_research_report_markdown(out_md, report, context=hist_ctx)
    written = out_md.read_text(encoding="utf-8")
    assert "決策日：2026-12-01" in written
    assert "rec_demo_001" in written
    assert "snap_001" in written
    assert "sha256:deadbeef" in written
