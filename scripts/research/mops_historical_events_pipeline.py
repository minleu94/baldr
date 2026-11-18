"""MOPS 歷史事件資料管線與時間可得性驗證工具。

依循專案時間可得性原則：
1. MOPS 公告列表顯示的官方公告日期與時間（CDATE + CTIME，台北時間），即為該公告版本之歷史可得時間 (`published_at_taipei`)。
2. 擷取時間 (`fetched_at_utc`)、原件位元組與 SHA-256 另行保存，不與歷史可得時間混用。
3. 官方公告時間 (`published_at_taipei`) 與事實發生日 (`event_date_taipei`) 嚴格分欄。
4. 保留相同標題但不同秒數或序號 (`SEQ_NO`) 之多筆紀錄；更正公告自更正公告時間起生效。
5. 彙整頁 (`ajax_t100sb02_1` 等) 與個股逐筆公告詳頁 (`ajax_t05sr01_1`) 分開標記，不未經版本綁定即套用彙整數值。
"""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import time
from typing import Any, Iterable, Mapping, Optional, Sequence
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen

TAIPEI_TZ = timezone(timedelta(hours=8))
EZSEARCH_URL = "https://mopsov.twse.com.tw/mops/web/ezsearch_query"
DEFAULT_USER_AGENT = "BaldrResearchAudit/1.0 (+https://mopsov.twse.com.tw/)"
DEFAULT_ROW_CAP_WARNING = 200


@dataclass(frozen=True)
class MopsListEvent:
    """MOPS 公告列表單筆事件紀錄。"""

    event_uid: str
    company_id: str
    company_name: str
    market: str
    industry_name: str
    an_code: str
    an_name: str
    subject: str
    cdate_roc: str
    ctime_taipei: str
    published_at_taipei: str
    published_at_utc: str
    seq_no: str
    spoke_date_ad: str
    spoke_time_hhmmss: str
    source_url: str
    endpoint_name: str
    link_kind: str
    is_correction_subject: bool
    query_window: str
    query_status: str
    fetched_at_utc: str
    raw_list_file: str
    raw_list_sha256: str
    event_date_taipei: Optional[str] = None
    detail_fetched: bool = False
    detail_file: str = ""
    detail_sha256: str = ""
    detail_kind: str = ""
    detail_seq_no: str = ""
    detail_clause: str = ""
    detail_body_excerpt: str = ""


def roc_slash_to_iso_date(roc_date: str) -> str:
    """將民國日期 (`YYY/MM/DD` 或 `YYYMMDD`) 轉為西元 `YYYY-MM-DD`。"""
    cleaned = roc_date.strip()
    if "/" in cleaned:
        parts = cleaned.split("/")
        if len(parts) != 3:
            raise ValueError(f"無法解析民國日期: {roc_date!r}")
        year = int(parts[0]) + 1911
        month = int(parts[1])
        day = int(parts[2])
        return f"{year:04d}-{month:02d}-{day:02d}"
    digits = re.sub(r"\D", "", cleaned)
    if len(digits) == 7:
        year = int(digits[:3]) + 1911
        month = int(digits[3:5])
        day = int(digits[5:7])
        return f"{year:04d}-{month:02d}-{day:02d}"
    raise ValueError(f"無法解析民國日期: {roc_date!r}")


def iso_date_to_roc_compact(iso_date: str) -> str:
    """將西元 `YYYY-MM-DD` 轉為 MOPS 查詢用 `YYYMMDD`。"""
    dt = datetime.strptime(iso_date.strip(), "%Y-%m-%d")
    roc_year = dt.year - 1911
    if roc_year <= 0:
        raise ValueError(f"不支援 1912 年前日期: {iso_date!r}")
    return f"{roc_year:03d}{dt.month:02d}{dt.day:02d}"


