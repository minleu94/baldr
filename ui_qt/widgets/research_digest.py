"""Native, shared current-market projections embedded in existing Qt views."""
from __future__ import annotations

import hashlib
import logging
import time
from decimal import Decimal
from collections import OrderedDict
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QObject, QPointF, QRectF, QRunnable, QSettings, Qt, QThreadPool, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QMessageBox, QLineEdit, QListWidget, QPlainTextEdit, QPushButton,
    QTreeWidget, QTreeWidgetItem, QHeaderView, QMenu,
    QSizePolicy, QToolTip, QVBoxLayout, QWidget,
)

from app_module.studio_snapshot import snapshot
from app_module.taiex_history_presentation import TaiexHistoryBarDTO
from ui_qt.views.taiex_history_view import (TaiexHistoryChart, _compute_moving_average_series, format_chart_price)
from ui_qt.widgets.overview_minutes import MinutePlot, TAIPEI, sessions
from ui_qt.theme import MIDNIGHT_ANALYST as T

LOG = logging.getLogger(__name__)
Row = dict[str, Any]


def fmt(value: Any, n: int = 2, signed: bool = False, unit: str = "") -> str:
    if value is None:
        return "—"
    return format(value, ("+" if signed else "") + f",.{n}f") + unit


def pct(value: Any) -> str:
    return fmt(value, 2, True, "%")


def quality_label(value: Any) -> str:
    return {"degraded": "資料受限", "partial": "部分資料", "unavailable": "無可用資料",
            "observed": "實際觀測", "ok": "正常", "complete": "完整"}.get(
                str(value), str(value or "品質未標示"))


def tint(value: Any) -> str:
    return T.market_up if value and value > 0 else T.market_down if value else T.text_secondary


def label(text: str = "", large: bool = False) -> QLabel:
    out = QLabel(text)
    out.setTextFormat(Qt.TextFormat.PlainText)
    out.setWordWrap(True)
    out.setMinimumWidth(0)
    out.setStyleSheet(f"color: {T.text_primary}; font-size: 12pt; font-weight: 700;" if large
                      else f"color: {T.text_secondary}; font-size: 10pt;")
    return out


def button(text: str, callback: Callable[[], Any]) -> QPushButton:
    out = QPushButton(text)
    out.setCursor(Qt.CursorShape.PointingHandCursor)
    out.clicked.connect(lambda _checked=False: callback())
    return out


def panel() -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setObjectName("researchDigestCard")
    card.setStyleSheet(f"QFrame#researchDigestCard {{background:{T.surface_1};border:1px solid {T.border_subtle};border-radius:12px;}}")
    card.setMinimumWidth(0)
    box = QVBoxLayout(card)
    box.setSpacing(8)
    box.setContentsMargins(14, 12, 14, 12)
    return card, box


class _Read(QRunnable):
    def __init__(self, pool: ResearchData, code: str, task: Callable[[], Row]) -> None:
        super().__init__()
        self.owner, self.code, self.task = pool, code, task
        self.epoch = pool.epoch

    def run(self) -> None:
        if self.owner.closed or self.owner.epoch != self.epoch:
            return
        try:
            result = self.task()
        except Exception:
            LOG.exception("Could not load research projection %s", self.code)
            result = {"error": True}
        try:
            if not self.owner.closed:
                self.owner.completed.emit(self.epoch, self.code, result)
        except RuntimeError:
            pass


