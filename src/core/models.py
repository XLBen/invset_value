"""数据模型兼容层 —— v1 的 src.core.models 导出转发行

历史代码（fetch 客户端 / export）从这里 import STOCK_FIELDS / make_stock /
EXPORT_COL_MAP，实际实现在 src/domain/models.py（pydantic schema 唯一来源）。
"""

from src.domain.models import EXPORT_COL_MAP, STOCK_FIELDS, make_stock

__all__ = ["EXPORT_COL_MAP", "STOCK_FIELDS", "make_stock"]
