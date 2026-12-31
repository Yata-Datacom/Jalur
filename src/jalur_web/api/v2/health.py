"""健康检查 API。"""
from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
async def health_check():
    """健康检查端点。"""
    return {
        "ok": True,
        "status": "healthy",
        "version": "4.9.0",
        "service": "jalur-web-api"
    }


@router.get("/version")
async def version():
    """版本信息。"""
    return {
        "version": "4.9.0",
        "api_version": "v2",
        "build_date": "2026-12-10"
    }