class ResearchData(QObject):
    """Window-local read cache. Only current research can request the daily projection."""
    completed = Signal(int, str, object)
    changed = Signal(str)

    def __init__(self, window: Any):
        super().__init__(window)
        self.window = window
        self.path = Path(window.config.db_file)
        self.watchlist = window.watchlist_service
        self.branch = window.broker_flow_service
        self.epoch = 0
        self.closed = False
        self.cache: OrderedDict[str, Row] = OrderedDict()
        self.pending: set[str] = set()
        self.market: Row = {}
        self.stocks: dict[str, Row] = {}
        self.settings = QSettings("baldr", "Studio")
        self.settings.beginGroup(hashlib.sha256(str(self.path).encode()).hexdigest())
        self.completed.connect(self.accept)
        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.timeout.connect(self.refresh)

    @Slot(str, str, result=bool)
    def save(self, code: str, text: str) -> bool:
        if code not in self.stocks or len(text) > 500:
            return False
        self.settings.setValue(code, text)
        self.settings.sync()
        return self.settings.status() == QSettings.Status.NoError

    @Slot(str, bool, result=bool)
    def track(self, code: str, add: bool) -> bool:
        if code not in self.stocks or not self.watchlist:
            QMessageBox.warning(self.window, "自選追蹤", "自選服務未就緒。")
            return False
        try:
            rows = self.watchlist.get_stocks()
            matching = [r for r in rows if r["stock_code"] == code]
            if add and not matching:
                from ui_qt.views.realtime_market_view import RealtimeMarketView
                manual = {r["stock_code"] for r in rows
                          if r.get("source") == "manual" and not r.get("research_bookmark")}
                if len(manual) >= RealtimeMarketView._MAX_GROUP_STOCKS:
                    QMessageBox.warning(self.window, "自選追蹤", "預設名單已達上限，請至全部群組管理。")
                    return False
                self.watchlist.add_stocks([dict(stock_code=code, stock_name=self.stocks[code]["name"])])
            elif not add and matching:
                if (len(matching) > 1 or matching[0].get("source") != "manual"
                        or matching[0].get("research_bookmark")):
                    QMessageBox.information(self.window, "保留來源", "含其他來源，請到「全部群組」管理。")
                    return False
                if QMessageBox.question(self.window, "取消追蹤", f"從預設名單移除 {code} 和名單內的註記？",
                                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                        QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                    return False
                self.watchlist.remove_stock(stock_code=code)
            if any(r["stock_code"] == code for r in self.watchlist.get_stocks()) == add:
                if hasattr(self.window,"_on_realtime_watchlist_changed"):
                    self.window._on_realtime_watchlist_changed("")
                    self.window.realtime_market_view.refresh_from_external()
                self.invalidate()
                return True
        except Exception:
            LOG.exception("Watchlist write failed")
        QMessageBox.warning(self.window, "自選追蹤", "名單變更未確認，請重新讀取。")
        return False

    def invalidate(self, *_: Any) -> None:
        if not self.closed:
            self.debounce.start(180)

    def submit(self, key: str, task: Callable[[], Row]) -> None:
        if not self.closed and key not in self.pending:
            self.pending.add(key)
            QThreadPool.globalInstance().start(_Read(self, key, task))

    def refresh(self) -> None:
        if self.closed:
            return
        self.epoch += 1
        self.pending.clear()
        path, service = self.path, self.watchlist

        def read() -> Row:
            data = snapshot(path)
            try:
                data["watch"] = list(dict.fromkeys(r["stock_code"] for r in service.get_stocks()))
            except Exception:
                data.update(watch=[], watch_error=True)
            return data
        self.submit("", read)

    def request(self, code: str) -> None:
        if "" in self.pending:
            return
        if code in self.cache:
            self.cache.move_to_end(code)
        elif code in self.stocks:
            path, day = self.path, self.market["day"]
            self.submit(code, lambda: snapshot(path, code, day))

    def branches(self, code: str) -> None:
        if "" in self.pending or code not in self.stocks or "branch:"+code in self.cache:
            return
        cutoff = datetime.strptime(self.market["day"], "%Y%m%d").date()
        service = self.branch

        def task() -> Row:
            detail = service.load_stock_branch_detail(code, "week", cutoff)
            if detail.stock_code != code or detail.as_of_date > cutoff:
                raise ValueError("Mismatched branch scope")
            rows = sorted((r for r in detail.rows if r.lots_available and not r.has_estimated_lots
                           and r.total_net_qty is not None), key=lambda r: abs(r.total_net_qty), reverse=True)
            return dict(day=str(detail.as_of_date), quality=detail.quality,
                        warnings=list(detail.warnings),
                        rows=[(r.branch_display_name, r.total_net_qty if r.lots_available and not r.has_estimated_lots else None) for r in rows[:4]])
        self.submit("branch:"+code, task)

    @Slot(int, str, object)
    def accept(self, epoch: int, key: str, data: Row) -> None:
        if self.closed or epoch != self.epoch:
            return
        self.pending.discard(key)
        if not key:
            self.market = data
            self.cache.clear()
            self.stocks = {s["id"]: s for s in data.get("stocks", [])}
        else:
            self.cache[key] = data
            if len(self.cache) > 96:
                self.cache.popitem(last=False)
        self.changed.emit(key)

    def close(self) -> None:
        self.closed = True
        self.epoch += 1
        self.debounce.stop()


class Trend(QWidget):
    """Bounded native line/candle rendering, shared by market and stock previews."""
    def __init__(self, compact: bool = False):
        super().__init__()
        self.compact = compact
        self.rows: list[Row] = []
        self.candles = False
        self.candles_required = False
        self.setMinimumHeight(86 if compact else 170)
        self.setMaximumHeight(105 if compact else 265)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.setAccessibleName("日線走勢")

    def plot(self, rows: list[Row], candles: bool = False, *, require_candles: bool = False) -> None:
        self.rows = rows
        self.candles_required = require_candles
        self.candles = candles and all(r.get("h") and r.get("l") and r.get("o") for r in rows)
        self.update()

    def mouseMoveEvent(self, event: Any) -> None:
        if self.rows:
            i = min(len(self.rows)-1, max(0, int(event.position().x()/max(1,self.width()-76)*len(self.rows))))
            r = self.rows[i]
            text = f"{r['d']}　收 {fmt(r['c'])}"
            if r.get("o"):
                text += f"\n開 {fmt(r['o'])}　高 {fmt(r['h'])}　低 {fmt(r['l'])}"
                if r.get("vol") is not None:
                    text += f"\n成交 {fmt(r['vol'], 1)} 張"
            QToolTip.showText(event.globalPosition().toPoint(), text, self)

    def paintEvent(self, event: Any) -> None:
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QColor(T.text_muted))
            rows = self.rows
            if len(rows) < 2:
                p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "可用日線不足")
                return
            if self.candles_required and not self.candles:
                p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "開高低資料不足，無法繪製 K 線")
                return
            candle = self.candles
            lo = min(r["l" if candle else "c"] for r in rows)
            hi = max(r["h" if candle else "c"] for r in rows)
            width = max(2, self.width()-76)
            height = max(2, self.height()-38)
            dx = width/len(rows)
            def y(value: float) -> float:
                return 10+height*(hi-value)/(hi-lo or 1)
            for j in range(3 if self.compact else 5):
                frac = j/(2 if self.compact else 4)
                py = int(10+height*frac)
                p.setPen(QColor(T.border_subtle))
                p.drawLine(0, py, width, py)
                p.setPen(QColor(T.text_muted))
                p.drawText(width+6, py+5, fmt(hi-(hi-lo)*frac, 0 if hi>10000 else 2))
            p.drawText(2,self.height()-3, rows[0]["d"])
            p.drawText(max(0,width-46),self.height()-3,rows[-1]["d"])
            path = QPainterPath()
            for i,r in enumerate(rows):
                x = dx*(i+0.5)
                if candle:
                    c = QColor(tint(r["c"]-r["o"]))
                    p.setPen(c)
                    p.drawLine(QPointF(x,y(r["h"])),QPointF(x,y(r["l"])))
                    p.fillRect(QRectF(x-dx*.32,min(y(r["o"]),y(r["c"])),dx*.64,
                                      max(1,abs(y(r["o"])-y(r["c"])))),c)
                elif i:
                    path.lineTo(x,y(r["c"]))
                else:
                    path.moveTo(x,y(r["c"]))
            if not candle:
                p.setPen(QPen(QColor(T.accent),2))
                p.drawPath(path)
                path.lineTo(width-dx/2,height+10)
                path.lineTo(dx/2,height+10)
                gradient = QLinearGradient(0,0,0,height)
                fill = QColor(T.accent)
                fill.setAlpha(75)
                gradient.setColorAt(0, fill)
                fill.setAlpha(3)
                gradient.setColorAt(1, fill)
                p.fillPath(path,gradient)


