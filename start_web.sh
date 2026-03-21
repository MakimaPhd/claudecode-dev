#!/bin/bash
set -e

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT_DIR"

pick_python() {
  local candidate
  for candidate in "/home/cvicse/miniconda3/envs/claude/bin/python" "$ROOT_DIR/.venv/bin/python" python3 python; do
    if ! command -v "$candidate" >/dev/null 2>&1; then
      continue
    fi
    if "$candidate" - <<'PY' >/dev/null 2>&1
mods = ["flask", "flask_cors", "dotenv", "anthropic", "tree_sitter", "tree_sitter_python", "tree_sitter_cpp"]
for mod in mods:
    __import__(mod)
PY
    then
      echo "$candidate"
      return 0
    fi
  done
  return 1
}

PYTHON_BIN="$(pick_python || true)"
if [ -z "$PYTHON_BIN" ]; then
  echo "未找到可运行 Web 服务的 Python 环境。" >&2
  echo "请先安装依赖，例如：" >&2
  echo "  python3 -m pip install -r requirements.txt flask-cors" >&2
  exit 1
fi

PORT="${PORT:-5000}"

echo "[TestGenius] 使用解释器: $PYTHON_BIN"
echo "[TestGenius] 启动服务: http://localhost:$PORT"

# 后台启动服务端
"$PYTHON_BIN" server.py &
SERVER_PID=$!

# 等待服务就绪（最多 10 秒）
echo "[TestGenius] 等待服务就绪…"
for i in $(seq 1 20); do
  if curl -sf "http://localhost:$PORT/api/health" >/dev/null 2>&1; then
    break
  fi
  sleep 0.5
done

# 打开浏览器
if command -v xdg-open >/dev/null 2>&1; then
  xdg-open "http://localhost:$PORT" &
elif command -v open >/dev/null 2>&1; then
  open "http://localhost:$PORT" &
fi

echo "[TestGenius] 服务已启动，按 Ctrl+C 停止"
wait $SERVER_PID
