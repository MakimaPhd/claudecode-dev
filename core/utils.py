"""
公共工具函数
"""
import hashlib
from pathlib import Path


def clean_code_fences(code: str, lang_tags: tuple = ("python",)) -> str:
    """清理 markdown 代码块包裹"""
    code = code.strip()
    for tag in lang_tags:
        fence = f"```{tag}"
        if code.startswith(fence):
            code = code[len(fence):].lstrip("\n")
            break
    else:
        if code.startswith("```"):
            code = code[3:].lstrip("\n")
    if code.endswith("```"):
        code = code[:-3].rstrip()
    return code


def normalize_file_path(file_path: str) -> str:
    """规范化文件路径，失败时返回原值。"""
    if not file_path:
        return ""
    try:
        return str(Path(file_path).resolve())
    except Exception:
        return str(file_path)


def _read_attr(obj, key: str, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def build_function_signature(fn) -> str:
    """构造函数签名文本（用于展示和生成 function_id）。"""
    name = _read_attr(fn, "name", "") or ""
    params = _read_attr(fn, "params", []) or []
    rendered = []
    for p in params:
        p_name = _read_attr(p, "name", "") or ""
        p_type = _read_attr(p, "type", "") or ""
        p_default = _read_attr(p, "default", None)
        if p_type and p_name:
            token = f"{p_type} {p_name}"
        else:
            token = p_name or p_type
        if p_default not in (None, ""):
            token = f"{token}={p_default}" if token else str(p_default)
        rendered.append(token or "?")
    return f"{name}({', '.join(rendered)})"


def build_function_qualified_name(fn) -> str:
    """构造限定名，统一采用 namespace::class::name 格式。"""
    namespace = (_read_attr(fn, "namespace", "") or "").strip(":")
    class_name = (_read_attr(fn, "class_name", "") or "").strip()
    name = (_read_attr(fn, "name", "") or "").strip()
    parts = [p for p in (namespace, class_name, name) if p]
    return "::".join(parts) if parts else name


def build_function_id(fn, file_path: str = "") -> str:
    """
    构造稳定 function_id。
    同一文件中函数的 namespace/class/name/signature/line 组合不变时，ID 不变。
    """
    effective_path = normalize_file_path(file_path or _read_attr(fn, "file_path", "") or "")
    payload = "|".join([
        effective_path,
        _read_attr(fn, "namespace", "") or "",
        _read_attr(fn, "class_name", "") or "",
        _read_attr(fn, "name", "") or "",
        build_function_signature(fn),
        str(_read_attr(fn, "start_line", 0) or 0),
        str(_read_attr(fn, "end_line", 0) or 0),
    ])
    digest = hashlib.sha1(payload.encode("utf-8")).hexdigest()[:20]
    return f"fn_{digest}"
