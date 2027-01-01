# Jalur SDN Controller - 部署指南

## 快速开始

### 方法 1：Docker Compose（推荐）

```bash
# 1. 克隆项目
git clone <repository-url>
cd jalur

# 2. 复制环境配置
cp .env.example .env
# 编辑 .env，修改 JALUR_SECRET_KEY

# 3. 启动服务
docker-compose up -d

# 4. 访问应用
# 前端：http://localhost
# API 文档：http://localhost:8000/docs
```

### 方法 2：手动部署

#### 后端部署

```bash
# 1. 安装依赖
pip install -r requirements-web.txt
pip install -r requirements.txt

# 2. 启动 API 服务
cd src/jalur_web
python main.py

# 或使用 uvicorn
uvicorn jalur_web.main:app --host 0.0.0.0 --port 8000 --reload
```

#### 前端部署

```bash
# 方法 A：使用提供的脚本
python serve_frontend.py

# 方法 B：使用 Python HTTP 服务器
cd web_frontend
python -m http.server 8080

# 方法 C：使用 Nginx
# 将 web_frontend/ 复制到 /var/www/jalur
# 配置 Nginx 指向该目录
```

### 方法 3：Linux CLI + systemd（推荐生产形态）

`jalur` 命令是跨平台入口（Linux / Windows 通用），子命令：

```bash
jalur serve --host 0.0.0.0 --port 8000   # 启动服务（默认子命令，读 JALUR_HOST/JALUR_PORT）
jalur check [--url http://127.0.0.1:8000]  # 环境/配置自检：依赖、数据目录可写、密钥强度、服务探测
jalur version                             # 版本
```

systemd 单元模板与 env 示例见 `deploy/`：

```bash
sudo cp deploy/jalur.service /etc/systemd/system/
sudo cp deploy/jalur.env.example /etc/jalur/jalur.env   # 填密钥后 chmod 600
sudo systemctl daemon-reload && sudo systemctl enable --now jalur
curl http://127.0.0.1:8000/api/v2/health
```

> WSL / 容器 / CI 里的快速验证：`bash tools/linux_smoke.sh`（venv + 起服务 + API/静态页探测 + pytest）。

### 方法 4：Windows exe（双击即用）

`Jalur.exe`（onefile）把 server+web 打成单文件：双击起服务并自动打开浏览器控制台，
控制台窗口显示日志、关窗即停服；数据文件落在 exe 同级目录（`JALUR_DATA_DIR` 可改）。

```powershell
# 构建（需 pip install -e ".[dev]" 含 pyinstaller）
powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1   # 产物 dist\Jalur.exe + SHA256SUMS.txt
```

环境变量与源码运行一致：`JALUR_HOST` / `JALUR_PORT` / `JALUR_DATA_DIR` /
`JALUR_SECRET_KEY` / `JALUR_ADMIN_TOKEN`；`JALUR_NO_BROWSER=1` 禁止自动开浏览器。

## 生产环境部署

### 使用 Docker Compose

1. **准备环境**
```bash
# 创建数据目录
mkdir -p data logs

# 复制并修改环境配置
cp .env.example .env
nano .env  # 修改 JALUR_SECRET_KEY 为强随机字符串
```

2. **构建和启动**
```bash
# 构建镜像
docker-compose build

# 启动服务
docker-compose up -d

# 查看日志
docker-compose logs -f
```

3. **验证部署**
```bash
# 检查容器状态
docker-compose ps

# 测试 API
curl http://localhost/api/v2/health

# 访问前端
open http://localhost
```

### 使用 Nginx + systemd（传统部署）

1. **安装依赖**
```bash
# Ubuntu/Debian
sudo apt update
sudo apt install python3-pip python3-venv nginx

# CentOS/RHEL
sudo yum install python3-pip nginx
```

2. **设置应用**
```bash
# 创建虚拟环境
python3 -m venv /opt/jalur/venv
source /opt/jalur/venv/bin/activate

# 安装依赖
pip install -r requirements-web.txt -r requirements.txt

# 复制代码
sudo cp -r . /opt/jalur/
sudo cp -r web_frontend/* /var/www/jalur/
```

