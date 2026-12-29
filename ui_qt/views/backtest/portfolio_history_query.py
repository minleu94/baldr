"""推薦組合歷史的背景分頁讀取，不依賴 Qt 視窗。"""

import inspect


def fetch_portfolio_history_page(
    repo, generation, append, preserved_run_id, preserved_fallback_entry,
    cursor, offset, page_size, format_entry,
):
    try:
        has_more_page: bool | None = None
        if hasattr(repo, "list_runs_page"):
            list_fn = repo.list_runs_page
            supports_cursor = False
            try:
                params = inspect.signature(list_fn).parameters
                supports_cursor = "cursor" in params or any(
                    p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
                )
            except (TypeError, ValueError):
                supports_cursor = False

            if supports_cursor:
                raw_runs, total_count = list_fn(
                    limit=page_size + 1,
                    offset=offset if cursor is None else 0,
                    cursor=cursor,
                )
                has_more_page = len(raw_runs) > page_size
                runs = raw_runs[:page_size]
            else:
                raw_runs, total_count = list_fn(limit=page_size + 1, offset=offset)
                has_more_page = len(raw_runs) > page_size
                runs = raw_runs[:page_size]
        else:
            all_runs = repo.list_runs()
            total_count = len(all_runs)
            runs = all_runs[offset : offset + page_size]
            has_more_page = (offset + len(runs)) < total_count

        formatted = [format_entry(run) for run in runs]
        next_cursor: tuple[str, str] | None = (
            (str(runs[-1].get("created_at") or ""), str(runs[-1].get("run_id") or ""))
            if runs
            else None
        )
        pinned_entry: tuple[str, str] | None = None
        if not append and preserved_run_id and all(rid != preserved_run_id for _, rid in formatted):
            if hasattr(repo, "get_run_summary"):
                summary = repo.get_run_summary(preserved_run_id)
                if summary is not None:
                    pinned_entry = format_entry(summary)
            else:
                pinned_entry = preserved_fallback_entry
        return (
            generation,
            True,
            (formatted, total_count, pinned_entry, next_cursor, has_more_page),
            append,
            preserved_run_id,
        )
    except Exception as exc:
        return generation, False, exc, append, preserved_run_id
