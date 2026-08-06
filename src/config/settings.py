"""全局配置 —— 环境变量加载与常量定义"""

import os
from datetime import datetime

from dotenv import load_dotenv

# 自动从项目根目录加载 .env
_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
load_dotenv(os.path.join(_project_root, ".env"), verbose=False)

# === AI 服务 ================================================================

DEEPSEEK_API_KEY = os.environ.get("DEEPSEEK_API_KEY", "").strip()

# === Yahoo 反屏蔽配置 ========================================================

YAHOO_PROXIES = os.environ.get("YAHOO_PROXIES", "").strip()  # 逗号分隔代理列表: http://ip1:port,http://ip2:port
YAHOO_PROXY_JITTER = 0.4       # 限速间隔随机抖动比例（0.5s → 0.3~0.7s 区间）
YAHOO_BATCH_JITTER = True      # 批次大小随机化

# === 并发控制 ==============================================================

MAX_WORKERS_YAHOO = 3
MAX_WORKERS_AI = 5
REQUESTS_PER_SEC = 2.0
PROBE_INTERVAL = 100           # 每 N 只探活一次
AUTO_PAUSE_THRESHOLD = 15      # 连续 N 次失败 → 探活停机

# === 失败重试算法（指数退避 + 抖动 + 死信） =================================

RETRY_BACKOFF_BASE = 30        # 首次退避基础秒数: 30/60/120...
RETRY_BACKOFF_CAP = 600        # 退避封顶秒数
RETRY_JITTER = 1.0             # 抖动幅度 = 基础值 × 该系数
MAX_ATTEMPTS = 3               # 单只股票最多尝试次数（含首次）
RUN_TIME_BUDGET = 3600         # 单次运行时间预算(秒)，到点自动存盘退出

# === 五算法估值宏观参数 =====================================================

RISK_FREE_RATE = 0.04          # 无风险利率 Rf (10年国债/AAA)
EQUITY_RISK_PREMIUM = 0.05     # 股权风险溢价（要求回报率 = Rf + ERP），2026年适当下调
TARGET_RETURN = 0.09           # 要求回报率 r（PB/ROE 模型）= Rf + ERP
GRAHAM_BOND_YIELD = 0.05       # Graham 公式 AAA 债券收益率 Y，更新至当前利率环境
GROWTH_CAP = 0.15              # Graham 增长率 G 上限（通用/科技）
GROWTH_CAP_FINANCIAL = 0.08    # 金融/周期行业 G 上限（保守）
GROWTH_CAP_CYCLICAL = 0.08     # 周期行业 G 上限
PEG_GROWTH_DISCOUNT = 0.7      # PEG 保守增长率打7折
PEG_GROWTH_CAP = 0.20          # PEG 增长率上限
CANDIDATE_CAP_FLOOR = {"default": 0.1, "cn": 0.15, "us": 0.06, "hk": 0.06}  # 候选市值下限 = cap_min × 系数（us/hk 下调纳入小盘，cn 收紧控时）
BS_TIME_BUDGET = 1500         # cn baostock 补基础面全局时间预算(秒)，到点跳过剩余继续运行

# === CAGR5 数据质量清洗 ========================================================

CAGR5_MAX_THRESHOLD = 50.0      # CAGR5 > 50% → 触发清洗（大概率数据异常）
CAGR5_ANALYST_CONFLICT = 1.3    # CAGR5 / 分析师预期 > 1.3 且方向一致 → 取分析师
CAGR5_FALLBACK_RATE = 10.0      # 分析师为负时，CAGR5异常 → 下调至该值
GROWTH_MIN_YEARS = 3            # 有效数据年度数 < 3 → CAGR5 打 6 折

# === 多因子精排权重（满分 100） =================================================

FACTOR_WEIGHT_VALUATION = 25    # 估值折价（PE/PB 相对行业中位数）
FACTOR_WEIGHT_QUALITY = 20      # 盈利质量（F-Score + CFO/NI + 低权责制）
FACTOR_WEIGHT_FCF = 15          # FCF 收益率
FACTOR_WEIGHT_PROFITABILITY = 12 # 盈利能力（ROE + 净利率，杠杆 ROE 降权）
FACTOR_WEIGHT_GROWTH = 10       # 成长合理性（正增长 + 低 PEG）
FACTOR_WEIGHT_MOMENTUM = 8      # 价格动量（距 52 周低点距离）
FACTOR_WEIGHT_SAFETY = 7        # 财务安全（低负债 + 流动比率 + 股息合理）
FACTOR_WEIGHT_CAPITAL = 3       # 资本配置（回购收益率 + 股息率）

# === DuPont 杠杆 ROE 惩罚 ======================================================

LEVERAGE_MULTIPLIER_MAX = 5.0   # 权益乘数 > 5 → 认定杠杆 ROE，PB/ROE 模型 ROE 降权
LEVERAGE_ROE_DIVISOR = 3.0      # ROE = ROE / (equity_multiplier / DIVISOR)，将杠杆虚增打掉

# === 筛选阈值 ==============================================================

MIN_ROE = 0.05
MIN_EPS = 0
MIN_MARKET_CAP = 1e9
MAX_PE = 50

# === 小盘股覆盖（2026新增） ==================================================

# ticker 列表预筛市值下限（按市场，美元）。美股降门槛以纳入小盘。
TICKER_CAP_MIN = {"us": 3e8, "default": 1e9}

# 小盘分级抓取阈值
SMALL_CAP_MAX = 1e10         # <100亿 → 小盘股（仅快筛，不完整补财报）
SMALL_CAP_TIER2 = 3e8        # <3亿 → 微盘，直接跳过（噪音大且流动性差）
SMALL_CAP_PE_LIMIT = 50      # 小盘 PE>50 → 快筛丢弃
SMALL_CAP_ROE_LIMIT = 5      # 小盘 ROE<5% → 快筛丢弃

# === 质量防火墙 (2026新增) ====================================================

MIN_F_SCORE = 3                 # Piotroski F-Score 最低通过线（≤3=价值陷阱→排除）
MAX_FINANCIAL_PCT = 0.20        # 金融股在结果中最大占比
MAX_SINGLE_INDUSTRY_PCT = 0.30  # 单一行业最大占比
MAX_DIVIDEND_YIELD = 8.0        # 股息率>8%触发可持续性警告
CYCLE_PEAK_EPS_RATIO = 1.5      # EPS/5年均值>1.5 → 周期顶部警告
MAX_DEBT_EQUITY_NONFIN = 300.0  # 非金融D/E>300% → 杠杆警告
LEVERAGE_ROE_THRESHOLD = 5.0    # 权益乘数>5 → 杠杆ROE识别(DuPont)

# === 输出 & 缓存 ===========================================================

OUTPUT_DIR = os.path.join(_project_root, "output")
CACHE_DIR = os.path.join(OUTPUT_DIR, "cache")
TOP_N = 10
DATE_STR = datetime.now().strftime("%Y%m%d_%H%M")

# === Web 服务 =============================================================

SERVER_HOST = "127.0.0.1"
SERVER_PORT = 8080
