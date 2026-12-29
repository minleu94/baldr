"""T57 官方 PDF 與 XBRL 直接列來源、期間、單位及語義證據。"""

from __future__ import annotations

from collections import Counter
import csv
from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import time
import unicodedata
from typing import Any
from urllib.parse import urlsplit, parse_qs
from zoneinfo import ZoneInfo

from scripts.build_mops_numeric_pit_candidate import parse_listing_event
from scripts.build_mops_statement_pit_candidate import (
    MOPS_XBRL_URL,
    _decode_mops_xbrl,
    _normalize_item_name,
    _validate_xbrl_identity,
    parse_xbrl_metadata,
)

TAIPEI = ZoneInfo("Asia/Taipei")
STATEMENT = "cash_flows_statement"
DIRECT_NAMES = {
    "本期稅前淨利": "本期稅前淨利(淨損)",
    "營運產生之現金流入": "營運產生之現金流入(流出)",
    "營運產生之現金流出": "營運產生之現金流入(流出)",
    "營業活動之淨現金流入": "營業活動之淨現金流入(流出)",
    "營業活動之淨現金流出": "營業活動之淨現金流入(流出)",
    "投資活動之淨現金流入": "投資活動之淨現金流入(流出)",
    "投資活動之淨現金流出": "投資活動之淨現金流入(流出)",
    "籌資活動之淨現金流入": "籌資活動之淨現金流入(流出)",
    "籌資活動之淨現金流出": "籌資活動之淨現金流入(流出)",
    "本期現金及約當現金增加數": "本期現金及約當現金增加(減少)數",
    "本期現金及約當現金減少數": "本期現金及約當現金增加(減少)數",
}
MARKETS = {
    "Listed company": "sii",
    "Over-the-counter": "otc",
    "Emerging Stock Company (Applying for listing on TWSE/GTSM)": "rotc",
}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, payload: object) -> None:
    with path.open("x", encoding="utf8") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2, default=str)