def parse_mops_published_at(cdate_roc: str, ctime_str: str) -> tuple[datetime, datetime]:
    """將 MOPS CDATE 與 CTIME 轉為台北時間與 UTC Aware Datetime。"""
    iso_day = roc_slash_to_iso_date(cdate_roc)
    cleaned_time = ctime_str.strip()
    if not re.fullmatch(r"\d{2}:\d{2}:\d{2}", cleaned_time):
        raise ValueError(f"無法解析 MOPS 發言時間: {ctime_str!r}")
    dt_taipei = datetime.fromisoformat(f"{iso_day}T{cleaned_time}+08:00")
    return dt_taipei, dt_taipei.astimezone(timezone.utc)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_hyperlink_metadata(hyperlink: str) -> dict[str, str]:
    """解析 MOPS HYPERLINK 端點與查詢參數（含 SEQ_NO、SPOKE_DATE、SPOKE_TIME）。"""
    parsed = urlparse(hyperlink.strip())
    endpoint_name = Path(parsed.path).name
    qs = parse_qs(parsed.query, keep_blank_values=True)
    seq_no = (qs.get("SEQ_NO") or [""])[0].strip()
    spoke_date = (qs.get("SPOKE_DATE") or [""])[0].strip()
    spoke_time = (qs.get("SPOKE_TIME") or [""])[0].strip()
    if endpoint_name == "ajax_t05sr01_1":
        link_kind = "detail_announcement"
    elif endpoint_name in {"ajax_t100sb02_1", "ajax_t05st05", "ajax_t05st03", "ajax_t98sb02"}:
        link_kind = "summary_or_status_page"
    else:
        link_kind = "other_mops_link"
    return {
        "endpoint_name": endpoint_name,
        "link_kind": link_kind,
        "seq_no": seq_no,
        "spoke_date_ad": spoke_date,
        "spoke_time_hhmmss": spoke_time,
    }


class _MopsDetailTableParser(HTMLParser):
    """解析 MOPS `ajax_t05sr01_1` 詳頁表格的輕量級 HTML 解析器。"""

    def __init__(self) -> None:
        super().__init__()
        self._in_th = False
        self._in_td = False
        self._in_pre = False
        self._current_text: list[str] = []
        self._pre_text: list[str] = []
        self.cells: list[tuple[str, str]] = []
        self.pre_blocks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        tag_l = tag.lower()
        if tag_l == "th":
            self._in_th = True
            self._current_text = []
        elif tag_l == "td":
            self._in_td = True
            self._current_text = []
        elif tag_l == "pre":
            self._in_pre = True
            self._pre_text = []

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l == "th" and self._in_th:
            self._in_th = False
            self.cells.append(("th", "".join(self._current_text).strip()))
        elif tag_l == "td" and self._in_td:
            self._in_td = False
            self.cells.append(("td", "".join(self._current_text).strip()))
        elif tag_l == "pre" and self._in_pre:
            self._in_pre = False
            self.pre_blocks.append("".join(self._pre_text).strip())

    def handle_data(self, data: str) -> None:
        if self._in_th or self._in_td:
            self._current_text.append(data)
        if self._in_pre:
            self._pre_text.append(data)


def parse_mops_detail_html(html_text: str, endpoint_name: str = "ajax_t05sr01_1") -> dict[str, Any]:
    """解析 MOPS 詳頁 HTML，抽取事實發生日、序號、條款與說明內文。"""
    if endpoint_name != "ajax_t05sr01_1":
        return {
            "detail_kind": "summary_page_requires_row_binding",
            "event_date_taipei": None,
            "detail_seq_no": "",
            "detail_clause": "",
            "detail_body_excerpt": "",
        }
    parser = _MopsDetailTableParser()
    parser.feed(html_text)
    kv: dict[str, str] = {}
    cells = parser.cells
    for idx, (tag, text) in enumerate(cells):
        if tag == "th" and idx + 1 < len(cells) and cells[idx + 1][0] == "td":
            kv[text] = cells[idx + 1][1]
    event_date_roc = kv.get("事實發生日", "").strip()
    event_date_taipei: Optional[str] = None
    if event_date_roc:
        try:
            event_date_taipei = roc_slash_to_iso_date(event_date_roc)
        except ValueError:
            event_date_taipei = None
    body_text = parser.pre_blocks[0] if parser.pre_blocks else kv.get("說明", "")
    return {
        "detail_kind": "announcement_detail",
        "event_date_taipei": event_date_taipei,
        "detail_seq_no": kv.get("序號", "").strip(),
        "detail_spoke_date_roc": kv.get("發言日期", "").strip(),
        "detail_spoke_time": kv.get("發言時間", "").strip(),
        "detail_subject": re.sub(r"\s+", " ", kv.get("主旨", "").strip()),
        "detail_clause": kv.get("第", "").strip(),
        "detail_body_excerpt": body_text[:400].replace("\r\n", "\n"),
    }