3. **配置 systemd 服务**
```ini
# /etc/systemd/system/jalur-api.service
[Unit]
Description=Jalur SDN Controller API
After=network.target

[Service]
Type=notify
User=jalur
WorkingDirectory=/opt/jalur
Environment="PYTHONPATH=/opt/jalur/src"
ExecStart=/opt/jalur/venv/bin/uvicorn jalur_web.main:app --host 127.0.0.1 --port 8000
Restart=always

[Install]
WantedBy=multi-user.target
```

4. **配置 Nginx**
```nginx
# /etc/nginx/sites-available/jalur
server {
    listen 80;
    server_name your-domain.com;
    
    root /var/www/jalur;
    index index.html;
    
    location /api/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
    
    location /ws/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
    }
    
    location / {
        try_files $uri $uri/ /index.html;
    }
}
```

5. **启动服务**
```bash
sudo systemctl enable jalur-api
sudo systemctl start jalur-api
sudo systemctl reload nginx
```

## 配置说明

### 环境变量

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `JALUR_SECRET_KEY` | JWT 签名密钥（生产环境必须修改） | `jalur-dev-secret-key-change-in-production` |
| `JALUR_DATA_DIR` | 数据存储目录 | `./data` |
| `API_PORT` | API 服务端口 | `8000` |
| `FRONTEND_PORT` | 前端服务端口 | `80` |
| `LOG_LEVEL` | 日志级别 | `INFO` |

### Docker Compose 配置

- **api 服务**：FastAPI 后端，端口 8000
- **frontend 服务**：Nginx 静态文件服务器，端口 80
- **数据持久化**：`./data` 和 `./logs` 挂载到容器

### Nginx 配置要点

- API 请求代理到后端（`/api/*` → `http://api:8000`）
- WebSocket 支持（`/ws/*`）
- SPA 路由 fallback（所有未匹配路由返回 `index.html`）
- 静态资源缓存（1 年）
- Gzip 压缩

## 安全建议

### 生产环境必须

1. **修改默认密钥**
```bash
# 生成强随机密钥
python -c "import secrets; print(secrets.token_urlsafe(32))"

# 添加到 .env
JALUR_SECRET_KEY=<生成的密钥>
```

2. **启用 HTTPS**
```bash
# 使用 Let's Encrypt
sudo apt install certbot python3-certbot-nginx
sudo certbot --nginx -d your-domain.com
```

3. **配置防火墙**
```bash
# 只开放必要端口
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
```

4. **定期备份**
```bash
# 备份数据目录
tar -czf jalur-backup-$(date +%Y%m%d).tar.gz data/
```

## 监控和日志

### 查看日志

```bash
# Docker Compose
docker-compose logs -f api
docker-compose logs -f frontend

# systemd
sudo journalctl -u jalur-api -f

# Nginx
sudo tail -f /var/log/nginx/access.log
sudo tail -f /var/log/nginx/error.log
```

### 健康检查

```bash
# API 健康检查
curl http://localhost/api/v2/health

# 预期输出
{"ok":true,"status":"healthy","version":"4.9.0","service":"jalur-web-api"}
```

## 故障排查

### 常见问题

1. **端口冲突**
```bash
# 检查端口占用
sudo netstat -tulpn | grep :8000
sudo netstat -tulpn | grep :80

# 修改端口（编辑 docker-compose.yml 或 .env）
```

2. **权限问题**
```bash
# 修复数据目录权限
sudo chown -R 1000:1000 data/ logs/
```

3. **依赖缺失**
```bash
# 重新安装依赖
pip install -r requirements-web.txt --upgrade
```

### 调试模式

```bash
# 启用详细日志
LOG_LEVEL=DEBUG docker-compose up

# 或使用 Python 直接运行
cd src/jalur_web
python -m uvicorn jalur_web.main:app --log-level debug
```

## 升级指南

```bash
# 1. 备份数据
tar -czf backup-$(date +%Y%m%d).tar.gz data/

# 2. 拉取新代码
git pull

# 3. 重建镜像
docker-compose build

# 4. 重启服务
docker-compose down
docker-compose up -d

# 5. 验证
curl http://localhost/api/v2/health
```

## 支持

- 文档：`docs/`
- API 文档：`http://localhost:8000/docs`
- 问题反馈：GitHub Issues

---

**部署完成，享受使用！ nya~** 🚀