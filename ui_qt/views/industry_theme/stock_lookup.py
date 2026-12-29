"""題材快照中的股票代碼與名稱搜尋。"""


def search_stock_mappings(mapping_by_theme_stock, query):
    mapping_items = sorted(
        mapping_by_theme_stock.items(),
        key=lambda item: (item[0][2], item[0][0].casefold(), item[0][1].casefold()),
    )
    if query.isnumeric():
        if not query.isascii() or not query.isdigit() or len(query) != 4:
            return [], True
        return [(key, row) for key, row in mapping_items if key[2] == query], False

    needle = query.casefold()
    matches = []
    for key, row in mapping_items:
        name = getattr(row, "stock_name", None)
        if type(name) is str and name.strip() and needle in name.casefold():
            matches.append((key, row))
    return matches, False