def parse_ezsearch_json_bytes(
    raw_bytes: bytes,
    *,
    fetched_at_utc: str,
    raw_list_file: str,
    query_window: str,
    detail_by_url: Optional[Mapping[str, tuple[str, str, bytes]]] = None,
) -> tuple[list[MopsListEvent], dict[str, Any]]:
    """將 MOPS EZSearch 原始 JSON 回應解析為版本化事件清單與查詢狀態摘要。"""
    raw_sha = sha256_bytes(raw_bytes)
    text = raw_bytes.decode("utf-8-sig", errors="replace").strip()
    payload = json.loads(text)
    source_status = str(payload.get("status", "unknown"))
    source_message = payload.get("message", [])
    rows = payload.get("data") or []
    events: list[MopsListEvent] = []
    for idx, row in enumerate(rows):
        cdate = str(row.get("CDATE", "")).strip()
        ctime = str(row.get("CTIME", "")).strip()
        dt_taipei, dt_utc = parse_mops_published_at(cdate, ctime)
        company_id = str(row.get("COMPANY_ID", "")).strip()
        an_code = str(row.get("AN_CODE", "")).strip()
        subject = re.sub(r"\s+", " ", str(row.get("SUBJECT", "")).strip())
        hyperlink = str(row.get("HYPERLINK", "")).strip()
        link_meta = parse_hyperlink_metadata(hyperlink)
        seq_key = link_meta["seq_no"] or f"row{idx}"
        uid_seed = f"{company_id}|{dt_taipei.isoformat()}|{an_code}|{seq_key}|{sha256_bytes(hyperlink.encode('utf-8'))[:12]}"
        event_uid = f"mops_{sha256_bytes(uid_seed.encode('utf-8'))[:20]}"

        detail_fetched = False
        detail_file = ""
        detail_sha = ""
        detail_kind = ""
        detail_seq_no = ""
        detail_clause = ""
        detail_body_excerpt = ""
        event_date_taipei: Optional[str] = None

        if detail_by_url and hyperlink in detail_by_url:
            detail_file, _, detail_bytes = detail_by_url[hyperlink]
            detail_fetched = True
            detail_sha = sha256_bytes(detail_bytes)
            detail_html = detail_bytes.decode("utf-8-sig", errors="replace")
            parsed_detail = parse_mops_detail_html(detail_html, endpoint_name=link_meta["endpoint_name"])
            detail_kind = str(parsed_detail.get("detail_kind", ""))
            event_date_taipei = parsed_detail.get("event_date_taipei")
            detail_seq_no = str(parsed_detail.get("detail_seq_no", ""))
            detail_clause = str(parsed_detail.get("detail_clause", ""))
            detail_body_excerpt = str(parsed_detail.get("detail_body_excerpt", ""))

        events.append(
            MopsListEvent(
                event_uid=event_uid,
                company_id=company_id,
                company_name=str(row.get("COMPANY_NAME", "")).strip(),
                market=str(row.get("TYPEK", "")).strip(),
                industry_name=str(row.get("CODE_NAME", "")).strip(),
                an_code=an_code,
                an_name=str(row.get("AN_NAME", "")).strip(),
                subject=subject,
                cdate_roc=cdate,
                ctime_taipei=ctime,
                published_at_taipei=dt_taipei.isoformat(),
                published_at_utc=dt_utc.isoformat(),
                seq_no=link_meta["seq_no"],
                spoke_date_ad=link_meta["spoke_date_ad"],
                spoke_time_hhmmss=link_meta["spoke_time_hhmmss"],
                source_url=hyperlink,
                endpoint_name=link_meta["endpoint_name"],
                link_kind=link_meta["link_kind"],
                is_correction_subject=("更正" in subject),
                query_window=query_window,
                query_status=source_status,
                fetched_at_utc=fetched_at_utc,
                raw_list_file=raw_list_file,
                raw_list_sha256=raw_sha,
                event_date_taipei=event_date_taipei,
                detail_fetched=detail_fetched,
                detail_file=detail_file,
                detail_sha256=detail_sha,
                detail_kind=detail_kind,
                detail_seq_no=detail_seq_no,
                detail_clause=detail_clause,
                detail_body_excerpt=detail_body_excerpt,
            )
        )

    summary = {
        "source_status": source_status,
        "source_message": source_message,
        "returned_rows": len(rows),
        "raw_list_sha256": raw_sha,
        "truncation_suspected": len(rows) >= DEFAULT_ROW_CAP_WARNING,
    }
    return events, summary


