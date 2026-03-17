"""
Tree-sitter AST 解析层 - 提取 C/C++ 函数信息
"""
from pathlib import Path
from typing import Optional
from tree_sitter import Language, Parser
import tree_sitter_cpp as tscpp
from .ast_parser import FunctionInfo
from .cache import ParseCache

# Eigen 等库常见的宏，tree-sitter 会把它们解析为 type_identifier 或产生 ERROR
KNOWN_MACROS = {
    "EIGEN_DEVICE_FUNC", "EIGEN_STRONG_INLINE", "EIGEN_CONSTEXPR",
    "EIGEN_DEPRECATED", "EIGEN_MAKE_ALIGNED_OPERATOR_NEW",
    "EIGEN_ALWAYS_INLINE", "EIGEN_DONT_INLINE",
    "API_EXPORT", "API_IMPORT", "DLL_EXPORT", "DLL_IMPORT",
    "__attribute__", "__declspec", "Q_INVOKABLE", "Q_DECL_OVERRIDE",
    "FORCEINLINE", "__forceinline",
}

# 需要跳过的修饰符节点类型
_SKIP_TYPES = {"storage_class_specifier", "type_qualifier", "virtual",
               "explicit", "friend", "ERROR"}


class CppASTParser:
    def __init__(self):
        CPP_LANGUAGE = Language(tscpp.language())
        self.parser = Parser(CPP_LANGUAGE)
        self._cache = ParseCache()

    # ── 公开接口 ──────────────────────────────────────────────────────

    def parse_file(self, file_path: str) -> tuple[list[FunctionInfo], list[str]]:
        """解析 C/C++ 文件，返回 (函数列表, include列表)，支持缓存"""
        # 缓存命中
        cached = self._cache.get(file_path)
        if cached:
            return cached

        path = Path(file_path)
        source = path.read_text(encoding="utf-8", errors="replace")
        functions, includes = self.parse_source(source, file_path)
        is_header = path.suffix.lower() in (".h", ".hpp", ".hxx")
        for fn in functions:
            fn.file_path = str(path.resolve())
            if is_header:
                fn.is_header_only = True

        # 存入缓存
        self._cache.put(file_path, (functions, includes))
        return functions, includes

    def parse_source(self, source: str, file_path: str = "") -> tuple[list[FunctionInfo], list[str]]:
        """解析源码字符串"""
        source_bytes = source.encode("utf-8")
        tree = self.parser.parse(source_bytes)
        root = tree.root_node
        includes = self._extract_includes(root, source_bytes)
        functions = self._extract_functions_recursive(root, source_bytes)
        return functions, includes

    # ── Include 提取 ─────────────────────────────────────────────────

    def _extract_includes(self, root, source_bytes: bytes) -> list[str]:
        includes = []
        self._collect_includes(root, source_bytes, includes)
        return includes

    def _collect_includes(self, node, source_bytes: bytes, includes: list):
        """递归收集所有 #include（包括 #ifdef 内部的）"""
        for child in node.children:
            if child.type == "preproc_include":
                includes.append(self._text(child, source_bytes))
            elif child.type in ("preproc_ifdef", "preproc_ifndef",
                                "preproc_if", "preproc_else",
                                "preproc_elif", "translation_unit"):
                self._collect_includes(child, source_bytes, includes)

    # ── 递归函数提取 ─────────────────────────────────────────────────

    def _extract_functions_recursive(self, node, source_bytes: bytes,
                                     namespace: str = "",
                                     class_name: str = None,
                                     access: str = "public",
                                     outer_template_params: list = None) -> list[FunctionInfo]:
        results = []
        children = node.children if node.children else []
        current_access = access

        for child in children:
            # 预处理块（#ifndef / #ifdef / #if）— 进入内部继续搜索
            if child.type in ("preproc_ifdef", "preproc_ifndef",
                              "preproc_if", "preproc_else", "preproc_elif"):
                results.extend(self._extract_functions_recursive(
                    child, source_bytes, namespace=namespace,
                    class_name=class_name, access=current_access,
                    outer_template_params=outer_template_params))
                continue
            # 命名空间
            if child.type == "namespace_definition":
                ns_name = ""
                ns_body = None
                for sub in child.children:
                    if sub.type == "namespace_identifier":
                        ns_name = self._text(sub, source_bytes)
                    elif sub.type == "declaration_list":
                        ns_body = sub
                if ns_body:
                    full_ns = f"{namespace}::{ns_name}" if namespace else ns_name
                    results.extend(self._extract_functions_recursive(
                        ns_body, source_bytes, namespace=full_ns,
                        class_name=class_name, access=current_access))

            # 模板声明
            elif child.type == "template_declaration":
                tparams = self._get_template_params(child, source_bytes)
                inner = self._get_template_inner(child)
                if inner:
                    if inner.type == "class_specifier":
                        results.extend(self._process_class(
                            inner, source_bytes, namespace, tparams))
                    elif inner.type == "function_definition":
                        fn = self._parse_function_node(
                            inner, source_bytes, namespace, class_name,
                            current_access, tparams)
                        if fn:
                            results.append(fn)
                    elif inner.type == "declaration":
                        fn = self._parse_declaration_node(
                            inner, source_bytes, namespace, class_name,
                            current_access, tparams)
                        if fn:
                            results.append(fn)

            # 类定义（非模板）
            elif child.type == "class_specifier":
                results.extend(self._process_class(
                    child, source_bytes, namespace, outer_template_params or []))

            # 普通函数定义
            elif child.type == "function_definition":
                fn = self._parse_function_node(
                    child, source_bytes, namespace, class_name,
                    current_access, outer_template_params or [])
                if fn:
                    results.append(fn)

            # 函数声明（无函数体）
            elif child.type in ("declaration", "field_declaration"):
                fn = self._parse_declaration_node(
                    child, source_bytes, namespace, class_name,
                    current_access, outer_template_params or [])
                if fn:
                    results.append(fn)

            # 访问控制符
            elif child.type == "access_specifier":
                current_access = self._text(child, source_bytes).rstrip(":")

        return results

    # ── 类处理 ───────────────────────────────────────────────────────

    def _process_class(self, class_node, source_bytes: bytes,
                       namespace: str, template_params: list) -> list[FunctionInfo]:
        cls_name = None
        body = None
        for sub in class_node.children:
            if sub.type == "type_identifier":
                cls_name = self._text(sub, source_bytes)
            elif sub.type == "field_declaration_list":
                body = sub
        if not body or not cls_name:
            return []
        return self._extract_functions_recursive(
            body, source_bytes, namespace=namespace,
            class_name=cls_name, access="private" if self._is_struct(class_node) is False else "public",
            outer_template_params=template_params)

    def _is_struct(self, class_node) -> bool:
        for child in class_node.children:
            if child.type == "struct":
                return True
            if child.type == "class":
                return False
        return False

    # ── 函数定义解析 ─────────────────────────────────────────────────

    def _parse_function_node(self, node, source_bytes: bytes,
                             namespace: str, class_name: str,
                             access: str, template_params: list) -> Optional[FunctionInfo]:
        declarator = None
        body_node = None
        for child in node.children:
            if child.type == "function_declarator":
                declarator = child
            elif child.type == "compound_statement":
                body_node = child

        if not declarator:
            return None

        name = self._get_func_name(declarator, source_bytes)
        if not name:
            return None

        params = self._extract_params(declarator, source_bytes)
        return_type = self._get_return_type(node, source_bytes)
        body_source = self._text(body_node, source_bytes) if body_node else ""
        docstring = self._extract_docstring(node, source_bytes)

        return FunctionInfo(
            name=name,
            params=params,
            return_type=return_type,
            docstring=docstring,
            body_source=body_source,
            class_name=class_name,
            decorators=[],
            start_line=node.start_point[0] + 1,
            end_line=node.end_point[0] + 1,
            namespace=namespace or None,
            template_params=list(template_params) if template_params else [],
            access_specifier=access,
        )

    # ── 函数声明解析（无body）────────────────────────────────────────

    def _parse_declaration_node(self, node, source_bytes: bytes,
                                namespace: str, class_name: str,
                                access: str, template_params: list) -> Optional[FunctionInfo]:
        """解析函数声明（field_declaration 或 declaration 中含 function_declarator）"""
        declarator = self._find_descendant(node, "function_declarator")
        if not declarator:
            return None

        name = self._get_func_name(declarator, source_bytes)
        if not name:
            return None

        params = self._extract_params(declarator, source_bytes)
        return_type = self._get_return_type(node, source_bytes)
        docstring = self._extract_docstring(node, source_bytes)

        return FunctionInfo(
            name=name,
            params=params,
            return_type=return_type,
            docstring=docstring,
            body_source="",
            class_name=class_name,
            decorators=[],
            start_line=node.start_point[0] + 1,
            end_line=node.end_point[0] + 1,
            namespace=namespace or None,
            template_params=list(template_params) if template_params else [],
            access_specifier=access,
        )

    # ── 辅助方法 ─────────────────────────────────────────────────────

    def _get_func_name(self, declarator, source_bytes: bytes) -> Optional[str]:
        for child in declarator.children:
            if child.type in ("identifier", "field_identifier"):
                return self._text(child, source_bytes)
            if child.type == "destructor_name":
                return "~" + self._text(child, source_bytes).lstrip("~")
            if child.type == "operator_name":
                return self._text(child, source_bytes)
            if child.type == "qualified_identifier":
                return self._text(child, source_bytes)
        return None

    def _get_return_type(self, func_node, source_bytes: bytes) -> Optional[str]:
        """提取函数返回类型（跳过宏、修饰符等）"""
        parts = []
        for child in func_node.children:
            if child.type in ("function_declarator", "compound_statement"):
                break
            text = self._text(child, source_bytes)
            # 跳过已知宏
            if text in KNOWN_MACROS:
                continue
            # 跳过存储修饰符
            if child.type in ("storage_class_specifier", "virtual",
                              "explicit", "friend"):
                continue
            # ERROR 节点可能包含被宏干扰的实际类型
            if child.type == "ERROR":
                for sub in child.children:
                    t = self._text(sub, source_bytes)
                    if t not in KNOWN_MACROS:
                        parts.append(t)
                continue
            # 类型限定符保留
            if child.type == "type_qualifier":
                parts.append(text)
                continue
            # 实际类型节点
            if child.type in ("primitive_type", "type_identifier",
                              "template_type", "qualified_identifier",
                              "sized_type_specifier", "auto",
                              "dependent_type"):
                parts.append(text)
            elif child.type == "reference_declarator":
                parts.append(text)

        # 如果 tree-sitter 没有产生类型节点（宏干扰），从源码文本回退提取
        if not parts:
            return self._fallback_return_type(func_node, source_bytes)
        return " ".join(parts)

    def _fallback_return_type(self, func_node, source_bytes: bytes) -> Optional[str]:
        """当 tree-sitter 无法正确解析返回类型时，从前一个兄弟节点或源码文本中提取"""
        skip_words = KNOWN_MACROS | {"inline", "static", "virtual", "explicit",
                                     "friend", "constexpr", "consteval", "const"}

        # 策略1: 检查前一个兄弟节点是否是被拆分的类型声明
        if func_node.parent:
            siblings = func_node.parent.children
            for i, s in enumerate(siblings):
                if s.id == func_node.id and i > 0:
                    prev = siblings[i - 1]
                    if prev.type in ("field_declaration", "declaration"):
                        prev_text = self._text(prev, source_bytes).rstrip(";").strip()
                        tokens = prev_text.split()
                        result = [t for t in tokens if t not in skip_words]
                        if result:
                            return " ".join(result)
                    break

        # 策略2: 从函数节点自身的文本前缀提取
        decl = None
        for child in func_node.children:
            if child.type == "function_declarator":
                decl = child
                break
        if not decl:
            return None
        prefix = source_bytes[func_node.start_byte:decl.start_byte].decode("utf-8").strip()
        if not prefix:
            return None
        tokens = prefix.split()
        result = [t for t in tokens if t not in skip_words]
        return " ".join(result) if result else None

    def _extract_params(self, declarator, source_bytes: bytes) -> list[dict]:
        params = []
        param_list = None
        for child in declarator.children:
            if child.type == "parameter_list":
                param_list = child
                break
        if not param_list:
            return params

        for child in param_list.children:
            if child.type == "parameter_declaration":
                p = self._parse_parameter(child, source_bytes)
                if p:
                    params.append(p)
            elif child.type == "optional_parameter_declaration":
                p = self._parse_parameter(child, source_bytes)
                if p:
                    params.append(p)
            elif child.type == "variadic_parameter_declaration":
                params.append({"name": "...", "type": "...", "default": None})
        return params

    def _parse_parameter(self, param_node, source_bytes: bytes) -> Optional[dict]:
        """解析参数声明: const Type& name = default"""
        full_text = self._text(param_node, source_bytes).strip()
        if not full_text or full_text == "void":
            return None

        # 提取默认值
        default_val = None
        declarator = None
        type_parts = []

        for child in param_node.children:
            if child.type == "identifier":
                declarator = self._text(child, source_bytes)
            elif child.type in ("pointer_declarator", "reference_declarator",
                                "array_declarator"):
                declarator = self._text(child, source_bytes)
            elif child.type == "init_declarator":
                # name = default
                text = self._text(child, source_bytes)
                if "=" in text:
                    parts = text.split("=", 1)
                    declarator = parts[0].strip()
                    default_val = parts[1].strip()
                else:
                    declarator = text
            elif child.type in ("primitive_type", "type_identifier",
                                "template_type", "qualified_identifier",
                                "sized_type_specifier", "type_qualifier",
                                "auto"):
                type_parts.append(self._text(child, source_bytes))
            elif child.type == "abstract_reference_declarator":
                type_parts.append("&")
            elif child.type == "abstract_pointer_declarator":
                type_parts.append("*")

        param_type = " ".join(type_parts) if type_parts else None

        # 如果没找到名字，整个就是类型（如纯声明 void foo(int)）
        if not declarator:
            return {"name": "", "type": param_type or full_text, "default": default_val}

        # 清理名字中的 & 和 *
        name = declarator.lstrip("&*").strip()
        if not name:
            name = ""

        return {"name": name, "type": param_type, "default": default_val}

    def _extract_docstring(self, node, source_bytes: bytes) -> Optional[str]:
        """提取函数前的注释作为文档"""
        if not node.parent:
            return None
        siblings = node.parent.children
        idx = None
        for i, s in enumerate(siblings):
            if s.id == node.id:
                idx = i
                break
        if idx is None or idx == 0:
            return None

        comments = []
        for i in range(idx - 1, -1, -1):
            sib = siblings[i]
            if sib.type == "comment":
                comments.insert(0, self._text(sib, source_bytes))
            else:
                break
        if comments:
            return "\n".join(comments)
        return None

    def _get_template_params(self, template_node, source_bytes: bytes) -> list[str]:
        for child in template_node.children:
            if child.type == "template_parameter_list":
                params = []
                for sub in child.children:
                    if sub.type in ("type_parameter_declaration",
                                    "parameter_declaration",
                                    "optional_type_parameter_declaration",
                                    "variadic_type_parameter_declaration"):
                        params.append(self._text(sub, source_bytes))
                return params
        return []

    def _get_template_inner(self, template_node):
        for child in template_node.children:
            if child.type in ("class_specifier", "function_definition",
                              "declaration", "struct_specifier"):
                return child
        return None

    def _find_descendant(self, node, target_type: str):
        """查找第一个匹配类型的后代节点（BFS）"""
        queue = list(node.children)
        while queue:
            current = queue.pop(0)
            if current.type == target_type:
                return current
            queue.extend(current.children)
        return None

    def _text(self, node, source_bytes: bytes) -> str:
        if node is None:
            return ""
        return source_bytes[node.start_byte:node.end_byte].decode("utf-8")
