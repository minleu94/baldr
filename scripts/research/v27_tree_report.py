"""將小型配對統計轉為可離線切換期間的 HTML。"""
from __future__ import annotations

from html import escape
from pathlib import Path

TITLES = {"oof":"2022–24 逐年驗證", "dev":"2025–26 開發期", "2022":"2022", "2023":"2023", "2024":"2024"}
GROUPS = {"price":"價量＋市場", "flow":"基準＋法人", "quarter":"基準＋季報",
          "combined":"基準＋法人＋季報", "full":"合併後再加融資"}
CSS = """
*{box-sizing:border-box} body{background:#f2f5f7;color:#182e42;font:16px/1.6 system-ui,sans-serif;margin:0}
main{max-width:1030px;margin:auto;padding:32px 18px} h1{font-size:clamp(24px,4vw,38px);margin:5px 0}
h2{font-size:20px;margin:24px 0 8px}p{max-width:82ch} small{color:#426175;font-weight:600}
input{position:absolute;opacity:0}label{display:inline-block;padding:8px 15px;border-radius:8px;margin:3px 3px 8px 0;cursor:pointer;background:#dee7ee}
input:focus-visible+label{outline:3px solid #df7f25} input:checked+label{background:#123455;color:white}
section{display:none;background:white;border-radius:15px;padding:18px;box-shadow:0 3px 12px #1234550c}
.wrap{overflow:auto}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;white-space:nowrap}
td,th{text-align:right;padding:9px;border-bottom:1px solid #dbe4e9}th:first-child,td:first-child{text-align:left}
th{font-size:14px;background:#f1f5f8} .bar{position:relative;width:24%;min-width:130px;background:linear-gradient(to right,transparent 49.6%,#bbcad4 49.6%,#bbcad4 50.4%,transparent 50.4%)}
i{display:block;background:#08786d;height:13px;border-radius:2px;position:absolute;top:calc(50% - 6px)}
.neg{background:#bc4a23} summary{cursor:pointer;font-weight:650;margin-top:16px}
"""


def page(obj):
    buttons, panels, style = [], [], CSS
    for period, title in TITLES.items():
        info = obj["results"][period]
        style += f"#r{period}:checked~#p{period}{{display:block}}"
        checked = "checked" if period == "oof" else ""
        buttons.append(f'<input id="r{period}" name="period" type="radio" {checked}><label for="r{period}">{title}</label>')
        panel = [f'<section id="p{period}"><small>{title}　·　{info["days"]} 個決策日　·　'
                 f'{info["ic_days"]} 日可比排名　·　{info["top_days"]} 日前十名標籤全齊</small>']
        for key, heading, digits in (("ic","全池排序能力 · 日均 Rank IC",4),
                                     ("top_bp","前十名相對 TRI · 20 個交易日平均毛超額（bp）",1)):
            panel.append(f'<h2>{heading}</h2><div class="wrap"><table><tr><th>特徵組</th><th>HGB</th>'
                         '<th>LightGBM</th><th>後者減前者</th><th>配對差值</th><th>95% 重抽區間</th></tr>')
            limit = max(1e-8, max(abs(info["contrasts"][f"lgbm_{p}-hgb_{p}"][key][0]) for p in GROUPS))
            for p, label in GROUPS.items():
                a,b = (info["metrics"][k+"_"+p][key] for k in ("hgb","lgbm"))
                delta, lo, hi = info["contrasts"][f"lgbm_{p}-hgb_{p}"][key]
                width = abs(delta)/limit*49
                left = 50-width if delta<0 else 50
                color = "neg" if delta<0 else ""
                panel.append(f'<tr><td>{label}</td><td>{a:.{digits}f}</td><td>{b:.{digits}f}</td>'
                             f'<td>{delta:+.{digits}f}</td><td class="bar"><i class="{color}" '
                             f'style="left:{left:.3f}%;width:{width:.3f}%"></i></td>'
                             f'<td>[{lo:+.{digits}f}, {hi:+.{digits}f}]</td></tr>')
            panel.append('</table></div>')
        panel.append('<details><summary>前十名對同池的差距與缺標籤筆數</summary><div class="wrap"><table>'
                     '<tr><th>特徵組</th><th>HGB 差距 bp</th><th>LightGBM 差距 bp</th><th>HGB 缺筆</th><th>LightGBM 缺筆</th></tr>')
        for p, label in GROUPS.items():
            a,b = (info["metrics"][k+"_"+p] for k in ("hgb","lgbm"))
            panel.append(f'<tr><td>{label}</td><td>{a["vs_pool_bp"]:.1f}</td><td>{b["vs_pool_bp"]:.1f}</td>'
                         f'<td>{a["missing"]}</td><td>{b["missing"]}</td></tr>')
        panel.append('</table></div></details></section>')
        panels.append("".join(panel))
    return f"""<!doctype html><html lang="zh-Hant"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>V27 模型比較</title>
<style>{style}</style><main><small>BALDR　/　V27　 ·　私有研究　 ·　2026-12-14</small>
<h1>HGB 與 LightGBM 的選股比較</h1>
<p>選擇期間查看五組特徵。向右代表 LightGBM 較高，向左代表 HGB 較高。各表長條按表內最大差值縮放。區間跨零時，方向仍不確定。</p>
{''.join(buttons)}{''.join(panels)}
<h2>如何解讀</h2>
<p>基準含價量 10 欄及市場 4 欄。法人 6 欄、季報 4 欄、融資 2 欄。Rank IC 衡量模型排序與未來相對報酬排序的相關性。前十名在看標籤之前鎖定，僅在所有組別前十名可完整結算的日期比較。</p>
<p>1 bp 等於 0.01 個百分點。持有窗口重疊，未扣費稅及滑價，不可加總為策略績效。配對差採 21 日循環區塊重抽 2,000 次，未校正多重比較。開發期已查看，無正式 PIT 或升級資格。</p>
<small>Python / NumPy / sklearn / LightGBM / SciPy / joblib　{escape(' · '.join(obj['versions']))}</small></main></html>"""


def write_report(folder: Path, obj):
    with (folder/"comparison.html").open("x", encoding="utf8") as stream:
        stream.write(page(obj))
