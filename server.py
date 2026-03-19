"""
TestGenius Flask Web Server
提供 HTTP API，让浏览器前端能够调用 TestGenius 的静态分析和测试生成功能。
"""
import os
import sys
import time
import tempfile
from pathlib import Path

# 加载 .env 文件（如果存在）
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS

# 将项目根目录加入 sys.path
PROJECT_ROOT = Path(__file__).parent
sys.path.insert(0, str(PROJECT_ROOT))

from core.ast_parser import PythonASTParser
from agents.orchestrator import OrchestratorAgent
from agents.cpp_generator_agent import ALL_EXTENSIONS as CPP_EXTENSIONS

# 所有支持的源文件扩展名
SUPPORTED_EXTENSIONS = {".py"} | CPP_EXTENSIONS

# 文件浏览/读取的根目录约束（环境变量可覆盖，默认为项目根目录）
BROWSE_ROOT = Path(os.environ.get("TESTGENIUS_BROWSE_ROOT", str(PROJECT_ROOT))).resolve()

app = Flask(__name__, static_folder=str(PROJECT_ROOT))

# CORS: 允许 localhost 和 file:// 协议（origin=null）访问
_debug_mode = os.environ.get("FLASK_DEBUG", "0") == "1"
if _debug_mode:
    CORS(app)
else:
    CORS(app, origins=["http://localhost:*", "http://127.0.0.1:*", "null"])


# ─── 安全工具函数 ─────────────────────────────────────────────────────────────

def _is_within_browse_root(target: Path) -> bool:
    """检查路径是否在允许的浏览根目录内"""
    try:
        target.resolve().relative_to(BROWSE_ROOT)
        return True
    except ValueError:
        return False


def _function_info_to_dict(fn) -> dict:
    """将 FunctionInfo dataclass 转换为可序列化的 dict"""
    return {
        "name": fn.name,
        "class_name": fn.class_name,
        "params": fn.params,
        "return_type": fn.return_type,
        "docstring": fn.docstring,
        "decorators": fn.decorators,
        "start_line": fn.start_line,
        "end_line": fn.end_line,
    }


def _read_test_file(test_file_path: str) -> str:
    """读取生成的测试文件内容"""
    try:
        return Path(test_file_path).read_text(encoding="utf-8")
    except Exception:
        return ""


# ─── 路由 ────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    """返回前端页面"""
    return send_from_directory(str(PROJECT_ROOT), "TestGenius.html")


@app.route("/api/health")
def health():
    """服务健康检查"""
    api_key_set = bool(os.environ.get("ANTHROPIC_API_KEY"))
    return jsonify({
        "status": "ok",
        "api_key_configured": api_key_set,
    })


