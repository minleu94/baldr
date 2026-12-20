"""今日總覽的台股分時圖。"""
from datetime import datetime
from zoneinfo import ZoneInfo

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget, QToolTip

from ui_qt.theme import MIDNIGHT_ANALYST as T

TAIPEI = ZoneInfo("Asia/Taipei")


def sessions(history, live, now, count):
    by_day = {}
    for bar in (*history, *live):
        stamp = datetime.fromtimestamp(bar.time, TAIPEI)
        minute = stamp.hour * 60 + stamp.minute - 540
        if 0 <= minute <= 270 and stamp <= now:
            by_day.setdefault(stamp.date(), {})[minute] = bar
    return [(day, sorted(by_day[day].items())) for day in sorted(by_day)[-count:]]


class MinutePlot(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(300)
        self.setMouseTracking(True)
        self.setAccessibleName("分時走勢與成交量")
        self.points = []
        self.hover = None

    def display(self, days, reference, index, *, candles=False):
        self.days = days
        self.reference = reference
        self.index = index
        self.candles = candles
        self.hover = None
        self.points = []
        self.update()

    def mouseMoveEvent(self, event):
        if self.points:
            x, y, bar = min(self.points, key=lambda point: abs(point[0] - event.position().x()))
            self.hover = (x, y)
            stamp = datetime.fromtimestamp(bar.time, TAIPEI)
            unit = "元" if self.index else "張"
            volume = f"{bar.volume:,} {unit}" if bar.volume is not None else "—"
            change = f"  {(float(bar.close)/self.reference-1)*100:+.2f}%" if self.reference else ""
            QToolTip.showText(event.globalPosition().toPoint(),
                              f"{stamp:%m/%d %H:%M}   {bar.close:,.2f}{change}\n成交 {volume}", self)
            self.update()

    def leaveEvent(self, event):
        self.hover = None
        QToolTip.hideText()
        self.update()

    def paintEvent(self, event):
        if not getattr(self, "days", None):
            return
        prices = [float(price) for _, rows in self.days for _, bar in rows
                  for price in ((bar.high, bar.low) if self.candles else (bar.close,))]
        base = self.reference or (max(prices) + min(prices)) / 2
        span = max(max(abs(v-base) for v in prices)*1.08, base*.001)
        peak = max((bar.volume or 0 for _, rows in self.days for _, bar in rows), default=0)
        width = max(1, self.width()-max(86,self.fontMetrics().horizontalAdvance("99,999.99")+12))
        bottom = self.height()-88
        mid = (bottom+14)/2
        step = width/len(self.days)
        self.points = []
        with QPainter(self) as p:
            p.fillRect(self.rect(), QColor(T.surface_1))
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            for n in range(-2, 3):
                y = int(mid-(mid-14)*n/2)
                p.setPen(QColor(T.text_muted if not n else T.border))
                p.drawLine(0,y,width,y)
                p.setPen(QColor(T.text_secondary if not self.reference or not n else
                                T.market_up if n > 0 else T.market_down))
                p.drawText(width+6,y+4,f"{base+span*n/2:,.2f}")
            p.setPen(QColor(T.text_secondary))
            p.drawText(0,bottom+17,"成交金額" if self.index else "成交量（張）")
            for i,(day,rows) in enumerate(self.days):
                left = i*step
                p.setPen(QColor(T.border))
                p.drawLine(int(left),14,int(left),bottom)
                p.setPen(QColor(T.text_secondary))
                if len(self.days)>1:
                    p.drawText(int(left),self.height()-3,day.strftime("%m/%d"))
                else:
                    for m in (0,60,120,180,240,270):
                        if m==240 and width<520:
                            continue
                        p.drawText(int(width*m/270),self.height()-3,f"{9+m//60:02}:{m%60:02}")
                path = QPainterPath()
                for j,(minute,bar) in enumerate(rows):
                    x = left+step*minute/270
                    y = mid-(float(bar.close)-base)/span*(mid-14)
                    self.points.append((x,y,bar))
                    if self.candles:
                        def price_y(price):
                            return mid-(float(price)-base)/span*(mid-14)

                        color = QColor(T.market_up if bar.close >= bar.open else T.market_down)
                        p.setPen(color)
                        p.drawLine(QPointF(x, price_y(bar.high)), QPointF(x, price_y(bar.low)))
                        p.setPen(QPen(color, min(12, max(2, step / (len(rows) * 2)))))
                        p.drawLine(QPointF(x, price_y(max(bar.open, bar.close))),
                                   QPointF(x, price_y(min(bar.open, bar.close)) + 1))
                    if j:
                        path.lineTo(x,y)
                    else:
                        path.moveTo(x,y)
                    if peak and bar.volume:
                        p.setPen(QPen(QColor(T.accent),max(1,step/340)))
                        p.drawLine(QPointF(x,bottom+64),QPointF(x,bottom+64-42*bar.volume/peak))
                if self.candles:
                    continue
                area = QPainterPath(path)
                area.lineTo(x,mid)
                area.lineTo(left+step*rows[0][0]/270,mid)
                for sign,tone in ((1,T.market_up),(-1,T.market_down)):
                    p.save()
                    p.setClipRect(0,0 if sign==1 else int(mid),width+2,int(mid)+1)
                    color = QColor(tone if self.reference else T.accent)
                    gradient = QLinearGradient(0,mid,0,mid-sign*(mid-14))
                    gradient.setColorAt(0,Qt.GlobalColor.transparent)
                    color.setAlpha(88)
                    gradient.setColorAt(1,color)
                    p.fillPath(area,gradient)
                    p.setPen(QPen(QColor(tone if self.reference else T.accent),1.7))
                    p.drawPath(path)
                    p.drawEllipse(QPointF(x,y),2.6,2.6)
                    p.restore()
            if self.hover:
                hx,hy = map(int,self.hover)
                p.setPen(QPen(QColor(T.text_secondary),1,Qt.PenStyle.DashLine))
                p.drawLine(hx,10,hx,bottom+64)
                p.drawLine(0,hy,width,hy)