def filter_mops_events_as_of(
    events: Sequence[MopsListEvent],
    decision_at: datetime,
    *,
    company_id: Optional[str] = None,
) -> list[MopsListEvent]:
    """嚴格依 `published_at <= decision_at` 過濾決策當下可得之 MOPS 事件。"""
    if decision_at.tzinfo is None:
        raise ValueError("decision_at 必須為 timezone-aware datetime")
    out: list[MopsListEvent] = []
    for ev in events:
        if company_id is not None and ev.company_id != company_id:
            continue
        pub_dt = datetime.fromisoformat(ev.published_at_taipei)
        if pub_dt <= decision_at:
            out.append(ev)
    return sorted(out, key=lambda e: (e.published_at_utc, e.seq_no, e.event_uid))


def resolve_effective_versions_as_of(
    events: Sequence[MopsListEvent],
    decision_at: datetime,
    *,
    correction_group_fn: Optional[Any] = None,
) -> list[MopsListEvent]:
    """依決策時點回傳有效版本：若同一事件組在決策前出現更正公告，以最新更正版本為準。"""
    available = filter_mops_events_as_of(events, decision_at)
    if correction_group_fn is None:
        def correction_group_fn(ev: MopsListEvent) -> tuple[str, str, str]:
            return (ev.company_id, ev.an_code, ev.event_date_taipei or ev.cdate_roc)
    grouped: dict[Any, MopsListEvent] = {}
    for ev in available:
        key = correction_group_fn(ev)
        # available 已依時間與序號遞增排序，後者覆蓋前者，即為決策當下最新有效版本
        grouped[key] = ev
    return list(grouped.values())


def fetch_mops_ezsearch_window(
    *,
    company_id: str,
    market: str,
    sdate_iso: str,
    edate_iso: str,
    pro_item: str = "",
    timeout_seconds: int = 20,
) -> tuple[bytes, dict[str, Any]]:
    """對官方 MOPS EZSearch 執行單一有界日期窗查詢，並回傳原件位元組與查詢收據。"""
    sdate_roc = iso_date_to_roc_compact(sdate_iso)
    edate_roc = iso_date_to_roc_compact(edate_iso)
    params = {
        "step": "00",
        "AN": "",
        "RADIO_CM": "2",
        "SUBJECT": "",
        "TYPEK": "",
        "CO_MARKET": market,
        "PRO_ITEM": pro_item,
        "SDATE": sdate_roc,
        "EDATE": edate_roc,
        "CO_ID": company_id,
        "lang": "TW",
    }
    body = urlencode(params).encode("utf-8")
    req = Request(
        EZSEARCH_URL,
        data=body,
        headers={
            "User-Agent": DEFAULT_USER_AGENT,
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        },
        method="POST",
    )
    fetched_at_utc = datetime.now(timezone.utc).isoformat()
    with urlopen(req, timeout=timeout_seconds) as resp:
        raw_bytes = resp.read()
        status_code = getattr(resp, "status", 200)
    receipt = {
        "url": EZSEARCH_URL,
        "request": params,
        "fetched_at_utc": fetched_at_utc,
        "status_code": status_code,
        "bytes": len(raw_bytes),
        "sha256": sha256_bytes(raw_bytes),
    }
    return raw_bytes, receipt


