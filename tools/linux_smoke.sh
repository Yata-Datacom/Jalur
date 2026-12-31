#!/usr/bin/env bash
# Linux server+web 冒烟验证脚本（WSL / 任意 Linux 发行版均可跑）：
#   venv -> 装依赖 -> jalurl CLI 自检 -> 起服务 -> API / 静态页探测 -> pytest 全量
# 用法：bash tools/linux_smoke.sh   （端口可用 PORT=xxxx 覆盖）
set -euo pipefail
cd "$(cd "$(dirname "$0")/.." && pwd)"

PORT="${PORT:-8090}"
export JALUR_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
export JALUR_ADMIN_TOKEN="linux-smoke-token"
export JALUR_DATA_DIR="${JALUR_DATA_DIR:-/tmp/jalur-linux-smoke-data}"
export JALUR_HOST=127.0.0.1
export JALUR_PORT="$PORT"

VENV=".venv-linux"
if [ ! -d "$VENV" ]; then
  python3 -m venv "$VENV"
fi
# shellcheck disable=SC1091
. "$VENV/bin/activate"
pip install -q --upgrade pip
pip install -q -e . -r requirements-web.txt pytest pytest-asyncio httpx

echo "== jalur version =="
jalur version

echo "== jalur check =="
jalur check

echo "== start server =="
jalur serve > /tmp/jalur-linux.log 2>&1 &
SERVER_PID=$!
trap 'kill $SERVER_PID 2>/dev/null || true' EXIT
for _ in $(seq 1 30); do
  curl -fsS "http://127.0.0.1:$PORT/api/v2/health" >/dev/null 2>&1 && break
  sleep 1
done

echo "== API probes =="
TOKEN=$(curl -fsS -X POST "http://127.0.0.1:$PORT/api/v2/auth/token" \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","admin_token":"linux-smoke-token"}' \
  | python3 -c 'import sys,json; print(json.load(sys.stdin)["access_token"])')
echo "token ok: ${TOKEN:0:12}..."
curl -fsS -X POST "http://127.0.0.1:$PORT/api/v2/devices" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"host":"192.0.2.50","vendor":"huawei","hostname":"linux-smoke-01"}' >/dev/null
echo "device add ok"
curl -fsS -H "Authorization: Bearer $TOKEN" "http://127.0.0.1:$PORT/api/v2/topology" | head -c 160; echo
echo "  (topology above)"
curl -fsS -H "Authorization: Bearer $TOKEN" "http://127.0.0.1:$PORT/api/v2/events?limit=5" | head -c 120; echo
echo "  (events above)"

echo "== static probes =="
curl -fsS "http://127.0.0.1:$PORT/" | head -c 120; echo
curl -fsS -o /dev/null -w 'css %{http_code}\n' "http://127.0.0.1:$PORT/css/style.css"
curl -fsS -o /dev/null -w 'js %{http_code}\n' "http://127.0.0.1:$PORT/js/app.js"

echo "== pytest on linux =="
python -m pytest tests/ -q

echo "== CLI probe running server =="
jalur check --url "http://127.0.0.1:$PORT"

echo "LINUX SMOKE OK"