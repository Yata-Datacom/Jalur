# Jalur SDN Controller - Web API
FROM python:3.11-slim

# 设置工作目录
WORKDIR /app

# 复制依赖文件（纯 Python 依赖，无需编译工具链）
COPY requirements-web.txt .
COPY requirements.txt .

# 安装 Python 依赖
RUN pip install --no-cache-dir -r requirements-web.txt -r requirements.txt

# 复制源代码
COPY src/ ./src/
COPY web_frontend/ ./web_frontend/

# 创建数据目录与非 root 运行用户
RUN mkdir -p /app/data && \
    useradd --create-home --shell /usr/sbin/nologin jalur && \
    chown -R jalur:jalur /app
USER jalur

# 暴露端口
EXPOSE 8000

# 设置环境变量（数据目录与密钥由编排层注入）
ENV PYTHONPATH=/app/src
ENV JALUR_DATA_DIR=/app/data

# 健康检查（端口跟随 API_PORT，默认 8000）
HEALTHCHECK --interval=30s --timeout=10s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request,os; urllib.request.urlopen('http://localhost:%s/api/v2/health' % os.environ.get('API_PORT','8000'))" || exit 1

# 启动命令（生产：单 worker；需要横向扩容时由编排层加副本）
# 端口经 API_PORT 指定（默认 8000），监听地址经 JALUR_HOST 指定（默认 0.0.0.0）
CMD sh -c 'python -m uvicorn jalur_web.main:app --host "${JALUR_HOST:-0.0.0.0}" --port "${API_PORT:-8000}"'
