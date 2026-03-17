"""
TestGenius Flask Web Server
提供 HTTP API，让浏览器前端能够调用 TestGenius 的静态分析和测试生成功能。
"""
import os
import sys
import tempfile
import traceback
from pathlib import Path

# 加载 .env 文件（如果存在）
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from flask import Flask, request, jsonify, send_from_directory, Response
from flask_cors import CORS

# 将项目根目录加入 sys.path
PROJECT_ROOT = Path(__file__).parent
sys.path.insert(0, str(PROJECT_ROOT))

from core.ast_parser import PythonASTParser
from agents.orchestrator import OrchestratorAgent
from agents.cpp_generator_agent import ALL_EXTENSIONS as CPP_EXTENSIONS

# 所有支持的源文件扩展名
SUPPORTED_EXTENSIONS = {".py"} | CPP_EXTENSIONS

app = Flask(__name__, template_folder="templates", static_folder="templates")
CORS(app)  # 允许 file:// 及任意 origin 访问（本地开发用）


# ─── 工具函数 ────────────────────────────────────────────────────────────────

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
    return send_from_directory("templates", "index.html")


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
    """
    dry-run 分析：仅解析代码，返回函数列表，不调用 Claude。

    请求体 (JSON):
        code     - Python 源代码字符串
        filename - 可选，文件名（仅用于展示）

    响应 (JSON):
        success   - bool
        functions - list[FunctionInfo dict]
        imports   - list[str]
        error     - str (仅失败时)
    """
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
        return jsonify({
            "success": False,
            "error": str(e),
            "traceback": traceback.format_exc(),
        }), 500


@app.route("/api/generate", methods=["POST"])
def generate():
    """
    完整流程：解析 → 分析 → 生成 → 验证，返回生成的测试代码。

    请求体 (JSON):
        code     - Python 源代码字符串
        filename - 可选，文件名（默认 sample.py）
        workers  - 可选，并发数（默认 5，范围 1-10）

    响应 (JSON):
        success   - bool
        test_code - str，生成的测试代码
        functions - list[FunctionInfo dict]
        stats     - {total, passed, failed}
        error     - str (仅失败时)
    """
    data = request.get_json(force=True, silent=True) or {}
    code = data.get("code", "").strip()
    filename = data.get("filename", "sample.py") or "sample.py"
    workers = int(data.get("workers", 5))
    workers = max(1, min(10, workers))  # 限制范围 1-10

    if not code:
        return jsonify({"success": False, "error": "代码不能为空"}), 400

    # 安全起见，确保文件名合法
    filename = Path(filename).name  # 去掉任何路径前缀
    suffix = Path(filename).suffix.lower()
    if not suffix:
        filename += ".py"
        suffix = ".py"
    if suffix not in SUPPORTED_EXTENSIONS:
        filename = Path(filename).stem + ".py"
        suffix = ".py"

    is_cpp = suffix in CPP_EXTENSIONS

    # 使用临时目录存放输入文件，测试文件输出到项目 ./tests 目录
    TESTS_DIR = PROJECT_ROOT / "tests"
    TESTS_DIR.mkdir(exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="testgenius_") as tmpdir:
        tmpdir_path = Path(tmpdir)

        # 写入源代码到临时文件
        src_file = tmpdir_path / filename
        src_file.write_text(code, encoding="utf-8")

        try:
            orchestrator = OrchestratorAgent(
                output_dir=str(TESTS_DIR),
                max_workers=workers,
            )
            result = orchestrator.run(str(src_file))

            # 读取生成的测试文件
            test_code = ""
            if result.get("test_file"):
                test_code = _read_test_file(result["test_file"])

            # 对 Python 文件额外返回函数列表
            functions = []
            if not is_cpp:
                try:
                    parser = PythonASTParser()
                    fns, _ = parser.parse_source(code)
                    functions = [_function_info_to_dict(fn) for fn in fns]
                except Exception:
                    pass

            details = result.get("details", [])
            passed = sum(1 for d in details if d.get("pytest_passed"))
            failed = len(details) - passed

            return jsonify({
                "success": True,
                "test_code": test_code,
                "functions": functions,
                "lang": "cpp" if is_cpp else "python",
                "stats": {
                    "total": len(details),
                    "passed": passed,
                    "failed": failed,
                },
                "details": details,
            })

        except Exception as e:
            return jsonify({
                "success": False,
                "error": str(e),
                "traceback": traceback.format_exc(),
            }), 500


@app.route("/api/browse")
def browse():
    """
    浏览目录内容，返回子目录和 .py 文件列表。

    查询参数:
        path - 要浏览的目录路径（默认: 服务器当前工作目录）

    响应 (JSON):
        success - bool
        path    - 当前目录绝对路径
        parent  - 父目录路径（根目录时为 null）
        items   - [{name, path, is_dir, is_py, size}]
    """
    raw = request.args.get("path", "").strip()
    target = Path(raw).resolve() if raw else Path.cwd()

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

        return jsonify({
            "success": True,
            "path": str(target),
            "parent": str(target.parent) if target != target.parent else None,
            "items": items,
        })
    except PermissionError:
        return jsonify({"success": False, "error": "权限不足，无法访问该目录"}), 403
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/read-file")
def read_file():
    """
    读取指定 .py 文件内容。

    查询参数:
        path - 文件绝对路径

    响应 (JSON):
        success  - bool
        content  - 文件文本内容
        filename - 文件名
        path     - 绝对路径
    """
    raw = request.args.get("path", "").strip()
    if not raw:
        return jsonify({"success": False, "error": "path 参数不能为空"}), 400

    target = Path(raw).resolve()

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
    app.run(host="0.0.0.0", port=port, debug=debug)