def write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("x", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def capture_xbrl(run: Path, code: str, quarter: str) -> dict[str, Any]:
    import requests

    year, season = quarter.split("-Q")
    params = {
        "step": "1",
        "CO_ID": code,
        "SYEAR": str(int(year)),
        "SSEASON": season,
        "REPORT_ID": "C",
    }
    # 使用現有官方合併報表 ID，避免自行推定 XBRL report type。
    from scripts.build_mops_statement_pit_candidate import _REPORT_BASIS_XBRL_ID

    params["REPORT_ID"] = _REPORT_BASIS_XBRL_ID["consolidated"]
    attempts = []
    for i in range(3):
        detail = {
            "attempt": i + 1,
            "started_at": datetime.now(timezone.utc).isoformat(),
        }
        retry = False
        try:
            with requests.get(
                MOPS_XBRL_URL,
                params=params,
                headers={"User-Agent": "technical-analysis-research-readonly/1.0"},
                timeout=(10, 20),
                stream=True,
                allow_redirects=False,
            ) as response:
                raw = run / f"cashflow-xbrl-attempt-{i + 1}.raw"
                length = 0
                with raw.open("xb") as stream:
                    for chunk in response.iter_content(65536):
                        length += len(chunk)
                        if length > 32 * 1024 * 1024:
                            raise ValueError("XBRL 超過有界上限")
                        stream.write(chunk)
                completed = datetime.now(timezone.utc).isoformat()
                detail.update(
                    http_status=response.status_code,
                    url=response.url,
                    raw_file=str(raw),
                    sha256=sha(raw),
                    bytes=length,
                    completed_at=completed,
                )
                source = urlsplit(response.url)
                expected = urlsplit(MOPS_XBRL_URL)
                retry = response.status_code in {
                    429,
                    500,
                    502,
                    503,
                    504,
                    520,
                    522,
                    524,
                    525,
                }
                if (
                    response.status_code != 200
                    or (source.scheme, source.netloc, source.path)
                    != (expected.scheme, expected.netloc, expected.path)
                    or parse_qs(source.query) != {k: [v] for k, v in params.items()}
                ):
                    raise ValueError("XBRL HTTP 或精確請求身分不符")
                html = _decode_mops_xbrl(raw.read_bytes())
                metadata = parse_xbrl_metadata(html)
                historical_market = MARKETS.get(metadata.get("market", ""))
                if historical_market is None:
                    raise ValueError("XBRL 官方歷史市場未認列")
                _validate_xbrl_identity(
                    html,
                    stock_code=code,
                    period_year=int(year),
                    season=int(season),
                    market=historical_market,
                )
                detail["status"] = "verified"
                attempts.append(detail)
                return {
                    "status": "verified",
                    "historical_market": historical_market,
                    "metadata": metadata,
                    "path": str(raw),
                    "sha256": detail["sha256"],
                    "completed_at": completed,
                    "attempts": attempts,
                }
        except (
            requests.exceptions.Timeout,
            requests.exceptions.ConnectionError,
        ) as exc:
            retry = True
            detail.update(status="failed", reason=str(exc))
        except (OSError, ValueError) as exc:
            detail.update(status="failed", reason=str(exc))
        attempts.append(detail)
        if not retry or i == 2:
            break
        time.sleep((5, 10)[i])
    return {"status": "xbrl_pending", "attempts": attempts}


def numeric_cell(value: str) -> Decimal | None:
    token = (
        unicodedata.normalize("NFKC", value)
        .strip()
        .removeprefix("$")
        .strip()
        .replace(",", "")
    )
    token = re.sub(r"\(\s*\$\s*", "(", token)
    token = re.sub(r"\(\s*", "(", token)
    token = re.sub(r"\s*\)", ")", token)
    if token in {"-", "－", "—"}:
        return None
    if re.fullmatch(r"\(\d+\)", token):
        token = "-" + token[1:-1]
    if not re.fullmatch(r"-?\d+", token):
        raise ValueError("not an integer financial cell")
    return Decimal(token)


def extract_pdf_text(page: Any) -> tuple[str, str]:
    layout = page.extract_text(extraction_mode="layout") or ""
    if layout.strip():
        return layout, "layout"
    # 某些官方電子財報 layout mode 因字型／旋轉輸出空字串，純文字仍有獨立的表格列。
    # 仍必須通過標題、期間、欄數、PDF 列與 XBRL context 完整驗證。
    return page.extract_text() or "", "native_text"


NUMBER_TOKEN = re.compile(
    r"(?<!\S)(?:\(\s*\$?\s*\d[\d,]*\s*\)|\$?\s*-?\d[\d,]*|[-－—])(?=\s|$)"
)


def normalize_header_dates(text: str, roc: int) -> str:
    """官方中文數字日期只在標題區轉為明確同值的民國年月日。"""
    digits = "〇一二三四五六七八九"
    for year in (roc, roc - 1):
        text = text.replace(
            "".join(digits[int(value)] for value in str(year)) + "年", f"{year}年"
        )
    for value in range(31, 0, -1):
        whole = (
            digits[value]
            if value < 10
            else ("十" if value < 20 else digits[value // 10] + "十")
            + (digits[value % 10] if value % 10 else "")
        )
        for suffix in ("月", "日"):
            text = text.replace(whole + suffix, str(value) + suffix)
    return text


def cover_matches_issuer(reader: Any, code: str) -> bool:
    text, _ = extract_pdf_text(reader.pages[0])
    return any(
        re.fullmatch(
            rf"\s*(?:(?:股票|證券|公司)代[碼號]\s*[:：]?\s*)?{re.escape(code)}\s*", line
        )
        for line in text.splitlines()
    )


def xbrl_period_facts(
    html: str, code: str, end: date, statement_type: str
) -> list[dict[str, Any]]:
    """精確核對 entity、期間 context、TWD 與千元 scale；多期 XBRL 不用第一個值猜測。"""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    unit = soup.find("xbrli:unit", id="TWD")
    if unit is None or unit.get_text(strip=True) != "iso4217:TWD":
        raise ValueError("XBRL 單位非官方 TWD")
    start = date(
        end.year, 1 if statement_type == STATEMENT else (end.month - 1) // 3 * 3 + 1, 1
    )
    if statement_type == "balance_sheet":
        start = end
    instant_contexts = set()
    duration_contexts = set()
    for context in soup.find_all("xbrli:context"):
        if context.find("xbrli:scenario") or context.find("xbrli:segment"):
            continue
        entity = context.find("xbrli:identifier")
        if entity is None or entity.get_text(strip=True) != code:
            continue
        period = context.find("xbrli:period")
        if period is None:
            continue
        instant = period.find("xbrli:instant")
        begin = period.find("xbrli:startdate")
        finish = period.find("xbrli:enddate")
        if instant and instant.get_text(strip=True) == end.isoformat():
            instant_contexts.add(context.get("id"))
        if (
            begin
            and finish
            and begin.get_text(strip=True) == start.isoformat()
            and finish.get_text(strip=True) == end.isoformat()
        ):
            duration_contexts.add(context.get("id"))
    facts = []
    for tr in soup.find_all("tr"):
        cells = tr.find_all("td", recursive=False)
        if len(cells) < 2:
            continue
        item_code = cells[0].get_text(strip=True)
        code_pattern = (
            r"[ABCDE]\d{5}|AAAA|BBBB|CCCC|DDDD|EEEE"
            if statement_type == STATEMENT
            else r"[1-9][0-9A-Z]{3,7}"
        )
        if not re.fullmatch(code_pattern, item_code):
            continue
        allowed = (
            instant_contexts
            if statement_type == "balance_sheet"
            or (statement_type == STATEMENT and item_code in {"E00100", "E00200"})
            else duration_contexts
        )
        label = cells[1].find("span", class_="zh") or cells[1]
        name = label.get_text(strip=True)
        candidates = [
            tag
            for tag in tr.find_all("ix:nonfraction")
            if tag.get("contextref") in allowed
            and tag.get("unitref") == "TWD"
            and tag.get("scale") == "3"
            and tag.get("name")
        ]
        if len(candidates) != 1:
            continue
        tag = candidates[0]
        if (
            statement_type == STATEMENT
            and item_code in {"E00100", "E00200"}
            and tag.get("name")
            not in {
                "tifrs-SCF:CashAndCashEquivalentsAtBeginningOfPeriod",
                "tifrs-SCF:CashAndCashEquivalentsAtEndOfPeriod",
            }
        ):
            continue
        try:
            amount = numeric_cell(tag.get_text(strip=True))
        except ValueError:
            continue
        if amount is None:
            continue
        if tag.get("sign") == "-":
            amount = -abs(amount)
        elif tag.get("sign") not in {None, "", "+"}:
            continue
        facts.append(
            {
                "item_code": item_code,
                "official_item_name": name,
                "concept": tag.get("name"),
                "amount": amount,
                "context_id": tag.get("contextref"),
                "unit": "TWD",
                "scale": 3,
            }
        )
    return facts


def direct_cashflow_rows(
    pdf: Path, listing: Path, xbrl: Path, code: str, quarter: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """只接受原報表當期累計、明示 TWD 千元、兩個期間數字欄、唯一直接科目與官方 XBRL 同值。"""
    from bs4 import BeautifulSoup
    from pypdf import PdfReader

    year, season = quarter.split("-Q")
    roc = int(year) - 1911
    event = parse_listing_event(
        listing.read_bytes(), stock_code=code, roc_year=roc, season=int(season)
    )
    if pdf.stat().st_size != int(event["document_size_bytes"]):
        raise ValueError("PDF 大小與正式清冊不一致")
    listing_text = _normalize_item_name(
        BeautifulSoup(listing.read_bytes().decode("big5"), "html.parser").get_text(
            " ", strip=True
        )
    )
    company_name = re.search(r"公司名稱:(.+?)會計期間:", listing_text)
    if company_name is None or not company_name[1]:
        raise ValueError("T57 清冊公司名稱不明")
    html = _decode_mops_xbrl(xbrl.read_bytes())
    meta = parse_xbrl_metadata(html)
    historical_market = MARKETS.get(meta.get("market", ""))
    if historical_market is None:
        raise ValueError("XBRL 市場未辨識")
    _validate_xbrl_identity(
        html,
        stock_code=code,
        period_year=int(year),
        season=int(season),
        market=historical_market,
    )
    end = date.fromisoformat(event["period_end"])
    period_text = f"民國{roc}年及{roc - 1}年1月1日至{end.month}月{end.day}日"
    official = xbrl_period_facts(html, code, end, STATEMENT)
    rows = []
    unmatched = []
    found_pages = 0
    previous_statement = False
    reader = PdfReader(pdf)
    cover_verified = cover_matches_issuer(reader, code)
    for number, page in enumerate(reader.pages, 1):
        text, extraction_mode = extract_pdf_text(page)
        lines = text.splitlines()
        heading = normalize_header_dates(
            _normalize_item_name("".join(line for line in lines[:12])), roc
        )
        full_header = (
            all(token in heading for token in ("合併現金流量表", period_text))
            and (company_name[1] in heading or cover_verified)
            and any(
                unit in heading
                for unit in (
                    "單位:新台幣仟元",
                    "單位:新臺幣仟元",
                    "單位:新台幣千元",
                    "單位:新臺幣千元",
                )
            )
        )
        continuation = (
            previous_statement
            and "承前頁" in heading
            and not any(
                title in heading
                for title in ("財務報表附註", "資產負債表", "綜合損益表", "權益變動表")
            )
        )
        verified_header = (
            (full_header or continuation)
            and f"{roc}年1月1日" in heading
            and f"{roc - 1}年1月1日" in heading
            and f"至{end.month}月{end.day}日" in heading
        )
        previous_statement = verified_header
        if not verified_header:
            continue
        found_pages += 1
        for line_number, line in enumerate(lines, 1):
            printed = re.match(
                r"^\s*([ABCDE]\d{5}|AAAA|BBBB|CCCC|DDDD|EEEE)\s+(.+)$", line
            )
            printed_code = None
            if printed:
                printed_code = printed[1]
                tokens = list(NUMBER_TOKEN.finditer(printed[2]))
                if len(tokens) != 2:
                    continue
                try:
                    amount = numeric_cell(tokens[0][0])
                    numeric_cell(tokens[1][0])
                except ValueError:
                    continue
                if amount is None:
                    continue
                name = _normalize_item_name(
                    printed[2][: tokens[0].start()].strip().rstrip("$").rstrip()
                )
                matched = [
                    item
                    for item in official
                    if item["item_code"] == printed_code and item["amount"] == amount
                ]
            else:
                fields = [
                    part.strip()
                    for part in re.split(r"\s{2,}", line.strip())
                    if part.strip() and part.strip() != "$"
                ]
                if len(fields) not in (3, 4):
                    continue
                try:
                    amount = numeric_cell(fields[-2])
                    numeric_cell(fields[-1])
                except ValueError:
                    continue
                if amount is None:
                    continue
                if len(fields) == 4 and not re.fullmatch(
                    r"[\u4e00-\u9fff()（）\d、]+", fields[1]
                ):
                    continue
                name = _normalize_item_name(fields[0])
                target_name = DIRECT_NAMES.get(name, name)
                matched = [
                    item
                    for item in official
                    if _normalize_item_name(item["official_item_name"]) == target_name
                    and item["amount"] == amount
                ]
            proof = {
                "page": number,
                "line_number": line_number,
                "pdf_line": line,
                "pdf_line_sha256": hashlib.sha256(line.encode()).hexdigest(),
                "pdf_name": name,
                "pdf_printed_code": printed_code,
                "pdf_value_thousand_twd": str(amount),
                "extraction_mode": extraction_mode,
            }
            if len(matched) != 1:
                unmatched.append(
                    dict(proof, reason="no_unique_direct_xbrl_name_and_value")
                )
                continue
            candidate = matched[0]
            rows.append(
                dict(
                    proof,
                    item_code=candidate["item_code"],
                    item_name=candidate["official_item_name"],
                    xbrl_concept=candidate["concept"],
                    xbrl_reported_value=str(candidate["amount"]),
                    xbrl_context_id=candidate["context_id"],
                    xbrl_unit=candidate["unit"],
                    xbrl_scale=candidate["scale"],
                    value_twd=str(amount * Decimal(1000)),
                )
            )
    if not found_pages:
        raise ValueError("沒有可驗證合併現金流量表期間與金額單位的 PDF 頁")
    counts = Counter(row["item_code"] for row in rows)
    unmatched.extend(
        dict(row, reason="duplicate_direct_item_code")
        for row in rows
        if counts[row["item_code"]] > 1
    )
    return [row for row in rows if counts[row["item_code"]] == 1], unmatched


def direct_numbered_rows(
    pdf: Path, listing: Path, xbrl: Path, code: str, quarter: str, statement_type: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """資產負債表期末與損益表單季直接列，各期欄數、列印代碼與 XBRL 同值才接受。"""
    from bs4 import BeautifulSoup
    from pypdf import PdfReader

    if statement_type not in {"balance_sheet", "income_statement"}:
        raise ValueError("未知直接列報表類型")
    year, season = quarter.split("-Q")
    roc = int(year) - 1911
    end = date.fromisoformat(
        parse_listing_event(
            listing.read_bytes(), stock_code=code, roc_year=roc, season=int(season)
        )["period_end"]
    )
    listing_text = _normalize_item_name(
        BeautifulSoup(listing.read_bytes().decode("big5"), "html.parser").get_text(
            " ", strip=True
        )
    )
    company = re.search(r"公司名稱:(.+?)會計期間:", listing_text)
    if company is None:
        raise ValueError("T57 清冊公司名稱不明")
    html = _decode_mops_xbrl(xbrl.read_bytes())
    metadata = parse_xbrl_metadata(html)
    market = MARKETS.get(metadata.get("market", ""))
    if market is None:
        raise ValueError("XBRL 市場未辨識")
    _validate_xbrl_identity(
        html, stock_code=code, period_year=int(year), season=int(season), market=market
    )
    official = xbrl_period_facts(html, code, end, statement_type)
    is_balance = statement_type == "balance_sheet"
    title = "合併資產負債表" if is_balance else "合併綜合損益表"
    expected_count = (
        (4 if int(season) == 4 else 6) if is_balance else (4 if int(season) == 1 else 8)
    )
    start_month = (int(season) - 1) * 3 + 1
    rows = []
    unmatched = []
    pages = 0
    reader = PdfReader(pdf)
    cover_verified = cover_matches_issuer(reader, code)
    for page_number, page in enumerate(reader.pages, 1):
        text, extraction_mode = extract_pdf_text(page)
        lines = text.splitlines()
        heading = normalize_header_dates(_normalize_item_name("".join(lines[:12])), roc)
        if (
            title not in heading
            or (company[1] not in heading and not cover_verified)
            or not any(
                unit in heading
                for unit in (
                    "單位:新台幣仟元",
                    "單位:新臺幣仟元",
                    "單位:新台幣千元",
                    "單位:新臺幣千元",
                )
            )
        ):
            continue
        if is_balance:
            dates = [f"{roc}年{end.month}月{end.day}日", f"{roc - 1}年12月31日"]
            if int(season) != 4:
                dates.append(f"{roc - 1}年{end.month}月{end.day}日")
            if not all(item in heading for item in dates) or heading.rfind(
                dates[0]
            ) > heading.rfind(dates[1]):
                continue
        else:
            # 正式 income_statement 取單季；年度累計欄與 EPS 不在此自動回補。
            dates = [
                f"{roc}年{start_month}月1日",
                f"{roc - 1}年{start_month}月1日",
                f"{roc}年1月1日",
                f"{roc - 1}年1月1日",
            ]
            if not all(item in heading for item in dates) or heading.rfind(
                dates[0]
            ) > heading.rfind(dates[1]):
                continue
            if f"至{end.month}月{end.day}日" not in heading:
                continue
        pages += 1
        for line_no, line in enumerate(lines, 1):
            prefix = re.match(r"^\s*([1-9][0-9A-Z]{3,7})\s+(.+)$", line)
            if not prefix:
                continue
            item_code = prefix[1]
            value_text = prefix[2]
            numbers = list(NUMBER_TOKEN.finditer(value_text))
            if len(numbers) != expected_count:
                continue
            name = _normalize_item_name(
                re.split(
                    r"\s{2,}",
                    value_text[: numbers[0].start()].strip().rstrip("$").rstrip(),
                )[0]
            )
            if "每股" in name or "股數" in name:
                continue
            try:
                amount = numeric_cell(numbers[0][0])
            except ValueError:
                continue
            if amount is None:
                continue
            # PDF 已印出官方 item code。該 code 和同期間的 XBRL 金額唯一相同即保留雙方原始名稱。
            candidates = [
                item
                for item in official
                if item["item_code"] == item_code and item["amount"] == amount
            ]
            proof = {
                "page": page_number,
                "line_number": line_no,
                "pdf_line": line,
                "pdf_line_sha256": hashlib.sha256(line.encode()).hexdigest(),
                "pdf_name": name,
                "pdf_value_thousand_twd": str(amount),
                "item_code": item_code,
                "extraction_mode": extraction_mode,
            }
            if len(candidates) != 1:
                unmatched.append(
                    dict(proof, reason="no_unique_printed_code_name_and_value")
                )
                continue
            candidate = candidates[0]
            rows.append(
                dict(
                    proof,
                    item_name=candidate["official_item_name"],
                    xbrl_concept=candidate["concept"],
                    xbrl_reported_value=str(candidate["amount"]),
                    xbrl_context_id=candidate["context_id"],
                    xbrl_unit=candidate["unit"],
                    xbrl_scale=candidate["scale"],
                    value_twd=str(amount * Decimal(1000)),
                )
            )
    if not pages:
        return [], [
            {
                "reason": "no_unambiguous_numbered_statement_page",
                "statement_type": statement_type,
            }
        ]
    counts = Counter(row["item_code"] for row in rows)
    unmatched.extend(
        dict(row, reason="duplicate_direct_item_code")
        for row in rows
        if counts[row["item_code"]] > 1
    )
    return [row for row in rows if counts[row["item_code"]] == 1], unmatched


