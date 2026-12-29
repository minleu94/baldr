"""候選列篩選與群組統計，保留表格更新與來源身份。"""


def apply_candidate_row_filters(
    entries, query, states_by_identity, review_filter, counts, section_filter,
    active_section, use_fast_section_filter, table, hidden_cache,
):
    matching_count = 0
    eligible_count = 0
    eligible_codes = set()
    typed_count = 0
    unknown_count = 0
    pure_self_count = 0
    manual_cnt = 0
    other_cnt = 0
    unmarked_cnt = 0

    updates_were_enabled = table.updatesEnabled()
    table.setUpdatesEnabled(False)
    try:
        for row_index, entry in enumerate(entries):
            code, code_cf, name_cf, source_str, source_label, identity, bm_verified, bm_declared = entry
            if bm_verified:
                typed_count += 1
            elif bm_declared:
                unknown_count += 1
            if not bm_verified and source_str == "manual":
                pure_self_count += 1

            if section_filter is not None:
                if use_fast_section_filter:
                    if active_section == "research_bookmarks":
                        in_section = bm_verified
                    elif active_section == "pure_self":
                        in_section = (not bm_verified) and (source_str == "manual")
                    elif active_section == "candidates":
                        in_section = not bm_verified
                    else:
                        in_section = True
                else:
                    in_section = bool(
                        section_filter(
                            {
                                "證券代號": code,
                                "source": source_str,
                                "來源": source_label,
                                "research_bookmark": {"schema_version": "cached"} if bm_verified else None,
                            }
                        )
                    )
                if not in_section:
                    if not hidden_cache[row_index]:
                        table.setRowHidden(row_index, True)
                        hidden_cache[row_index] = True
                    continue

            if source_str == "manual":
                manual_cnt += 1
            elif source_str or source_label:
                other_cnt += 1
            else:
                unmarked_cnt += 1

            eligible_count += 1
            if code:
                eligible_codes.add(code)
            state = states_by_identity.get(identity, "unknown") if identity is not None else "unknown"
            counts[state] += 1
            if query:
                text_ok = (query in code_cf) or (query in name_cf)
            else:
                text_ok = True
            matches = text_ok and (review_filter == "all" or state == review_filter)
            hide = not matches
            if hidden_cache[row_index] != hide:
                table.setRowHidden(row_index, hide)
                hidden_cache[row_index] = hide
            if matches:
                matching_count += 1
    finally:
        table.setUpdatesEnabled(updates_were_enabled)

    stats = (active_section, typed_count, unknown_count, pure_self_count,
             manual_cnt, other_cnt, unmarked_cnt, eligible_count)
    return matching_count, eligible_count, eligible_codes, stats
