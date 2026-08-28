"""全局配置 —— pydantic-settings 单一来源

所有运行参数集中在 Settings 类。环境变量（同名，大小写敏感）覆盖默认值。
其余代码通过 `from src.config import settings` 以 `settings.X` 访问模块级实例。
"""

import os
from datetime import datetime

from pydantic_settings import BaseSettings, SettingsConfigDict

_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_ENV_FILE = os.path.join(_project_root, ".env")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_ENV_FILE,
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # === AI 服务 ================================================================

    DEEPSEEK_API_KEY: str = ""

    # === Yahoo 反屏蔽配置 ========================================================

    YAHOO_PROXIES: str = ""          # 逗号分隔代理列表: http://ip1:port,http://ip2:port
    YAHOO_PROXY_JITTER: float = 0.4  # 限速间隔随机抖动比例（0.5s → 0.3~0.7s 区间）
    YAHOO_BATCH_JITTER: bool = True  # 批次大小随机化

    # === 并发控制 ==============================================================

    MAX_WORKERS_YAHOO: int = 5
    MAX_WORKERS_AI: int = 5
    REQUESTS_PER_SEC: float = 3.0
    PROBE_INTERVAL: int = 100        # 每 N 只探活一次
    AUTO_PAUSE_THRESHOLD: int = 15   # 连续 N 次失败 → 探活停机

    # === 失败重试算法（指数退避 + 抖动 + 死信） =================================

    RETRY_BACKOFF_BASE: float = 30   # 首次退避基础秒数: 30/60/120...
    RETRY_BACKOFF_CAP: float = 600   # 退避封顶秒数
    RETRY_JITTER: float = 1.0        # 抖动幅度 = 基础值 × 该系数
    MAX_ATTEMPTS: int = 3            # 单只股票最多尝试次数（含首次）
    RUN_TIME_BUDGET: int = 3600      # 单次运行时间预算(秒)，到点自动存盘退出

    # === 五算法估值宏观参数 =====================================================

    RISK_FREE_RATE: float = 0.04     # 无风险利率 Rf (10年国债/AAA)
    EQUITY_RISK_PREMIUM: float = 0.05  # 股权风险溢价（要求回报率 = Rf + ERP）
    TARGET_RETURN: float = 0.09      # 要求回报率 r（PB/ROE 模型）= Rf + ERP
    GRAHAM_BOND_YIELD: float = 0.05  # Graham 公式 AAA 债券收益率 Y
    GROWTH_CAP: float = 0.15         # Graham 增长率 G 上限（通用/科技）
    GROWTH_CAP_FINANCIAL: float = 0.08  # 金融/周期行业 G 上限（保守）
    GROWTH_CAP_CYCLICAL: float = 0.08   # 周期行业 G 上限
    PEG_GROWTH_DISCOUNT: float = 0.7    # PEG 保守增长率打7折
    PEG_GROWTH_CAP: float = 0.20        # PEG 增长率上限
    CANDIDATE_CAP_FLOOR: dict = {"default": 0.1, "cn": 0.15, "us": 0.06, "hk": 0.06}
    BS_TIME_BUDGET: int = 1500          # cn baostock 补基础面全局时间预算(秒)

    # === CAGR5 数据质量清洗 ======================================================

    CAGR5_MAX_THRESHOLD: float = 50.0   # CAGR5 > 50% → 触发清洗（大概率数据异常）
    CAGR5_ANALYST_CONFLICT: float = 1.3 # CAGR5 / 分析师预期 > 1.3 且方向一致 → 取分析师
    CAGR5_FALLBACK_RATE: float = 10.0   # 分析师为负时，CAGR5异常 → 下调至该值

    # === 多因子精排权重（默认 = 各因子上限，改这里即可调权重） ====================

    FACTOR_WEIGHTS: dict = {
        "valuation": 25, "quality": 20, "fcf": 15, "profitability": 12,
        "growth": 10, "momentum": 8, "safety": 7, "capital": 3,
    }

    # === DuPont 杠杆 ROE 惩罚 ======================================================

    LEVERAGE_MULTIPLIER_MAX: float = 5.0  # 权益乘数 > 5 → 认定杠杆 ROE，PB/ROE 模型 ROE 降权
    LEVERAGE_ROE_DIVISOR: float = 3.0     # ROE = ROE / (equity_multiplier / DIVISOR)

    # === 筛选阈值 ==============================================================

    MIN_ROE: float = 0.05
    MIN_MARKET_CAP: float = 1e9
    MAX_PE: float = 50

    # === 小盘股覆盖 ==============================================================

    TICKER_CAP_MIN: dict = {"us": 3e8, "default": 1e9}
    SMALL_CAP_MAX: float = 1e10       # <100亿 → 小盘股（仅快筛，不完整补财报）
    SMALL_CAP_TIER2: float = 3e8      # <3亿 → 微盘，直接跳过（噪音大且流动性差）
    SMALL_CAP_PE_LIMIT: float = 50    # 小盘 PE>50 → 快筛丢弃
    SMALL_CAP_ROE_LIMIT: float = 5    # 小盘 ROE<5% → 快筛丢弃

    # === 质量防火墙 ================================================================

    MIN_F_SCORE: int = 3              # Piotroski F-Score 最低通过线（低于此值排除）
    MIN_FACTOR_COVERAGE: float = 0.50 # 最终结果至少覆盖一半因子数据
    MAX_FINANCIAL_PCT: float = 0.20   # 金融股在结果中最大占比
    MAX_SINGLE_INDUSTRY_PCT: float = 0.30  # 单一行业最大占比

    # === 输出 & 缓存 ===========================================================

    TOP_N: int = 10

    # === Web 服务 =============================================================

    SERVER_HOST: str = "127.0.0.1"
    SERVER_PORT: int = 8080

    # === 派生（由 _inst 统一赋值，见模块底部） ====================================

    OUTPUT_DIR: str = ""
    CACHE_DIR: str = ""
    DATE_STR: str = ""


_inst = Settings()

# ── 派生路径/日期（保持 v1 计算方式） ──────────────────────────────────────────

_inst.OUTPUT_DIR = os.path.join(_project_root, "output")
_inst.CACHE_DIR = os.path.join(_inst.OUTPUT_DIR, "cache")
_inst.DATE_STR = datetime.now().strftime("%Y%m%d_%H%M")


def __getattr__(name: str):
    """PEP 562：`from src.config import settings` 导入的是本模块，
    通过模块级 __getattr__ 把属性访问委托给 Settings 实例，
    保持全项目 `settings.X` 语法不变。"""
    if hasattr(_inst, name):
        return getattr(_inst, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
