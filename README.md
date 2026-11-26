# A股短线智能选股平台

基于同花顺 iFinD 数据的本地 Web 应用：全市场智能选股扫描 + 单股短线适配度分析。

## 功能

- **全市场选股扫描**：输入自然语言选股条件（或用预设策略），iFinD 智能选股后按四维模型评分排序
- **单股短线分析**：输入代码/名称，输出评分、近8日涨幅、交易观察框架、iFinD 信息摘要
- **评分模型**：量价动能 35% + 趋势结构 25% + 资金热度 25% − 风险扣分 15%
- **数据导出**：选股结果一键导出 CSV

## 前置条件

1. **Python 3.9+**
2. **Node.js 14+**（iFinD 脚本依赖）
3. **iFinD skill 已安装且密钥已配置**
   - 技能目录：`~/.workbuddy/skills/ifind-finance-data/`
   - 密钥文件：`~/.workbuddy/skills/ifind-finance-data/config/mcp_config.json`
   - 密钥获取：https://mcp.51ifind.com/#/profile → 个人中心 → 密钥
   - 安装指南：https://mcp.51ifind.com/gwstatic/static/ds_web/ifind-mcp-web/skills/SKILL_INSTALL_GUIDE.md

> 密钥只从 iFinD skill 的配置文件读取，本项目不存储、不上传任何密钥。

## 启动

**Windows**：
```
双击 start.bat
```
或手动：
```bash
pip install -r requirements.txt
python backend/app.py
```

**macOS / Linux**：
```bash
pip3 install -r requirements.txt
python3 backend/app.py
```

浏览器打开 <http://127.0.0.1:58080>

## 使用示例

选股条件示例：
- `今日涨幅大于3%且换手率大于5%的A股股票`
- `今日涨停且换手率大于3%的A股股票`
- `今日主力净流入大于5000万且涨幅大于2%的A股股票`

单股分析：输入 `300394`、`天孚通信`、`600519` 等。

## 评分逻辑

| 维度 | 权重 | 说明 |
|---|---|---|
| 量价动能 | 35 | 涨幅 3–7% 最优；换手 5–12% 健康；量比 1.2–3 放量 |
| 趋势结构 | 25 | 近8日上涨天数占比、连涨天数、单日暴跌惩罚 |
| 资金热度 | 25 | 主力净流入规模（数据可得时计入，缺失按中性处理） |
| 风险扣分 | −15 | ST、涨幅>15%、换手>30% 扣分 |

等级：A≥80 强势优选 / B≥65 值得跟踪 / C≥50 中性观察 / D<50 暂不参与

## 项目结构

```
astock-shortline-scanner/
├── backend/
│   ├── app.py            # Flask API 服务
│   ├── ifind_client.py   # iFinD 调用封装 + Markdown 表格解析
│   ├── scoring.py        # 短线评分模型
│   └── _node_runner.js   # Node 调用桥
├── frontend/
│   └── index.html        # 网页界面
├── start.bat             # Windows 一键启动
├── requirements.txt
└── README.md
```

## API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 检查 iFinD 连通性 |
| GET | `/api/presets` | 预设选股策略 |
| POST | `/api/screen` | 选股扫描，body: `{query, limit}` |
| POST | `/api/analyze` | 单股分析，body: `{code}` |

## 免责声明

本项目为量化分析与数据可视化工具，所有评分、排序、观察框架仅基于公开数据的量化计算，**不构成任何投资建议**。市场有风险，投资需谨慎。任何投资决策应结合个人风险承受能力独立判断。