@app.route("/api/analyze", methods=["POST"])
def analyze():
    """dry-run 分析：仅解析代码，返回函数列表，不调用 Claude。"""
    data = request.get_json(force=True, silent=True) or {}
    code = data.get("code", "").strip()

    if not code:
        return jsonify({"success": False, "error": "代码不能为空"}), 400

    try:
        parser = PythonASTParser()
        functions, imports = parser.parse_source(code)
        return jsonify({
            "success": True,
            "functions": [_function_info_to_dict(fn) for fn in functions],
            "imports": imports,
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/generate", methods=["POST"])
def generate():
    """完整流程：解析 → 生成 → 验证，返回生成的测试代码和指标。"""
    data = request.get_json(force=True, silent=True) or {}
    code = data.get("code", "").strip()
    filename = data.get("filename", "sample.py") or "sample.py"
    workers = int(data.get("workers", 5))
    workers = max(1, min(10, workers))
    run_pytest = bool(data.get("run_pytest", False))
    include_paths = data.get("include_paths", []) or []
    function_filter = data.get("function_filter", []) or []

    if not code:
        return jsonify({"success": False, "error": "代码不能为空"}), 400

    filename = Path(filename).name
    suffix = Path(filename).suffix.lower()
    if not suffix:
        filename += ".py"
        suffix = ".py"
    if suffix not in SUPPORTED_EXTENSIONS:
        filename = Path(filename).stem + ".py"
        suffix = ".py"

    is_cpp = suffix in CPP_EXTENSIONS

    TESTS_DIR = PROJECT_ROOT / "tests"
    TESTS_DIR.mkdir(exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="testgenius_") as tmpdir:
        tmpdir_path = Path(tmpdir)
        src_file = tmpdir_path / filename
        src_file.write_text(code, encoding="utf-8")

        try:
            orchestrator = OrchestratorAgent(
                output_dir=str(TESTS_DIR),
                max_workers=workers,
                run_pytest=run_pytest,
                include_paths=include_paths,
            )
            # 重置 token 计数并计时
            orchestrator.client.reset_usage()
            t_start = time.time()

            result = orchestrator.run(str(src_file), function_filter=function_filter or None)

            elapsed = round(time.time() - t_start, 2)
            token_usage = orchestrator.client.get_usage()

            test_code = ""
            if result.get("test_file"):
                test_code = _read_test_file(result["test_file"])

            # 解析函数总数（用于覆盖率计算）
            functions_total = 0
            functions = []
            if not is_cpp:
                try:
                    parser = PythonASTParser()
                    fns, _ = parser.parse_source(code)
                    functions = [_function_info_to_dict(fn) for fn in fns]
                    functions_total = len(fns)
                except Exception:
                    pass
            else:
                functions_total = result.get("functions_processed", 0)

            details = result.get("details", [])
            passed = sum(1 for d in details if d.get("pytest_passed") is True)
            skipped = sum(1 for d in details if d.get("pytest_passed") is None)
            failed = len(details) - passed - skipped
            functions_tested = result.get("functions_processed", len(details))

            # 覆盖率
            func_coverage = round(functions_tested / functions_total * 100, 1) if functions_total > 0 else 0

            return jsonify({
                "success": result.get("status") != "error",
                "test_code": test_code,
                "functions": functions,
                "lang": "cpp" if is_cpp else "python",
                "stats": {
                    "total": len(details),
                    "passed": passed,
                    "failed": failed,
                    "skipped": skipped,
                },
                "details": details,
                "metrics": {
                    "total_time_s": elapsed,
                    "input_tokens": token_usage["input_tokens"],
                    "output_tokens": token_usage["output_tokens"],
                    "cache_creation_input_tokens": token_usage["cache_creation_input_tokens"],
                    "cache_read_input_tokens": token_usage["cache_read_input_tokens"],
                    "total_tokens": token_usage["total_tokens"],
                    "functions_total": functions_total,
                    "functions_tested": functions_tested,
                    "function_coverage_pct": func_coverage,
                    "model": orchestrator.client.model,
                },
            })

        except Exception as e:
            return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/browse")
def browse():
    """浏览目录内容，限制在 BROWSE_ROOT 内。"""
    raw = request.args.get("path", "").strip()
    target = Path(raw).resolve() if raw else BROWSE_ROOT

    if not _is_within_browse_root(target):
        return jsonify({"success": False, "error": "访问路径超出允许范围"}), 403

    if not target.exists() or not target.is_dir():
        return jsonify({"success": False, "error": f"路径不存在: {target}"}), 400

    try:
        items = []
        for item in sorted(target.iterdir(), key=lambda x: (x.is_file(), x.name.lower())):
            if item.name.startswith(".") or item.name == "__pycache__":
                continue
            entry = {
                "name": item.name,
                "path": str(item),
                "is_dir": item.is_dir(),
                "is_py": item.is_file() and item.suffix == ".py",
                "is_cpp": item.is_file() and item.suffix.lower() in CPP_EXTENSIONS,
            }
            if item.is_file():
                entry["size"] = item.stat().st_size
            items.append(entry)

        parent = str(target.parent) if target != target.parent and _is_within_browse_root(target.parent) else None

        return jsonify({
            "success": True,
            "path": str(target),
            "parent": parent,
            "items": items,
        })
    except PermissionError:
        return jsonify({"success": False, "error": "权限不足，无法访问该目录"}), 403
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/read-file")
def read_file():
    """读取指定源文件内容，限制在 BROWSE_ROOT 内。"""
    raw = request.args.get("path", "").strip()
    if not raw:
        return jsonify({"success": False, "error": "path 参数不能为空"}), 400

    target = Path(raw).resolve()

    if not _is_within_browse_root(target):
        return jsonify({"success": False, "error": "访问路径超出允许范围"}), 403

    if not target.exists() or not target.is_file():
        return jsonify({"success": False, "error": "文件不存在"}), 404
    if target.suffix.lower() not in SUPPORTED_EXTENSIONS:
        return jsonify({"success": False, "error": f"不支持的文件类型: {target.suffix}"}), 400

    try:
        content = target.read_text(encoding="utf-8")
        return jsonify({
            "success": True,
            "content": content,
            "filename": target.name,
            "path": str(target),
        })
    except PermissionError:
        return jsonify({"success": False, "error": "权限不足，无法读取该文件"}), 403
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


# ─── 启动 ────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"
    print(f"[TestGenius] 服务启动: http://localhost:{port}")
    print(f"[TestGenius] API Key 已配置: {bool(os.environ.get('ANTHROPIC_API_KEY'))}")
    print(f"[TestGenius] 文件浏览根目录: {BROWSE_ROOT}")
    app.run(host="0.0.0.0", port=port, debug=debug)
