"""已保存推薦來源的顯示與精確身分驗證。"""

from datetime import date

from app_module.dtos.decision_continuity_dtos import DecisionIdentity


def format_saved_source_labels(options):
    labels = []
    for item in options:
        membership = item.get("membership_status")
        pinned_dates = (
            f"決策日 {item.get('decision_date') or '未提供'}｜"
            f"資料日 {item.get('data_date') or '未提供'}"
        )
        if membership == "not_in_result":
            detail = (
                f"同股明列未入選：{item.get('screening_reason') or '未提供原因'}｜"
                f"{pinned_dates}"
            )
        elif membership == "saved":
            detail = f"此股已入選｜{pinned_dates}"
        else:
            detail = "來源待驗證"
        labels.append(
            f"{item['result_id']}｜{item.get('result_name') or '未命名結果'}｜{detail}"
        )
    return labels


def validate_selected_source(code, result_id, source, analysis, cutoff):
    analysis_date = str(
        getattr(analysis, "decision_date", "")
        or getattr(analysis, "analysis_date", "")
    ).strip()
    try:
        parsed_date = date.fromisoformat(analysis_date)
    except ValueError:
        parsed_date = None
    status = str(getattr(analysis, "status", "") or "")
    current_identity = (
        status,
        analysis_date,
        str(getattr(analysis, "data_date", "") or "").strip(),
        str(getattr(analysis, "source_id", "") or "").strip(),
        str(getattr(analysis, "source_snapshot_id", "") or "").strip(),
        str(getattr(analysis, "source_snapshot_hash", "") or "").strip(),
    )
    selected_identity = tuple(
        str(source.get(field_name, "") or "").strip()
        for field_name in (
            "membership_status",
            "decision_date",
            "data_date",
            "source_id",
            "source_snapshot_id",
            "source_snapshot_hash",
        )
    )
    exact_membership = status == "saved" or (
        status == "not_in_result"
        and bool(str(getattr(analysis, "reasons", "") or "").strip())
    )
    if (
        str(getattr(analysis, "stock_code", "") or "").strip() != code
        or str(getattr(analysis, "result_id", "") or "").strip() != result_id
        or current_identity != selected_identity
        or not exact_membership
        or parsed_date is None
        or parsed_date.isoformat() != analysis_date
        or parsed_date > cutoff
    ):
        return None, status
    source_snapshot_id = str(getattr(analysis, "source_snapshot_id", "") or "").strip()
    source_snapshot_hash = str(getattr(analysis, "source_snapshot_hash", "") or "").strip()
    if source_snapshot_id == result_id:
        source_snapshot_id = ""
    if source_snapshot_hash == result_id:
        source_snapshot_hash = ""
    identity = DecisionIdentity(
        result_id=result_id,
        stock_code=code,
        source_snapshot_id=source_snapshot_id,
        source_snapshot_hash=source_snapshot_hash,
        decision_date=analysis_date,
    )
    return identity, status
