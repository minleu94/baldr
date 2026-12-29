"""產業題材熱圖的覆蓋與排序。"""

from decimal import Decimal


def heatmap_metric_value(r, metric) -> tuple[bool, Decimal | None]:
    cov = r.coverage
    if cov.members <= 0:
        return False, None
    if metric == "turnover":
        val = r.turnover_twd if cov.turnover == cov.members else None
        return (val is not None and val.is_finite()), val
    if metric == "institutional":
        raw = getattr(r, "institutional_net_shares", None)
        val = Decimal(raw) if (cov.institutional_shares == cov.members and raw is not None) else None
        return (val is not None and val.is_finite()), val
    val = r.mean_return_pct if cov.returns == cov.members else None
    return (val is not None and val.is_finite()), val


def order_heatmap_rows(rows, metric):
    def _sort_key(r) -> tuple[int, Decimal, str, str]:
        full, val = heatmap_metric_value(r, metric)
        if full and val is not None:
            return (0, -val, r.chain_name, r.theme_name)
        return (1, Decimal(0), r.chain_name, r.theme_name)

    rows.sort(key=_sort_key)
    complete = sum(_sort_key(row)[0] == 0 for row in rows)
    # 每頁先排列較高的九項，再排列較低的九項；缺值留在最後。
    ordered = []
    low, high = 0, complete
    while low < high:
        top_end = min(low + 9, high)
        bottom_start = max(top_end, high - 9)
        ordered.extend(rows[low:top_end])
        ordered.extend(rows[bottom_start:high])
        low, high = top_end, bottom_start
    ordered.extend(rows[complete:])

    max_turn = max(
        (r.turnover_twd for r in rows if r.coverage.members > 0 and r.coverage.turnover == r.coverage.members and r.turnover_twd is not None and r.turnover_twd.is_finite()),
        default=Decimal(0),
    )
    return ordered, max_turn
