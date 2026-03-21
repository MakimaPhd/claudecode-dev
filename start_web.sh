#!/bin/bash
set -e

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT_DIR"

pick_python() {
  local candidate
  for candidate in "$ROOT_DIR/.venv/bin/python" python3 python; do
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

echo "[TestGenius] 使用解释器: $PYTHON_BIN"
exec "$PYTHON_BIN" server.py
