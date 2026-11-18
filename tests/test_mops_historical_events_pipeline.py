from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import sys

import pytest

RESEARCH_DIR = Path(__file__).resolve().parents[1] / "scripts" / "research"
if str(RESEARCH_DIR) not in sys.path:
    sys.path.insert(0, str(RESEARCH_DIR))

from mops_historical_events_pipeline import (  # noqa: E402
    MopsListEvent,
    filter_mops_events_as_of,
    parse_ezsearch_json_bytes,
    resolve_effective_versions_as_of,
    verify_official_2303_evidence,
)


EVIDENCE_DIR = (
    Path(__file__).resolve().parents[1]
    / "output"
    / "tasks"
    / "baldr-dual-data-workstreams-20261117"
    / "evidence"
)


def test_official_2303_evidence_boundary_and_same_title_preservation() -> None:
    report = verify_official_2303_evidence(EVIDENCE_DIR)
    assert report["total_parsed_events"] == 13
    assert report["m12_20241119_published_at_taipei"] == "2024-11-19T14:01:43+08:00"
    assert report["m12_20241119_event_date_taipei"] == "2024-11-25"
    assert report["before_publication_included"] is False
    assert report["at_publication_included"] is True
    assert report["at_1500_decision_included"] is True
    assert report["same_title_20261110_m12_count"] == 2
    assert report["same_title_20261110_f35_count"] == 2

    m36_events = [e for e in report["events"] if e.an_code == "M36"]
    assert len(m36_events) == 1
    assert m36_events[0].published_at_taipei == "2026-11-11T17:02:07+08:00"
    assert m36_events[0].event_date_taipei == "2026-11-11"
    assert "115/11/10" in m36_events[0].detail_body_excerpt

    f35_events = [e for e in report["events"] if e.an_code == "F35" and e.detail_fetched]
    assert len(f35_events) == 3
    assert all(e.detail_kind == "summary_page_requires_row_binding" for e in f35_events)


def test_correction_version_takes_effect_only_at_correction_published_at() -> None:
    raw = json.dumps(
        {
            "status": "success",
            "message": ["回傳成功"],
            "data": [
                {
                    "CDATE": "113/07/01",
                    "CTIME": "10:00:00",
                    "COMPANY_ID": "2330",
                    "COMPANY_NAME": "台積電",
                    "CODE_NAME": "半導體業",
                    "TYPEK": "上市",
                    "AN_CODE": "M14",
                    "AN_NAME": "除息公告",
                    "SUBJECT": "公告本公司除息基準日",
                    "HYPERLINK": "https://mopsov.twse.com.tw/mops/web/ajax_t05sr01_1?SEQ_NO=1&SPOKE_DATE=20240701&SPOKE_TIME=100000&COMPANY_ID=2330",
                },
                {
                    "CDATE": "113/07/05",
                    "CTIME": "16:30:00",
                    "COMPANY_ID": "2330",
                    "COMPANY_NAME": "台積電",
                    "CODE_NAME": "半導體業",
                    "TYPEK": "上市",
                    "AN_CODE": "M14",
                    "AN_NAME": "除息公告",
                    "SUBJECT": "更正公告本公司除息基準日",
                    "HYPERLINK": "https://mopsov.twse.com.tw/mops/web/ajax_t05sr01_1?SEQ_NO=2&SPOKE_DATE=20240705&SPOKE_TIME=163000&COMPANY_ID=2330",
                },
            ],
        },
        ensure_ascii=False,
    ).encode("utf-8")

    events, _ = parse_ezsearch_json_bytes(
        raw,
        fetched_at_utc="2026-11-17T20:00:00+00:00",
        raw_list_file="synthetic.json",
        query_window="1130701..1130710",
    )
    events = [
        MopsListEvent(**{**ev.__dict__, "event_date_taipei": "2024-07-15"})
        for ev in events
    ]

    before_corr = resolve_effective_versions_as_of(
        events, datetime.fromisoformat("2024-07-05T15:00:00+08:00")
    )
    assert len(before_corr) == 1
    assert before_corr[0].is_correction_subject is False
    assert before_corr[0].seq_no == "1"

    after_corr = resolve_effective_versions_as_of(
        events, datetime.fromisoformat("2024-07-05T16:30:00+08:00")
    )
    assert len(after_corr) == 1
    assert after_corr[0].is_correction_subject is True
    assert after_corr[0].seq_no == "2"

    all_as_of = filter_mops_events_as_of(
        events, datetime.fromisoformat("2024-07-05T16:30:00+08:00")
    )
    assert len(all_as_of) == 2
