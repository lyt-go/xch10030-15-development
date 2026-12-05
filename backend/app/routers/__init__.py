"""业务路由汇总：装车交接专用路由先注册，通用资源路由兜底。"""
from __future__ import annotations

from app.routers import resource
from app.routers import loading_handover

# 专用路由含 /api/loading_handover 固定前缀，必须排在通用 /api/{module} 之前
ROUTERS = [loading_handover, resource]
