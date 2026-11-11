import json

from ui_qt.views.backtest.research_run_evidence_summary import (
    summarize_research_run_evidence,
)


def test_run_evidence_summary_shows_saved_fields_without_claiming_qualification():
    summary = summarize_research_run_evidence(
        json.dumps(
            {
                "start_date": "2026-01-01",
                "end_date": "2026-06-30",
                "universe": ["2330", "2317"],
                "fee_bp_x100": 1425,
                "slippage_bp_x100": 500,
                "data_cutoff_date": "2026-06-30",
                "data_fingerprint": "sha256:fixture",
                "data_manifest": {
                    "single_backtest_rule_execution": {
                        "qualification": {"historical_pit_eligible": False}
                    }
                },
                "benchmark_results": {"taiex": {"total_return": "0.1"}},
            }
        )
    )

    assert "期間 2026-01-01～2026-06-30" in summary
    assert "母體 2 檔（成員完整性未核）" in summary
    assert "費率 14.25 bp／滑價 5 bp" in summary
    assert "歷史 PIT 宣告 保存值為 false" in summary
    assert "同期／同母體相容性未核" in summary
    assert "來源權威與歷史可得時間未由此核驗" in summary
    assert "樣本／outcome 成熟度未由本 run metadata 核驗" in summary
    assert "不授予比較資格、有效績效或正式接受" in summary


def test_run_evidence_summary_keeps_missing_and_conflicting_fields_unknown():
    missing = summarize_research_run_evidence(
        json.dumps({"stock_code": "2330", "start_date": "", "end_date": ""})
    )
    assert "期間 未知" in missing
    assert "母體 1 檔（legacy 單股欄位；母體完整性未核）" in missing
    assert "成本 未知" in missing
    assert "歷史 PIT 宣告 未提供／未知" in missing
    assert "未找到已保存 baseline 欄位／未知" in missing

    conflict = summarize_research_run_evidence(
        json.dumps(
            {
                "data_manifest": {
                    "left": {"historical_pit_eligible": True},
                    "right": {"historical_pit_eligible": False},
                }
            }
        )
    )
    assert "歷史 PIT 宣告 衝突，未知" in conflict


def test_run_evidence_summary_does_not_parse_non_object_metadata_as_qualified():
    summary = summarize_research_run_evidence("[]")
    assert "metadata 不是 object" in summary
    assert "均未知" in summary
