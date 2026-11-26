"""
短线适配度评分模型
==================
四维打分（总分 100）：
  1. 量价动能 35%  — 涨幅、换手、量比是否处于短线强势区间
  2. 趋势结构 25%  — 多日涨幅连续性与回撤控制
  3. 资金热度 25%  — 主力净流入（来自选股结果或行情补充）
  4. 风险惩罚 -15% — 过热、ST、异常换手的扣分项

设计原则（来自金融红线）：
  - 评分是量化排序依据，不是买卖建议
  - 数据缺失的维度不臆造，按中性分处理并标注
  - 输出必须带"数据口径+时点"，不裸出数字
"""
import re
from typing import Dict, List, Any

from ifind_client import to_float

# 列名归一化：iFinD 返回的列名带日期后缀如 "涨跌幅:前复权[20261126]"
def _find_col(row: Dict[str, str], *keywords: str) -> str:
    for k in row:
        if all(kw in k for kw in keywords):
            return k
    return ""


def _get(row: Dict[str, str], *keywords: str) -> float:
    col = _find_col(row, *keywords)
    return to_float(row.get(col, 0)) if col else 0.0


def _score_momentum(chg: float, turnover: float, volume_ratio: float = 0) -> float:
    """量价动能 0-35：涨幅 3-10% 为最佳短线区间，换手 3-15% 健康"""
    s = 0.0
    # 涨幅：3-7% 最优，涨停(≈10%)略降（次日溢价不确定），>15% 过热
    if 3 <= chg <= 7:
        s += 15
    elif 7 < chg <= 10:
        s += 12
    elif 0 < chg < 3:
        s += 7
    elif 10 < chg <= 15:
        s += 9
    elif chg > 15:
        s += 4
    elif chg <= 0:
        s += 0
    # 换手：5-12% 最优，>25% 过热
    if 5 <= turnover <= 12:
        s += 12
    elif 3 <= turnover < 5 or 12 < turnover <= 20:
        s += 9
    elif 20 < turnover <= 30:
        s += 5
    elif turnover > 30:
        s += 2
    # 量比：1.2-3 放量健康
    if volume_ratio:
        if 1.2 <= volume_ratio <= 3:
            s += 8
        elif 3 < volume_ratio <= 5:
            s += 5
        elif volume_ratio > 5:
            s += 3
        else:
            s += 2
    else:
        s += 4  # 缺失按中性处理
    return min(s, 35.0)


def _score_trend(chg_series: List[float]) -> float:
    """趋势结构 0-25：连续上涨且不巨幅回撤得分高"""
    if not chg_series:
        return 12.0
    valid = [c for c in chg_series if c != 0]
    if not valid:
        return 12.0
    up_days = sum(1 for c in valid if c > 0)
    ratio = up_days / len(valid)
    s = ratio * 18
    # 单日暴跌惩罚
    if min(valid) < -7:
        s -= 6
    elif min(valid) < -4:
        s -= 3
    # 连续 3 日以上上涨加分
    streak = 0
    max_streak = 0
    for c in valid:
        if c > 0:
            streak += 1
            max_streak = max(max_streak, streak)
        else:
            streak = 0
    if max_streak >= 3:
        s += 5
    return max(0.0, min(s, 25.0))


def _score_capital(main_net: float = None, cap_score: float = None) -> float:
    """资金热度 0-25：主力净流入 + 资金评分"""
    s = 0.0
    if main_net is not None:
        if main_net >= 3:
            s += 15
        elif main_net >= 1:
            s += 12
        elif main_net >= 0.3:
            s += 9
        elif main_net > 0:
            s += 5
        elif main_net > -1:
            s += 2
    else:
        s += 7  # 缺失中性
    if cap_score is not None:
        s += min(cap_score / 100 * 10, 10)
    else:
        s += 5
    return min(s, 25.0)


def _risk_penalty(row: Dict[str, str], chg: float, turnover: float) -> float:
    """风险惩罚 0-15：返回扣分值"""
    penalty = 0.0
    name = row.get("股票简称", "")
    if "ST" in name.upper() or "*" in name:
        penalty += 8
    # 涨幅过热（20cm 涨停后次日风险）
    if chg >= 18:
        penalty += 5
    elif chg >= 15:
        penalty += 3
    # 换手过热（筹码剧烈交换）
    if turnover >= 40:
        penalty += 5
    elif turnover >= 30:
        penalty += 3
    return min(penalty, 15.0)


def score_stock(row: Dict[str, str], history: List[float] = None,
                main_net: float = None, cap_score: float = None) -> Dict[str, Any]:
    """对单只股票打分，返回分项与总分"""
    chg = _get(row, "涨跌幅")
    turnover = _get(row, "换手率")
    volume_ratio = _get(row, "量比")

    m = _score_momentum(chg, turnover, volume_ratio)
    t = _score_trend(history or [])
    c = _score_capital(main_net, cap_score)
    r = _risk_penalty(row, chg, turnover)
    total = round(max(0, m + t + c - r), 1)

    # 等级
    if total >= 80:
        level, label = "A", "强势优选"
    elif total >= 65:
        level, label = "B", "值得跟踪"
    elif total >= 50:
        level, label = "C", "中性观察"
    else:
        level, label = "D", "暂不参与"

    return {
        "code": row.get("股票代码", ""),
        "name": row.get("股票简称", ""),
        "change_pct": round(chg, 2),
        "turnover_pct": round(turnover, 2),
        "volume_ratio": round(volume_ratio, 2),
        "score": total,
        "level": level,
        "label": label,
        "breakdown": {
            "量价动能": round(m, 1),
            "趋势结构": round(t, 1),
            "资金热度": round(c, 1),
            "风险扣分": round(r, 1),
        },
        "data_note": "数据源：同花顺iFinD；指标口径见列名日期后缀；评分为量化排序参考，非投资建议",
    }


def rank_stocks(rows: List[Dict[str, str]],
                history_map: Dict[str, List[float]] = None,
                capital_map: Dict[str, float] = None) -> List[Dict[str, Any]]:
    """批量打分排序"""
    history_map = history_map or {}
    capital_map = capital_map or {}
    scored = []
    for row in rows:
        code = row.get("股票代码", "").split(".")[0]
        scored.append(score_stock(
            row,
            history=history_map.get(code, []),
            main_net=capital_map.get(code),
        ))
    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored
