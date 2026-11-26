# -*- coding: utf-8 -*-
"""生成自带数据的单文件 HTML（离线可用，不依赖 Flask 服务）"""
import os, sys, json, time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from ifind_client import IFindError, screen_stocks, stock_performance, stock_summary, to_float
from scoring import rank_stocks, score_stock

PRESETS = [
    {"id":"volume_surge","name":"放量突破","desc":"涨幅3%+、换手5%+，量价齐升","query":"今日涨幅大于3%且换手率大于5%的A股股票"},
    {"id":"limitup","name":"涨停强势","desc":"今日涨停且换手充分","query":"今日涨停且换手率大于3%的A股股票"},
    {"id":"capital_inflow","name":"资金流入","desc":"主力净流入且涨幅居前","query":"今日主力净流入大于5000万且涨幅大于2%的A股股票"},
    {"id":"low_position","name":"低位启动","desc":"近20日超跌、今日放量启动","query":"今日涨幅大于3%且近20日跌幅大于10%的A股股票"},
]
FOCUS = [
    {"code":"300394","name":"天孚通信"},
    {"code":"600103","name":"青山纸业"},
    {"code":"600814","name":"杭州解百"},
    {"code":"603960","name":"克来机电"},
]

def trade_hint(score, chg, turnover):
    if score >= 80: stance="强势区间，但需确认次日承接"
    elif score >= 65: stance="值得跟踪，等待放量确认"
    elif score >= 50: stance="中性，建议继续观察"
    else: stance="短线信号不足，不建议参与"
    watch = f"次日量能是否延续（换手 {turnover:.1f}%）、涨幅能否站稳 {max(chg,0):.1f}% 一线"
    risk = "连板高位股注意主力派发；公司风险提示公告优先于技术信号"
    note = "以下为条件化观察框架，非买卖建议。"
    return {"stance":stance,"watch":watch,"risk":risk,"note":note}

def safe(fn, *args, default=None):
    try:
        return fn(*args)
    except Exception as e:
        print("  WARN:", type(e).__name__, str(e)[:80])
        return default

print("=== 拉取选股策略数据 ===")
scans = {}
for p in PRESETS:
    print(" -", p["name"])
    rows = safe(screen_stocks, p["query"], default=[])
    rows = rows or []
    scored = rank_stocks(rows)[:50] if rows else []
    scans[p["id"]] = {"id":p["id"],"name":p["name"],"desc":p["desc"],"query":p["query"],
                      "total":len(rows),"stocks":scored,"scan_time":datetime.now().strftime("%Y-%m-%d %H:%M")}
    print("   返回", len(rows), "只 -> 评分", len(scored))
    time.sleep(0.7)

print("=== 拉取重点股分析 ===")
focus = []
for f in FOCUS:
    print(" -", f["name"])
    target = f["code"]
    perf_rows = safe(stock_performance, f"{target}近8个交易日涨跌幅和换手率", default=[]) or []
    name = f["name"]
    history = []
    if perf_rows:
        name = perf_rows[0].get("证券简称","") or perf_rows[0].get("股票简称","") or name
        perf_rows.sort(key=lambda r: r.get("日期",""), reverse=True)
        for r in perf_rows:
            for k in r:
                if "涨跌幅" in k:
                    v = to_float(r.get(k,0))
                    if v: history.append(v)
                    break
    summary = safe(stock_summary, f"{target}最新行情、估值和资金面情况", default="") or ""
    chg = history[0] if history else 0.0
    turnover = 0.0
    if perf_rows:
        for k in perf_rows[0]:
            if "换手率" in k:
                turnover = to_float(perf_rows[0].get(k,0)); break
    row = {"股票代码":target,"股票简称":name,"涨跌幅":str(chg),"换手率":str(turnover)}
    if perf_rows: row.update(perf_rows[0])
    row["涨跌幅"] = str(chg); row["换手率"] = str(turnover)
    res = score_stock(row, history=history[:8])
    res["summary"] = summary[:3000]
    res["history_changes"] = history[:8]
    res["name"] = name; res["code"] = target
    res["analysis_time"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    res["trade_hint"] = trade_hint(res["score"], chg, turnover)
    focus.append(res)
    print("   评分", res["score"], "历史", len(history), "摘要", len(summary))
    time.sleep(0.7)

data = {
    "generated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    "source": "同花顺 iFinD（数据截至生成时刻）",
    "scans": scans,
    "presets": [{"id":p["id"],"name":p["name"],"desc":p["desc"]} for p in PRESETS],
    "focus": focus,
    "disclaimer": "评分与排序基于公开数据的量化模型，仅供研究参考，不构成投资建议。市场有风险，投资需谨慎。",
}
out = os.path.join(os.path.dirname(HERE), "frontend", "offline_data.json")
with open(out,"w",encoding="utf-8") as fp:
    json.dump(data, fp, ensure_ascii=False)
print("=== 数据写入", out, os.path.getsize(out), "bytes ===")
