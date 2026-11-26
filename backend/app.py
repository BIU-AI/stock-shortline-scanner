"""
A股短线智能选股平台 - 后端 API
===============================
启动：python backend/app.py
接口：
  GET  /api/health             健康检查（iFinD 连通性）
  POST /api/screen             全市场短线选股扫描
  POST /api/analyze            单只股票短线分析
  GET  /api/presets            预设选股策略
"""
import os
import re
import sys
from datetime import datetime
from typing import Dict

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ifind_client import (
    IFindError, check_ready, screen_stocks, stock_performance,
    stock_summary, to_float, parse_md_table,
)
from scoring import rank_stocks, score_stock

app = Flask(__name__, static_folder=None)
CORS(app)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")

# 预设选股策略
PRESETS = [
    {
        "id": "volume_surge",
        "name": "放量突破",
        "desc": "今日涨幅3%以上、换手率5%以上，量价齐升的活跃股",
        "query": "今日涨幅大于3%且换手率大于5%的A股股票",
    },
    {
        "id": "limitup",
        "name": "涨停强势",
        "desc": "今日涨停且换手充分的股票",
        "query": "今日涨停且换手率大于3%的A股股票",
    },
    {
        "id": "capital_inflow",
        "name": "资金流入",
        "desc": "主力资金净流入且涨幅居前的股票",
        "query": "今日主力净流入大于5000万且涨幅大于2%的A股股票",
    },
    {
        "id": "low_position",
        "name": "低位启动",
        "desc": "股价处于近20日低位区、今日放量启动的股票",
        "query": "今日涨幅大于3%且近20日跌幅大于10%的A股股票",
    },
]


@app.route("/")
def index():
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.route("/<path:filename>")
def static_files(filename):
    return send_from_directory(FRONTEND_DIR, filename)


@app.route("/api/health")
def health():
    return jsonify({
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "ifind": check_ready(),
    })


@app.route("/api/presets")
def presets():
    return jsonify(PRESETS)


@app.route("/api/screen", methods=["POST"])
def screen():
    """全市场选股扫描 + 评分排序"""
    body = request.get_json(silent=True) or {}
    query = (body.get("query") or "").strip()
    limit = min(int(body.get("limit", 30)), 100)
    if not query:
        return jsonify({"ok": False, "error": "请提供选股条件"}), 400

    try:
        rows = screen_stocks(query)
    except IFindError as e:
        return jsonify({"ok": False, "error": str(e)}), 502

    if not rows:
        return jsonify({
            "ok": True, "query": query, "total": 0, "stocks": [],
            "message": "iFinD 未返回符合条件的股票，请放宽条件",
        })

    scored = rank_stocks(rows)
    return jsonify({
        "ok": True,
        "query": query,
        "total": len(rows),
        "returned": min(limit, len(scored)),
        "scan_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "stocks": scored[:limit],
        "disclaimer": "评分为量化排序参考，不构成投资建议。市场有风险，投资需谨慎。",
    })


@app.route("/api/analyze", methods=["POST"])
def analyze():
    """单只股票短线分析"""
    body = request.get_json(silent=True) or {}
    code = (body.get("code") or "").strip()
    name = (body.get("name") or "").strip()
    if not code and not name:
        return jsonify({"ok": False, "error": "请提供股票代码或名称"}), 400

    target = code or name
    history = []
    summary = ""
    errors = []

    perf_rows = []
    try:
        perf_rows = stock_performance(f"{target}近8个交易日涨跌幅和换手率")
        if perf_rows:
            # 从行情行补全名称
            if not name:
                name = perf_rows[0].get("证券简称", "") or perf_rows[0].get("股票简称", "")
            # 按日期倒序排列（近的在前）
            perf_rows.sort(key=lambda r: r.get("日期", ""), reverse=True)
            for r in perf_rows:
                chg_col = ""
                for k in r:
                    if "涨跌幅" in k:
                        chg_col = k
                        break
                if chg_col:
                    v = to_float(r.get(chg_col, 0))
                    if v != 0:
                        history.append(v)
    except IFindError as e:
        errors.append(f"行情数据: {e}")

    try:
        summary = stock_summary(f"{target}最新行情、估值和资金面情况")
    except IFindError as e:
        errors.append(f"摘要数据: {e}")

    if not history and not summary:
        return jsonify({
            "ok": False,
            "error": "iFinD 未返回该股票数据；请确认代码正确或该标的今天有交易",
            "details": errors,
        }), 502

    # 用最新一日行情构造评分行
    latest_row = {
        "股票代码": code,
        "股票简称": name,
        "涨跌幅:最新": str(history[0]) if history else "0",
        "换手率:最新": "0",
    }
    if perf_rows:
        latest_row.update(perf_rows[0])
    chg = history[0] if history else 0
    turnover = 0
    for r in perf_rows[:1]:
        for k in r:
            if "换手率" in k:
                turnover = to_float(r.get(k, 0))
    latest_row["换手率"] = str(turnover)
    latest_row["涨跌幅"] = str(chg)

    result = score_stock(latest_row, history=history)
    result["summary"] = summary[:3000]
    result["history_changes"] = history[:8]
    result["analysis_time"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    result["trade_hint"] = _trade_hint(result, chg, turnover)

    return jsonify({
        "ok": True,
        "stock": result,
        "warnings": errors,
        "disclaimer": "本分析基于公开数据与量化模型，仅供研究参考，不构成投资建议。",
    })


def _trade_hint(result: Dict, chg: float, turnover: float) -> Dict[str, str]:
    """基于评分给出条件化的交易框架（非买卖建议）"""
    score = result["score"]
    if score >= 80:
        stance = "强势区间，但需确认次日承接"
    elif score >= 65:
        stance = "值得跟踪，等待放量确认"
    elif score >= 50:
        stance = "中性，建议继续观察"
    else:
        stance = "短线信号不足，不建议参与"

    if chg >= 15:
        risk = "涨幅过热，警惕冲高回落；追高赔率差"
    elif turnover >= 30:
        risk = "换手过高，筹码剧烈交换，分歧大"
    elif chg <= 0:
        risk = "当日走弱，短线动能不足"
    else:
        risk = "注意板块轮动与大盘量能变化"

    return {
        "stance": stance,
        "watch": "观察次日是否放量承接、板块是否同步、龙头是否负反馈",
        "risk": risk,
        "note": "以上为条件化观察框架，非具体操作指令；请结合个人风险偏好独立决策",
    }


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 58080))
    print(f"启动 A股短线选股平台: http://127.0.0.1:{port}")
    print(f"iFinD 状态: {check_ready()}")
    app.run(host="127.0.0.1", port=port, debug=True)