class StockPreview(QWidget):
    """Selection is read-only. Only explicit user actions save notes or change tracking."""
    researchRequested = Signal(str)

    def __init__(self, config: Any = None, parent: QWidget | None = None, *, full: bool = False,
                 sector_data: ResearchData | None = None, compact: bool = False):
        super().__init__(parent)
        self.setObjectName("stockCurrentPreview")
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.full = full
        self.code = ""
        self.data: ResearchData | None = None
        self.sector_member = sector_data is not None
        self.closed = False
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.update_content)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        self.card, box = panel()
        layout.addWidget(self.card)
        self.compact = compact
        if compact:
            box.setContentsMargins(10, 5, 10, 5)
            box.setSpacing(4)
            strip = QHBoxLayout()
            self.brief = label()
            self.brief.setStyleSheet(f"color:{T.text_primary};font-weight:600;")
            strip.addWidget(self.brief, 1)
            self.expand_metrics = QPushButton("同業與籌碼 ▾")
            self.expand_metrics.setCheckable(True)
            strip.addWidget(self.expand_metrics)
            box.addLayout(strip)
            self.expanded_content = QWidget()
            box.addWidget(self.expanded_content)
            box = QVBoxLayout(self.expanded_content)
            box.setContentsMargins(0, 4, 0, 2)
            box.setSpacing(6)
            self.expanded_content.hide()
            self.expand_metrics.toggled.connect(self.expanded_content.setVisible)
            self.expand_metrics.toggled.connect(
                lambda opened: self.expand_metrics.setText("收合明細 ▴" if opened else "同業與籌碼 ▾")
            )
        head = QHBoxLayout()
        self.title = label("選擇股票查看最新行情", True)
        if compact:
            self.title.hide()
        head.addWidget(self.title,1)
        self.open = button("個股研究", lambda: self.researchRequested.emit(self.code))
        head.addWidget(self.open)
        box.addLayout(head)
        self.subtitle = label()
        box.addWidget(self.subtitle)
        self.plot = Trend(not full)
        self.period = QComboBox()
        self.period.addItems(["5 日","1 個月","3 個月","6 個月","1 年"])
        self.period.setCurrentIndex(2 if full else 1)
        self.period.currentIndexChanged.connect(self.replot)
        self.candles = button("K 線",self.replot)
        self.candles.setCheckable(True)
        self.candles.setChecked(full)
        self.price_card = QWidget()
        price = QVBoxLayout(self.price_card)
        price.setContentsMargins(0,0,0,0)
        if full:
            controls = QHBoxLayout()
            controls.addWidget(label("最新日線 · 滑過圖表查價"),1)
            controls.addWidget(self.candles)
            controls.addWidget(self.period)
            price.addLayout(controls)
        price.addWidget(self.plot)
        self.stats = label()
        self.stats.setToolTip("近五日為五個交易日的漲跌幅。量比為當日成交量除以前五日平均量。\n同業差為個股當日漲跌幅減去產業內有報價股票的等權平均。")
        self.revenue = label()
        self.flow = label()
        self.branch = label()
        self.details = QWidget()
        summary = QVBoxLayout(self.details)
        summary.setContentsMargins(0,0,0,0)
        self.metrics = QGridLayout()
        self.metrics.setHorizontalSpacing(12)
        self.metrics.setVerticalSpacing(6)
        summary.addLayout(self.metrics)
        self.wide_metrics = False
        for i,field in enumerate((self.stats,self.revenue,self.flow,self.branch)):
            field.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.metrics.addWidget(field,i,0)
        if full:
            grid = QHBoxLayout()
            grid.setSpacing(16)
            grid.addWidget(self.price_card,3)
            grid.addWidget(self.details,2)
            box.addLayout(grid)
        else:
            box.addWidget(self.price_card)
            box.addWidget(self.details)
        self.actions = QHBoxLayout()
        self.broker = button("分點明細", self.open_branch)
        self.follow = button("加入自選",self.toggle_follow)
        self.note = button("快速筆記", self.edit_note)
        self.notes = label()
        self.history = button("營收與法人歷史",self.show_history)
        self.chart_toggle = button("對照最新日線", self.replot)
        self.chart_toggle.setCheckable(True)
        self.chart_toggle.hide()
        if full:
            self.actions.addWidget(self.chart_toggle)
            self.actions.addWidget(self.history)
            self.actions.addWidget(self.broker)
            self.actions.addWidget(self.follow)
            self.actions.addWidget(self.note)
            self.actions.addStretch()
            box.addLayout(self.actions)
            box.addWidget(self.notes)
        else:
            self.history.hide()
            self.broker.hide()
            self.note.hide()
            self.follow.hide()
            self.notes.hide()
        self.reset()
        if sector_data is not None:
            self.data = sector_data
            sector_data.changed.connect(self.updated)

    def reset(self) -> None:
        self.title.setText(f"{self.code} · 載入目前行情…" if self.code else "選擇股票查看目前行情")
        if self.compact:
            self.brief.setText(self.title.text())
            self.brief.setToolTip("")
        self.subtitle.clear()
        self.notes.clear()
        self.notes.hide()
        self.price_card.hide()
        self.chart_toggle.hide()
        self.chart_toggle.setChecked(False)
        self.details.hide()
        self.open.hide()
        self.history.setEnabled(False)
        self.broker.setEnabled(False)
        self.note.setEnabled(False)
        self.follow.setEnabled(False)
        self.branch.setToolTip("")
        for item in (self.stats,self.revenue,self.flow,self.branch):
            item.clear()
        self.plot.plot([])

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        self.bind()
        self.update_content()

    def bind(self) -> None:
        if self.data is None and not self.closed:
            self.data = getattr(self.window(),"research_data",None)
            if self.data is not None:
                self.data.changed.connect(self.updated)

    def begin_shutdown(self) -> None:
        self.timer.stop()
        self.closed = True
        if self.data:
            self.data.changed.disconnect(self.updated)
            self.data = None

    def set_stock(self, code: str) -> None:
        clean = str(code or "").strip().upper()
        if clean == self.code or self.closed:
            return
        self.code = clean
        self.timer.stop()
        self.reset()
        if clean and self.isVisible():
            self.bind()
            if self.data and clean in self.data.cache:
                self.update_content()
            else:
                self.timer.start(45)

    def updated(self, key: str) -> None:
        if not key:
            # Hidden previews may outlive their market snapshot across route switches.
            self.reset()
        if self.isVisible() and key in ("", self.code, "branch:"+self.code):
            self.update_content()

    def update_content(self) -> None:
        data = self.data
        if not self.code or self.closed or not self.isVisible():
            return
        if not data:
            self.title.setText(f"{self.code} · 本機行情預覽未啟用")
            if self.compact:
                self.brief.setText(self.title.text())
            return
        row = data.stocks.get(self.code)
        if not row:
            self.reset()
            self.title.setText(f"{self.code} · " + ("尚無當日行情" if data.market else "等待本機行情"))
            if self.compact:
                self.brief.setText(self.title.text())
            return
        day = data.market["day"]
        separator = "     " if self.full else "\n"
        self.title.setText(f"{row['name']}  {self.code}{separator}{fmt(row['p'])}   {pct(row['ch'])}")
        stamp = f"{day[:4]}-{day[4:6]}-{day[6:]}" if len(day) == 8 else day
        self.subtitle.setText(f"現況 {stamp} 收盤 · {row['sector']} · 成交 {fmt(row['v'],0)} 張")
        self.open.setVisible(not self.full and self.isSignalConnected(self.metaObject().method(
            self.metaObject().indexOfSignal("researchRequested(QString)"))))
        self.details.show()
        industry = dict(data.market.get("sectors",[])).get(row["sector"])
        compare = (row["ch"]-industry if row["ch"] is not None and industry is not None else None)
        if self.compact:
            self.brief.setText(
                f"{stamp} 收盤　近五日 {pct(row['w'])}　量比 {fmt(row['ratio'])}"
                f"　當日較產業 {fmt(compare, 2, True, ' 個百分點')}"
            )
            self.brief.setToolTip("本機最新日線，可能與報告日期不同。展開可查看營收、法人、分點及資料限制。")
        self.stats.setText("近五日  " + pct(row["w"]) + "    量比  " + fmt(row["ratio"]) +
                           "\n產業平均  " + pct(industry) + ("    " if self.full else "\n") +
                           "同業差  " + fmt(compare,2,True," 個百分點"))
        if self.compact:
            self.subtitle.setText(f"{row['sector']} · 成交 {fmt(row['v'],0)} 張")
            self.stats.setText(f"當日漲跌　個股 {pct(row['ch'])}　產業平均 {pct(industry)}")
        data.request(self.code)
        detail = data.cache.get(self.code,{})
        self.revenue.setText(f"{detail.get('month','月')} 營收年增  {pct(detail.get('rev'))}" if detail else "讀取營收與法人…")
        if detail.get("error"):
            self.revenue.setText("個股資料讀取失敗，請重新整理行情")
        self.flow.setToolTip("")
        if not detail:
            self.flow.setText("讀取法人資料…")
        elif detail.get("error"):
            self.flow.setText("法人資料讀取失敗")
        elif detail.get("flows") or detail.get("flowDay"):
            avail_raw = detail.get("flowAvailableDate")
            avail_text = str(avail_raw).strip() if avail_raw is not None else ""
            avail_note = (
                f"可得日 {avail_text}"
                if avail_text
                else "未提供 available_date，不宣稱歷史 PIT 可用"
            )
            q_note = quality_label(detail.get("quality"))
            if detail.get("flowSource") == "candidate":
                q_note = f"候選來源 · {q_note}"
            self.flow.setText(
                f"{detail.get('flowDay', '—')} 外資  {fmt(detail.get('flow'), 1, True, ' 張')} · {q_note}（{avail_note}）"
            )
            if self.compact:
                self.flow.setToolTip(self.flow.text())
                timing = f"可得日 {avail_text}" if avail_text else "缺公布日，無法確認當時是否已知"
                self.flow.setText(
                    f"外資淨買賣 {fmt(detail.get('flow'), 1, True, ' 張')} · {detail.get('flowDay') or '—'}"
                    f"\n{q_note} · {timing}"
                )
        else:
            self.flow.setText("截止日以前沒有可核對的法人資料")
        if detail.get("bars"):
            self.replot()
        if self.full or self.sector_member:
            self.history.setEnabled(bool(detail.get("months") or detail.get("flows")))
        if self.full:
            self.broker.setEnabled(True)
            self.note.setEnabled(True)
            self.follow.setEnabled(not data.market.get("watch_error"))
            self.follow.setText("取消預設追蹤" if self.code in data.market.get("watch",[]) else "加入預設自選")
            self.show_note()
        if self.full or self.sector_member:
            data.branches(self.code)
            info = data.cache.get("branch:"+self.code)
            self.branch.setToolTip("")
            if not info:
                self.branch.setText("讀取近一週分點…")
            elif not info.get("rows"):
                self.branch.setText("近一週分點讀取失敗" if info.get("error") else "近一週沒有可用分點資料")
            else:
                pairs = "　".join(f"{name} {fmt(v,0,True)}" for name,v in info["rows"][:2])
                self.branch.setText(f"{info['day']} 週分點淨額（張）· {quality_label(info['quality'])}\n{pairs}")
                self.branch.setToolTip("\n".join(info["warnings"]))

    def replot(self, *_: Any) -> None:
        if self.data:
            bars = self.data.cache.get(self.code,{}).get("bars",[])
            workspace = getattr(self.data.window, "stock_research_workspace", None)
            report = getattr(workspace, "report_view", None)
            chart = getattr(report, "overview_chart", None)
            has_report_chart = (self.full and getattr(report, "current_lens", None) is self
                                and chart is not None and not chart.isHidden())
            self.chart_toggle.setVisible(bool(bars) and has_report_chart)
            show_price = bool(bars) and (not has_report_chart or self.chart_toggle.isChecked())
            self.price_card.setVisible(show_price)
            wide = has_report_chart and not show_price
            if self.wide_metrics != wide:
                self.wide_metrics = wide
                for i, field in enumerate((self.stats, self.branch, self.revenue, self.flow)):
                    self.metrics.removeWidget(field)
                    if wide:
                        self.metrics.addWidget(field, i // 2, i % 2)
                    else:
                        self.metrics.addWidget(field, (0, 3, 1, 2)[i], 0)
                self.metrics.setColumnStretch(0, 1)
                self.metrics.setColumnStretch(1, int(wide))
            if has_report_chart:
                self.title.setText("同業比較與籌碼動向" if wide else "最新日線與同業比較")
            self.plot.plot(bars[-(5,21,63,126,250)[self.period.currentIndex()]:],self.candles.isChecked())

    def open_branch(self) -> None:
        if self.data and self.code in self.data.stocks:
            raw_day = str(self.data.market.get("day") or "").strip()
            day_iso = ""
            if len(raw_day) == 8 and raw_day.isdigit():
                day_iso = datetime.strptime(raw_day, "%Y%m%d").date().isoformat()
            elif raw_day:
                day_iso = raw_day
            self.data.window.open_branch_research(self.code, day_iso or None)

    def toggle_follow(self) -> None:
        if self.data and self.code in self.data.stocks:
            if self.data.track(self.code,self.code not in self.data.market.get("watch",[])):
                self.follow.setEnabled(False)

    def show_note(self) -> None:
        if self.data and self.code:
            text = str(self.data.settings.value(self.code,"",str))
            self.notes.setText(text)
            self.notes.setVisible(bool(text))
            self.note.setText("編輯快速筆記" if text else "快速筆記")

    def edit_note(self) -> None:
        if not self.data or not self.code:
            return
        code, settings = self.code, self.data.settings
        dialog = QDialog(self)
        dialog.setWindowTitle(f"{code} · 本機快速筆記")
        box = QVBoxLayout(dialog)
        box.addWidget(label("限 500 字。快速筆記與保存研究判斷分開。"))
        edit = QPlainTextEdit(str(settings.value(code,"",str)))
        box.addWidget(edit)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        from ui_qt.utils.date_format import localize_button_box
        localize_button_box(buttons)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        edit.textChanged.connect(lambda: buttons.button(QDialogButtonBox.StandardButton.Save).setEnabled(len(edit.toPlainText())<=500))
        box.addWidget(buttons)
        if dialog.exec():
            if not self.data.save(code,edit.toPlainText()):
                QMessageBox.warning(self,"快速筆記","筆記儲存失敗，請確認本機權限。")
            self.show_note()
        dialog.deleteLater()

    def show_history(self) -> None:
        if not self.data or self.code not in self.data.cache:
            return
        item = self.data.cache[self.code]
        dialog = QDialog(self)
        dialog.setWindowTitle(f"{self.code} · 最新可用資料")
        layout = QVBoxLayout(dialog)
        layout.addWidget(label("本機現況，依各資料日期列示。受限資料可能缺少發布時間，不作歷史決策依據。"))
        layout.addWidget(label("近 12 期營收（千元）　當月／去年同期／年增率",True))
        rows = QListWidget()
        for d,a,b,c in item.get("months",[]):
            rows.addItem(f"{d}　{fmt(a,0)}　／　{fmt(b,0)}　／　{pct(c)}")
        if not rows.count():
            rows.addItem("截止日以前沒有可核對的營收")
        layout.addWidget(rows)
        flow_source = "候選來源" if item.get("flowSource") == "candidate" else "正式來源"
        layout.addWidget(label(f"近 10 筆法人淨額（張）　外資／投信／自營商／品質／可得日 · {flow_source}", True))
        flows = QListWidget()
        avail_dates = item.get("flowAvailableDates") or []
        for idx, (d, a, b, c, q) in enumerate(item.get("flows", [])):
            avail_raw = avail_dates[idx] if idx < len(avail_dates) else None
            avail_text = str(avail_raw).strip() if avail_raw is not None else ""
            avail_note = (
                f"可得日 {avail_text}"
                if avail_text
                else "未提供 available_date，不宣稱歷史 PIT 可用"
            )
            flows.addItem(
                f"{d}　{fmt(a, 1, True)}　／　{fmt(b, 1, True)}　／　{fmt(c, 1, True)}　／　{quality_label(q)}　／　{avail_note}"
            )
        if not flows.count():
            flows.addItem("截止日以前沒有可核對的法人資料")
        layout.addWidget(flows)
        dialog.resize(640,610)
        dialog.exec()
        dialog.deleteLater()


class MarketOverview(QWidget):
    def __init__(self, data: ResearchData):
        super().__init__()
        self.data = data
        self.index = 0
        self.reverse = False
        self.member_state: dict[str, tuple[str, str, int]] = {}
        self.setObjectName("marketPulse")
        self.setMinimumWidth(0)
        body = QVBoxLayout(self)
        body.setContentsMargins(0,0,0,6)
        body.setSpacing(10)
        row = QHBoxLayout()
        self.summary = label("正在讀取市場資料…")
        row.addWidget(self.summary,1)
        row.addWidget(button("搜尋股票",data.window.product_shell._show_global_search))
        row.addWidget(button("更新畫面",data.refresh))
        body.addLayout(row)
        self.cards = []
        quotes = QHBoxLayout()
        for i in range(4):
            item = button("",lambda i=i: self.select(i))
            item.setMinimumHeight(78)
            item.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
            quotes.addWidget(item,1)
            item.hide()
            self.cards.append(item)
        body.addLayout(quotes)
        left, chart = panel()
        right, sectors = panel()
        self.chart_title = label("市場走勢",True)
        self.period = QComboBox()
        self.period.addItems(["當日","五日","近月","三月","六月","一年"])
        self.period.currentIndexChanged.connect(lambda: self.select(self.index))
        head = QHBoxLayout()
        head.addWidget(self.chart_title,1)
        head.addWidget(self.period)
        chart.addLayout(head)
        self.chart_quote = label()
        chart.addWidget(self.chart_quote)
        self.plot = TaiexHistoryChart()
        self.plot.visible_limit = 250
        self.plot.barHovered.connect(self._daily_hover)
        chart.addWidget(self.plot,1)
        self.minutes = MinutePlot()
        self.minutes.hide()
        chart.addWidget(self.minutes,1)
        self.feed = getattr(getattr(data.window, "realtime_market_view", None), "market_service", None)
        self._owned = ""
        self._requested = {}
        self._deadline = 0.0
        self._next_request = 0.0
        self._minute_cache = {}
        self._daily_cache = {}
        self._switch = QTimer(self)
        self._switch.setSingleShot(True)
        self._switch.setInterval(120)
        self._switch.timeout.connect(self._poll)
        self._revision = None
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._poll)
        self.breadth = label()
        chart.addWidget(self.breadth)
        head = QHBoxLayout()
        head.addWidget(label("產業強弱",True),1)
        self.all_sectors = QPushButton("全部產業")
        self.sector_menu = QMenu(self.all_sectors)
        self.all_sectors.setMenu(self.sector_menu)
        self.sector_menu.triggered.connect(self._sector_chosen)
        head.addWidget(self.all_sectors)
        self.order = button("強到弱",self.toggle)
        head.addWidget(self.order)
        sectors.addLayout(head)
        self.sectors: list[QPushButton] = []
        for i in range(5):
            pick = button("",lambda i=i: self.members(i))
            pick.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
            sectors.addWidget(pick)
            self.sectors.append(pick)
        sectors.addWidget(button("查看題材與產業鏈  →",lambda: data.window.product_shell.activate_route("themes")))
        pair = QHBoxLayout()
        pair.setSpacing(12)
        pair.addWidget(left,4)
        pair.addWidget(right,2)
        body.addLayout(pair)
        self.activity, box = panel()
        grid = QGridLayout()
        grid.addWidget(label("自選異動",True),0,0)
        grid.addWidget(label("量能異動",True),0,1)
        grid.addWidget(label("法人動向",True),0,2)
        grid.addWidget(label("分點研究",True),0,3)
        self.signals: list[QPushButton] = []
        for i in range(4):
            btn = button("等待資料",lambda i=i:self.open_signal(i))
            btn.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
            btn.setMinimumHeight(55)
            grid.addWidget(btn,1,i)
            self.signals.append(btn)
            grid.setColumnStretch(i,1)
        box.addLayout(grid)
        self.scope = label("產業採目前分類等權平均。個股漲跌未還原除權息。")
        box.addWidget(self.scope)
        body.addWidget(self.activity)
        self.targets: list[str] = [""]*4
        self.current_sectors: list[tuple[str,float]] = []
        data.changed.connect(self.updated)
        self.updated("")

    def select(self, index: int) -> None:
        rows = self.data.market.get("indices",[])
        self.index = index if index<len(rows) else 0
        for i,item in enumerate(self.cards):
            item.setVisible(i<len(rows))
            if i>=len(rows):
                continue
            r = rows[i]
            item.setText(f"{r['name']}     {fmt(r['p'])}\n{fmt(r['p']-r['prev'],2,True)}     {pct(r['ch'])}")
            self._style_card(item, r["ch"])
        current = rows[self.index] if rows else {}
        self.current = current
        self.symbol = "IX0001" if current.get("id") == "TAIEX" else current.get("id", "")
        self._revision = None
        days = self._minute_cache.get(self.symbol)
        if days and self.period.currentIndex() < 2:
            self._display_minutes(days[-1:] if self.period.currentIndex()==0 else days, False)
        else:
            self._daily()
        if self.isVisible():
            self._switch.start()

    def _style_card(self, item, change):
        selected = item is self.cards[self.index]
        edge = T.accent if selected else T.border
        bg = T.table_selected if selected else T.surface_1
        style = (f"QPushButton {{background:{bg}; border:1px solid {edge}; border-radius:12px; "
                 f"font-size:11pt; font-weight:700; color:{tint(change)};}} "
                 f"QPushButton:hover {{border-color:{T.accent};}}")
        if item.styleSheet() != style:
            item.setStyleSheet(style)

    def _prepare_daily(self):
        bars = []
        for row in self.current.get("bars", []):
            prices = [Decimal(str(row[k])) if row.get(k) else None for k in ("o","h","l","c")]
            volume = row.get("raw_volume")
            bars.append(TaiexHistoryBarDTO(datetime.strptime(row["day"], "%Y%m%d").date(),
                                         *prices, int(volume) if volume is not None else None))
        return bars, _compute_moving_average_series(bars,20), _compute_moving_average_series(bars,60)

    def _daily(self):
        self.minutes.hide()
        self.plot.show()
        period = self.period.currentIndex()
        name = self.current.get("name","市場")
        self.chart_title.setText(name + (" · 分時未取得，顯示日 K" if period < 2 else " · 日 K"))
        self.plot.setAccessibleName(name + "日線")
        if self.symbol not in self._daily_cache:
            self._daily_cache[self.symbol] = self._prepare_daily()
        bars, fast, slow = self._daily_cache[self.symbol]
        count = (120,120,21,63,126,250)[period]
        self.plot.set_bars(bars[-count:], ma20=fast[-count:], ma60=slow[-count:])
        self._daily_hover(-1)

    @Slot(int)
    def _daily_hover(self, index: int) -> None:
        # 分時圖有自己的報價摘要；日 K 隱藏時不可覆寫分時數值。
        if self.plot.isHidden():
            return
        values = self.plot.bar_values(index)
        if values is None:
            self.chart_quote.clear()
            return
        bar, ma20, ma60 = values
        def price(value: Decimal | None) -> str:
            return format_chart_price(value, grouped=True)
        self.chart_quote.setText(
            f"{bar.trade_date}　開 {price(bar.open)}　高 {price(bar.high)}　低 {price(bar.low)}　收 {price(bar.close)}"
            f"\nMA20 {price(ma20)}　　 MA60 {price(ma60)}")

    def showEvent(self, event):
        super().showEvent(event)
        self._timer.start()
        QTimer.singleShot(0, self._poll)

    def hideEvent(self, event):
        self._switch.stop()
        self._timer.stop()
        self._release()
        super().hideEvent(event)

    def _release(self):
        if self._owned and self.feed.snapshot().focus == self._owned:
            self.feed.set_symbols([])
        self._owned = ""

    def _poll(self):
        if not self.feed:
            self.feed = getattr(getattr(self.data.window, "realtime_market_view", None), "market_service", None)
        if not self.isVisible() or self.data.closed or not self.feed:
            return
        symbol = self.symbol
        if not symbol or self.period.currentIndex() >= 2:
            self._release()
            return
        now = datetime.now(TAIPEI)
        trading = now.weekday() < 5 and 900 <= now.hour*100+now.minute <= 1330
        key = "minutes:" + symbol
        history = self.data.cache.get(key, {}).get("minutes", ())
        state = self.feed.snapshot()
        symbols = ["IX0001","0050","0052","0055"]
        due = [s for s in dict.fromkeys([symbol, *symbols]) if time.monotonic() >= self._requested.get(s,0)]
        busy = any(k.startswith("minutes:") for k in self.data.pending)
        if state.focus != symbol or self._owned != symbol:
            if trading or due:
                self.feed.set_symbols(symbols, symbol)
                self._owned = symbol
                self._deadline = time.monotonic() + 25
                state = self.feed.snapshot()
        if (state.focus == symbol and state.status == "connected" and due and not busy
                and time.monotonic() >= self._next_request):
            self._next_request = time.monotonic() + 1
            target = due[0]
            self._requested[target] = time.monotonic() + 1800
            self.data.submit("minutes:" + target, lambda: self.feed.overview_history(target))
        for button, row in zip(self.cards, self.data.market.get("indices", [])):
            quote = state.quotes.get("IX0001" if row["id"] == "TAIEX" else row["id"])
            if (trading and state.status == "connected" and quote and not quote.is_trial
                    and quote.market_date == now.date().isoformat() and quote.last_price is not None):
                button.setText(f"{row['name']}   {fmt(quote.last_price)}\n{pct(quote.change_percent)} · 富邦 {quote.received_at:%H:%M}")
                self._style_card(button, quote.change_percent)
        live = state.candles if state.focus == symbol else ()
        revision = (symbol, state.candle_revision, id(history), trading, state.status)
        if revision != self._revision:
            self._revision = revision
            cached = tuple(bar for _,rows in self._minute_cache.get(symbol, ()) for _,bar in rows)
            days = sessions(history, cached + live, now, 5)
            self._minute_cache[symbol] = days
            if days:
                self._display_minutes(days[-1:] if self.period.currentIndex()==0 else days, trading and state.status=="connected")
        if not trading and self._owned and not busy and not due:
            self._release()
        elif not trading and self._owned and state.status != "connected" and time.monotonic() >= self._deadline:
            for pending_symbol in due:
                self._requested[pending_symbol] = time.monotonic() + 60
            self._release()

    def _display_minutes(self, days, connected):
        first = days[0][0]
        day, rows = days[-1]
        reference = next((r["c"] for r in reversed(self.current["bars"])
                          if r["day"] < first.strftime("%Y%m%d")), None)
        last = rows[-1][1]
        stamp = datetime.fromtimestamp(last.time, TAIPEI)
        self.plot.hide()
        self.minutes.show()
        self.minutes.display(days, reference, self.symbol=="IX0001")
        status = "盤中" if connected and 0 <= (datetime.now(TAIPEI)-stamp).total_seconds() < 180 else "最近紀錄"
        self.chart_title.setText(f"{self.current['name']} · 富邦{status} · {len(days)} 日")
        values = [bar for _,items in days for _,bar in items]
        change = pct((float(last.close)/reference-1)*100) if reference else "—"
        if len(days)==1:
            self.cards[self.index].setText(f"{self.current['name']}   {fmt(last.close)}\n{change} · {stamp:%m/%d %H:%M}")
            self._style_card(self.cards[self.index], float(last.close)-reference if reference else None)
        self.chart_quote.setText(
            f"{stamp:%Y-%m-%d %H:%M}　{fmt(last.close)}　{change}\n"
            f"前收 {fmt(reference)}　區間高 {fmt(max(b.high for b in values))}　低 {fmt(min(b.low for b in values))}")

    def toggle(self) -> None:
        self.reverse = not self.reverse
        self.order.setText("弱到強" if self.reverse else "強到弱")
        self.render_sectors()

    def render_sectors(self) -> None:
        groups = self.data.market.get("sectors",[])
        self.current_sectors = groups[::-1] if self.reverse else groups
        self.sector_menu.clear()
        self.all_sectors.setEnabled(bool(groups))
        for name, value in self.current_sectors:
            action = self.sector_menu.addAction(f"{name}\t{pct(value)}")
            action.setData(name)
        for i,item in enumerate(self.sectors):
            item.setVisible(i<len(groups))
            if i>=len(groups):
                continue
            name,value = self.current_sectors[i]
            edge = min(.99, max(.005, abs(value)/max(.01,abs(groups[0][1]),abs(groups[-1][1]))))
            color = "#38252f" if value>0 else "#10372f"
            item.setText(f"{name}     {pct(value)}")
            item.setToolTip("當日有報價成分股等權平均，點選查看成員")
            item.setStyleSheet(f"QPushButton {{text-align:left; padding:5px 10px; border-radius:6px; border:1px solid transparent; color:{tint(value)}; background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {color},stop:{edge:.4f} {color},stop:{edge+.001:.4f} {T.surface_1},stop:1 {T.surface_1});}} QPushButton:hover {{border-color:{T.accent};}}")

    def _sector_chosen(self, action: Any) -> None:
        for index, (name, _) in enumerate(self.current_sectors):
            if name == action.data():
                self.members(index)
                return

    def members(self, index: int) -> None:
        sector, average = self.current_sectors[index]
        source = self.data.market
        day = datetime.strptime(source["day"], "%Y%m%d").date().isoformat()
        dialog = QDialog(self)
        dialog.setObjectName("sectorMembers")
        dialog.setStyleSheet(f"QDialog#sectorMembers {{ background: {T.surface_1}; }}")
        dialog.setWindowTitle(f"{sector} · {day} 收盤")
        box = QVBoxLayout(dialog)
        box.addWidget(label(f"{sector}    產業平均 {pct(average)}    ·    {day} 收盤", True))
        body = QHBoxLayout()
        box.addLayout(body, 1)
        left = QVBoxLayout()
        body.addLayout(left, 5)
        edit = QLineEdit()
        edit.setPlaceholderText("搜尋代號或名稱")
        edit.setClearButtonEnabled(True)
        left.addWidget(edit)
        count = label()
        left.addWidget(count)
        members = QTreeWidget()
        members.setRootIsDecorated(False)
        members.setUniformRowHeights(True)
        members.setHeaderLabels(["代號", "名稱", "當日漲跌", "近五日"])
        members.header().setStretchLastSection(False)
        members.header().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        members.setColumnWidth(0, 85)
        for column in (2, 3):
            members.setColumnWidth(column, 102)
            members.headerItem().setTextAlignment(column, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        members.setStyleSheet(f"""
            QTreeWidget {{ background: #0b121d; color: {T.text_primary}; border: 1px solid {T.border}; }}
            QTreeWidget::item {{ height: 28px; padding: 0 6px; }}
            QTreeWidget::item:selected {{ background: {T.table_selected}; }}
        """)
        members.setAccessibleName("產業成員，依當日漲跌幅排序")
        left.addWidget(members)
        preview = StockPreview(parent=dialog, sector_data=self.data)
        body.addWidget(preview, 4)
        actions = QHBoxLayout()
        box.addLayout(actions)
        help_text = label("用 ↑ ↓ 切換個股，按 Enter 開啟研究")
        actions.addWidget(help_text, 1)
        actions.addWidget(preview.history)
        preview.history.show()
        branch = button("分點明細", lambda: dialog.done(2))
        research = button("開啟個股研究", dialog.accept)
        actions.addWidget(branch)
        actions.addWidget(research)
        research.setDefault(True)
        stocks = [r for r in self.data.stocks.values() if r["sector"]==sector]
        for r in sorted(stocks,key=lambda r: r["ch"] if r["ch"] is not None else -999,reverse=True):
            item = QTreeWidgetItem(members, [r["id"], r["name"], pct(r["ch"]), pct(r["w"])])
            item.setToolTip(1, r["name"])
            item.setData(0, Qt.ItemDataRole.UserRole, f"{r['id']} {r['name']}".casefold())
            for column, value in ((2, r["ch"]), (3, r["w"])):
                item.setTextAlignment(column, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                item.setForeground(column, QColor(tint(value)))

        def select_member() -> None:
            selected = members.currentItem()
            code = selected.text(0) if selected and not selected.isHidden() else ""
            branch.setEnabled(bool(code))
            research.setEnabled(bool(code))
            preview.set_stock(code)
            if not code:
                preview.title.setText("沒有符合的成員，請更換代號或清除搜尋")

        def filter_rows(text: str) -> None:
            needle = text.strip().casefold()
            matches = []
            for n in range(members.topLevelItemCount()):
                item = members.topLevelItem(n)
                item.setHidden(needle not in item.data(0, Qt.ItemDataRole.UserRole))
                if not item.isHidden():
                    matches.append(item)
            count.setText(f"顯示 {len(matches)} / {len(stocks)} 檔　·　依當日漲跌幅由高到低")
            if matches:
                if members.currentItem() not in matches:
                    members.setCurrentItem(matches[0])
                members.scrollToItem(members.currentItem())
            select_member()

        members.currentItemChanged.connect(select_member)
        query, previous, scroll = self.member_state.get(sector, ("", "", 0))
        edit.setText(query)
        filter_rows(query)
        edit.textChanged.connect(filter_rows)
        for i in range(members.topLevelItemCount()):
            item = members.topLevelItem(i)
            if item.text(0) == previous and not item.isHidden():
                members.setCurrentItem(item)
                break
        members.itemActivated.connect(lambda *_: dialog.accept())
        dialog.resize(880,540)
        members.setFocus()
        def restore_scroll() -> None:
            members.verticalScrollBar().setValue(scroll)
            if members.currentItem() and not members.currentItem().isHidden():
                members.scrollToItem(members.currentItem())

        QTimer.singleShot(0, dialog, restore_scroll)
        def invalidate(key: str) -> None:
            if not key:
                dialog.reject()

        self.data.changed.connect(invalidate)
        try:
            result = dialog.exec()
            code = preview.code
            self.member_state[sector] = (edit.text(), code, members.verticalScrollBar().value())
        finally:
            self.data.changed.disconnect(invalidate)
            preview.begin_shutdown()
            dialog.deleteLater()
        if not code or source is not self.data.market:
            return
        if result == 2:
            self.data.window.open_branch_research(code, day)
        elif result == QDialog.DialogCode.Accepted:
            self.data.window.product_shell._open_general_stock(code)

    def open_signal(self, i: int) -> None:
        code = self.targets[i]
        window = self.data.window
        if i==3:
            if code:
                window.open_branch_research(code,datetime.strptime(self.data.market["day"],"%Y%m%d").date().isoformat())
            else:
                window.product_shell.activate_route("market")
                window.workspace_widgets["market_explore"].select_view("flow")
        elif code:
            window.product_shell._open_general_stock(code)
        else:
            window.product_shell.activate_route("lists" if not i else "market")

    def updated(self, key: str) -> None:
        market = self.data.market
        if key.startswith("minutes:"):
            symbol = key.split(":", 1)[1]
            history = self.data.cache.get(key, {}).get("minutes", ())
            if history:
                cached = tuple(bar for _,rows in self._minute_cache.get(symbol, ()) for _,bar in rows)
                self._minute_cache[symbol] = sessions(cached, history, datetime.now(TAIPEI), 5)
            else:
                self._requested[symbol] = time.monotonic() + 60
            if self.symbol == symbol and self.isVisible():
                self._poll()
            return
        if key and key not in (self.targets[0], "branch:"+self.targets[0]):
            return
        if not key:
            self._daily_cache.clear()
            self.select(self.index)
            self.render_sectors()
            universe = self.data.stocks
            valid = [r for r in universe.values() if r["ch"] is not None and r["market"]=="上市"]
            up = sum(r["ch"]>0 for r in valid)
            down = sum(r["ch"]<0 for r in valid)
            self.breadth.setText(f"上市家數　漲 {up}　平 {len(valid)-up-down}　跌 {down}" if valid else "尚無可核對的上市廣度")
            if universe:
                top = market["sectors"][0] if market.get("sectors") else None
                self.summary.setText(f"{market['day']}  收盤　" + (f"{top[0]} 居前 {pct(top[1])}　" if top else "") +
                                     f"可比較的上市股票中，{up} 檔上漲、{down} 檔下跌。")
            else:
                self.summary.setText("無法讀取本機日線，請至資料與更新確認。" if market else "正在載入日線…")
            watch = [universe[c] for c in market.get("watch",[]) if c in universe and universe[c]["ch"] is not None]
            leader = max(watch,key=lambda r:abs(r["ch"]),default=None)
            hot = max((r for r in universe.values() if r.get("ratio") is not None),key=lambda r:r["ratio"],default=None)
            code = leader["id"] if leader else ""
            self.targets = [code,hot["id"] if hot else "",code,code]
            self.signals[0].setText(f"{leader['name']}　{pct(leader['ch'])}\n預設名單漲跌最大" if leader else "查看名單與群組 →")
            self.signals[1].setText(f"{hot['name']}　{hot['ratio']} 倍\n相對前五日均量" if hot else "查看市場 →")
            self.scope.setText(("預設名單讀取失敗。 " if market.get("watch_error") else "")+
                               "現況分類等權平均 · 漲跌未還原除權息 · 法人與分點依自選異動股對照，各自標示日期。")
            if code:
                self.data.request(code)
                self.data.branches(code)
        code = self.targets[0]
        d = self.data.cache.get(code,{})
        b = self.data.cache.get("branch:"+code,{})
        flow_day = d.get("flowDay", "—")
        if d.get("flowSource") == "candidate":
            flow_tag = "・候選受限" if d.get("quality") == "degraded" else "・候選來源"
        else:
            flow_tag = " 受限" if d.get("quality") == "degraded" else ""
        self.signals[2].setText(
            f"{code} 外資 {fmt(d.get('flow'),0,True,' 張')}\n{flow_day}{flow_tag}"
            if code else "查看市場資料 →"
        )
        self.signals[3].setText(f"{code}  {b['rows'][0][0]}\n{b['day']} · {quality_label(b['quality'])}" if b.get("rows") else ("查看 "+code+" 分點 →" if code else "查看分點排行 →"))


def current_code(workspace: Any) -> str:
    context = getattr(workspace.report_view, "context", None)
    if (context and context.source_kind == "explicit_latest_stock_research"
            and not context.result_id and not context.decision_date
            and not getattr(context, "source_snapshot_id", "")
            and workspace.report_tabs.currentWidget() is workspace.report_view
            and workspace.content_stack.currentWidget() is workspace.general_report_page):
        return str(context.stock_code)
    return ""


def install(window: Any) -> None:
    """Bind once without replacing the main shell, workspace or existing layouts."""
    if hasattr(window,"research_data"):
        return
    data = window.research_data = ResearchData(window)
    home = window.workbench_view
    if hasattr(home,"overview_scroll_area"):
        home.market_pulse = MarketOverview(data)
        home.overview_scroll_area.widget().layout().insertWidget(1,home.market_pulse)
    workspace = window.stock_research_workspace
    landing = window.stock_lookup_landing
    preview = StockPreview(window.config, landing, full=True)
    preview.hide()
    landing.scroll_area.widget().layout().insertWidget(1, preview)
    edit = landing.quick_jump_edit

    def match_query(key: str = "") -> None:
        if key:
            return
        query = edit.text().strip().upper()
        code = query if query in data.stocks else ""
        if query and not code:
            matches = [k for k, row in data.stocks.items() if row["name"].upper() == query]
            if len(matches) == 1:
                code = matches[0]
        preview.set_stock(code)
        preview.setVisible(bool(code))

    edit.textChanged.connect(lambda _: match_query())
    data.changed.connect(match_query)
    edit.setPlaceholderText("輸入完整代號或名稱預覽行情，按 Enter 開啟研究")
    report = workspace.report_view
    current = report.current_lens = StockPreview(window.config,report,full=True,compact=True)
    links = QHBoxLayout()
    links.addWidget(button("財報與估值 →", lambda: report.focus_section("fundamental")))
    links.addWidget(button("信用、集保與事件 →", lambda: report.focus_section("flows")))
    current.details.layout().addLayout(links)
    current.hide()
    report._page_layouts["summary"].insertWidget(0,current)

    def update_context(*_: Any) -> None:
        code = current_code(workspace)
        current.set_stock(code)
        current.setVisible(bool(code))

    report.activeContextChanged.connect(update_context)
    workspace.report_tabs.currentChanged.connect(update_context)
    workspace.content_stack.currentChanged.connect(update_context)
    update_context()
    window.realtime_market_view.watchlistChanged.connect(data.invalidate)
    if hasattr(window.watchlist_view,"watchlistUpdated"):
        window.watchlist_view.watchlistUpdated.connect(data.invalidate)
    for child in window.findChildren(StockPreview):
        child.bind()
    data.refresh()