def fetch_mops_detail_url(url: str, timeout_seconds: int = 20) -> tuple[bytes, dict[str, Any]]:
    """擷取單筆 MOPS 詳頁 HTML 並保存原件 hash 與擷取時間。"""
    req = Request(url, headers={"User-Agent": DEFAULT_USER_AGENT}, method="GET")
    fetched_at_utc = datetime.now(timezone.utc).isoformat()
    with urlopen(req, timeout=timeout_seconds) as resp:
        raw_bytes = resp.read()
        status_code = getattr(resp, "status", 200)
    receipt = {
        "url": url,
        "fetched_at_utc": fetched_at_utc,
        "status_code": status_code,
        "bytes": len(raw_bytes),
        "sha256": sha256_bytes(raw_bytes),
    }
    return raw_bytes, receipt


def write_events_csv(path: Path, events: Sequence[MopsListEvent]) -> None:
    """將標準化 MOPS 事件紀錄寫入 CSV。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(MopsListEvent.__dataclass_fields__.keys())
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for ev in events:
            writer.writerow(asdict(ev))


def verify_official_2303_evidence(evidence_dir: Path) -> dict[str, Any]:
    """以既有 2303 官方原件執行結構、秒級邊界與多筆同標題驗證。"""
    receipt_path = evidence_dir / "mops-2303-receipt.json"
    details_receipt_path = evidence_dir / "mops-details-receipt.json"
    list_receipts = json.loads(receipt_path.read_text(encoding="utf-8-sig"))
    detail_receipts = json.loads(details_receipt_path.read_text(encoding="utf-8-sig"))

    detail_by_url: dict[str, tuple[str, str, bytes]] = {}
    for dr in detail_receipts:
        fpath = evidence_dir / dr["file"]
        raw = fpath.read_bytes()
        if sha256_bytes(raw) != dr["sha256"]:
            raise ValueError(f"詳頁 SHA-256 不符: {dr['file']}")
        detail_by_url[dr["url"]] = (dr["file"], dr["sha256"], raw)

    all_events: list[MopsListEvent] = []
    summaries: list[dict[str, Any]] = []
    for lr in list_receipts:
        fpath = evidence_dir / lr["file"]
        raw = fpath.read_bytes()
        if sha256_bytes(raw) != lr["sha256"]:
            raise ValueError(f"列表 SHA-256 不符: {lr['file']}")
        req = lr["request"]
        qwin = f"{req.get('SDATE', '')}..{req.get('EDATE', '')}"
        evs, summary = parse_ezsearch_json_bytes(
            raw,
            fetched_at_utc=lr["fetched_at_utc"],
            raw_list_file=lr["file"],
            query_window=qwin,
            detail_by_url=detail_by_url,
        )
        all_events.extend(evs)
        summaries.append({"file": lr["file"], **summary})

    # 聯電 2024-11-19 M12 邊界驗證
    m12_hist = [e for e in all_events if e.cdate_roc == "113/11/19" and e.an_code == "M12"]
    if len(m12_hist) != 1:
        raise ValueError(f"預期 1 筆 113/11/19 M12，實得 {len(m12_hist)}")
    m12 = m12_hist[0]
    t_before = datetime.fromisoformat("2024-11-19T14:01:42+08:00")
    t_exact = datetime.fromisoformat("2024-11-19T14:01:43+08:00")
    t_cutoff = datetime.fromisoformat("2024-11-19T15:00:00+08:00")

    before_hits = filter_mops_events_as_of([m12], t_before)
    exact_hits = filter_mops_events_as_of([m12], t_exact)
    cutoff_hits = filter_mops_events_as_of([m12], t_cutoff)

    # 同標題多筆 (115/11/10 M12 與 F35) 保留驗證
    nov10_m12 = [e for e in all_events if e.cdate_roc == "115/11/10" and e.an_code == "M12"]
    nov10_f35 = [e for e in all_events if e.cdate_roc == "115/11/10" and e.an_code == "F35"]

    return {
        "total_parsed_events": len(all_events),
        "list_summaries": summaries,
        "m12_20241119_published_at_taipei": m12.published_at_taipei,
        "m12_20241119_event_date_taipei": m12.event_date_taipei,
        "before_publication_included": len(before_hits) > 0,
        "at_publication_included": len(exact_hits) > 0,
        "at_1500_decision_included": len(cutoff_hits) > 0,
        "same_title_20261110_m12_count": len(nov10_m12),
        "same_title_20261110_f35_count": len(nov10_f35),
        "events": all_events,
    }
