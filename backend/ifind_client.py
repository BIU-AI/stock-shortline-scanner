"""
iFinD 数据客户端封装
=====================
封装同花顺 iFinD skill 的 call-node.js，提供：
  - 智能选股（自然语言条件）
  - 个股行情/技术/资金数据查询
  - 嵌套 JSON + Markdown 表格的解析

密钥从 iFinD skill 的 config/mcp_config.json 读取，绝不明文写在本项目里。
"""
import json
import os
import re
import subprocess
import sys
from functools import lru_cache
from typing import Dict, List, Any

# iFinD skill 根目录（可通过环境变量覆盖）
IFIND_SKILL_DIR = os.environ.get(
    "IFIND_SKILL_DIR",
    os.path.join(os.path.expanduser("~"), ".workbuddy", "skills", "ifind-finance-data"),
)
CALL_NODE = os.path.join(IFIND_SKILL_DIR, "scripts", "call-node.js")
CONFIG_FILE = os.path.join(IFIND_SKILL_DIR, "config", "mcp_config.json")

# Node 调用器：用固定脚本文件而非 -e，避免 Windows 引号地狱
_RUNNER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_node_runner.js")


class IFindError(Exception):
    pass


def check_ready() -> Dict[str, Any]:
    """检查 iFinD 技能是否就绪"""
    result = {
        "skill_dir": IFIND_SKILL_DIR,
        "call_node_exists": os.path.isfile(CALL_NODE),
        "config_exists": os.path.isfile(CONFIG_FILE),
        "key_configured": False,
        "node_ok": False,
    }
    if result["config_exists"]:
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            token = str(cfg.get("auth_token", "")).strip()
            result["key_configured"] = bool(token) and "key" not in token.lower()
        except Exception:
            pass
    try:
        v = subprocess.run(["node", "--version"], capture_output=True, text=True, timeout=10)
        result["node_ok"] = v.returncode == 0
        result["node_version"] = v.stdout.strip()
    except Exception:
        pass
    result["ready"] = all(
        [result["call_node_exists"], result["key_configured"], result["node_ok"]]
    )
    return result


def _call_tool(server_type: str, tool_name: str, params: Dict) -> Dict:
    """调用 iFinD MCP 工具，返回解析后的 data 字典"""
    if not os.path.isfile(CALL_NODE):
        raise IFindError(f"找不到 iFinD 脚本: {CALL_NODE}")

    runner_input = json.dumps(
        {"serverType": server_type, "toolName": tool_name, "params": params},
        ensure_ascii=False,
    )
    env = os.environ.copy()
    env["IFIND_CALL_NODE"] = CALL_NODE.replace("\\", "/")
    try:
        proc = subprocess.run(
            ["node", _RUNNER],
            input=runner_input,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=90,
            env=env,
        )
    except subprocess.TimeoutExpired:
        raise IFindError("iFinD 请求超时（90秒）")
    except Exception as e:
        raise IFindError(f"调用 iFinD 失败: {e}")

    if proc.returncode != 0:
        raise IFindError(f"Node 进程退出码 {proc.returncode}: {proc.stderr[:300]}")

    raw = proc.stdout.strip()
    # 只取最后一行 JSON（防止脚本打印其他内容）
    line = raw.splitlines()[-1] if raw else ""
    try:
        envelope = json.loads(line)
    except json.JSONDecodeError:
        raise IFindError(f"iFinD 返回非 JSON: {raw[:300]}")

    if not envelope.get("ok"):
        raise IFindError(f"iFinD 请求失败: {str(envelope)[:300]}")

    # 解包 MCP 响应：data.result.content[0].text -> JSON -> data
    try:
        result = envelope["data"]["result"]
        content = result.get("content", [])
        text = content[0].get("text", "") if content else ""
        inner = json.loads(text)
        if inner.get("code") != 1:
            raise IFindError(f"iFinD 业务错误: {inner.get('msg')} / {inner.get('subMsg')}")
        return inner.get("data", {})
    except (KeyError, IndexError, json.JSONDecodeError) as e:
        raise IFindError(f"解析 iFinD 响应失败: {e}; 原文: {raw[:300]}")


def parse_md_table(text: str) -> List[Dict[str, str]]:
    """解析 Markdown 表格为字典列表"""
    if not text:
        return []
    rows = []
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    header = None
    for ln in lines:
        if not ln.startswith("|"):
            continue
        cells = [c.strip() for c in ln.strip("|").split("|")]
        # 跳过分隔行 |---|---|
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
            continue
        if header is None:
            header = cells
            continue
        if len(cells) == len(header):
            rows.append(dict(zip(header, cells)))
    return rows


def _answer_text(data) -> str:
    """从响应 data 中取 answer 文本（兼容 dict / 纯字符串两种返回）"""
    if isinstance(data, str):
        return data
    if isinstance(data, dict):
        ans = data.get("answer", "")
        if isinstance(ans, str):
            return ans
        return json.dumps(ans, ensure_ascii=False)
    return str(data)


def to_float(v: Any) -> float:
    """安全转 float，空值/异常返回 0"""
    if v is None:
        return 0.0
    s = str(v).replace("\t", "").replace(",", "").strip()
    if not s or s in ("-", "--", "None", "nan"):
        return 0.0
    try:
        return float(s)
    except ValueError:
        m = re.search(r"-?\d+\.?\d*", s)
        return float(m.group()) if m else 0.0


@lru_cache(maxsize=256)
def screen_stocks(query: str) -> List[Dict[str, str]]:
    """智能选股，返回股票列表（带缓存，同一条件不重复消耗权益）"""
    data = _call_tool("stock", "search_stocks", {"query": query})
    return parse_md_table(_answer_text(data))


def stock_performance(query: str) -> List[Dict[str, str]]:
    """个股行情/技术指标查询"""
    data = _call_tool("stock", "get_stock_performance", {"query": query})
    return parse_md_table(_answer_text(data))


def stock_summary(query: str) -> str:
    """个股信息摘要（返回原始 answer 文本）"""
    data = _call_tool("stock", "get_stock_summary", {"query": query})
    return _answer_text(data)


def realtime_quotes(symbols: str, indicators: str = "最新价,涨跌幅,换手率,量比,成交额") -> List[Dict[str, str]]:
    """实时快照"""
    data = _call_tool(
        "stock",
        "stock_highfreq_quotes",
        {"symbols": symbols, "indicators": indicators, "data_mode": "real_time"},
    )
    return parse_md_table(_answer_text(data))
