"""
Tree-sitter AST 解析层 - 提取 Python 函数信息
"""
import re
from dataclasses import dataclass, field
from typing import Optional
from tree_sitter import Language, Parser
import tree_sitter_python as tspython


@dataclass
class FunctionInfo:
    name: str
    params: list[dict]          # [{"name": "x", "type": "int", "default": None}]
    return_type: Optional[str]
    docstring: Optional[str]
    body_source: str
    class_name: Optional[str]   # 所属类名，None 表示模块级函数
    decorators: list[str]
    start_line: int
    end_line: int
    imports: list[str] = field(default_factory=list)
    # C++ 扩展字段
    namespace: Optional[str] = None              # e.g. "Eigen::internal"
    template_params: list[str] = field(default_factory=list)  # e.g. ["typename Derived"]
    is_header_only: bool = False                 # True = 在头文件中定义（inline/template）
    access_specifier: Optional[str] = None       # "public" / "protected" / "private"
    file_path: Optional[str] = None              # 源文件绝对路径


class PythonASTParser:
    def __init__(self):
        PY_LANGUAGE = Language(tspython.language())
        self.parser = Parser(PY_LANGUAGE)
        self.language = PY_LANGUAGE

    def parse_file(self, file_path: str) -> tuple[list[FunctionInfo], list[str]]:
        """解析文件，返回 (函数列表, import列表)"""
        with open(file_path, "r", encoding="utf-8") as f:
            source = f.read()
        return self.parse_source(source)

    def parse_source(self, source: str) -> tuple[list[FunctionInfo], list[str]]:
        source_bytes = source.encode("utf-8")
        tree = self.parser.parse(source_bytes)
        root = tree.root_node

        imports = self._extract_imports(root, source_bytes)
        functions = self._extract_functions(root, source_bytes, class_name=None)

        # 提取类中的方法
        for class_node in self._query_nodes(root, "class_definition"):
            class_name = self._get_node_text(
                class_node.child_by_field_name("name"), source_bytes
            )
            methods = self._extract_functions(class_node, source_bytes, class_name=class_name)
            functions.extend(methods)

        # 注入 imports 到每个函数
        for fn in functions:
            fn.imports = imports

        return functions, imports

    def _extract_imports(self, root, source_bytes: bytes) -> list[str]:
        imports = []
        for node in self._query_nodes(root, "import_statement"):
            imports.append(self._get_node_text(node, source_bytes))
        for node in self._query_nodes(root, "import_from_statement"):
            imports.append(self._get_node_text(node, source_bytes))
        return imports

    def _extract_functions(self, parent_node, source_bytes: bytes, class_name: Optional[str]) -> list[FunctionInfo]:
        functions = []
        for node in self._query_nodes(parent_node, "function_definition", depth=1):
            fn = self._parse_function_node(node, source_bytes, class_name)
            if fn:
                functions.append(fn)
        return functions

    def _parse_function_node(self, node, source_bytes: bytes, class_name: Optional[str]) -> Optional[FunctionInfo]:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return None
        name = self._get_node_text(name_node, source_bytes)

        # 参数
        params = self._extract_params(node, source_bytes)

        # 返回类型
        return_type = None
        ret_node = node.child_by_field_name("return_type")
        if ret_node:
            return_type = self._get_node_text(ret_node, source_bytes).lstrip("->").strip()

        # 函数体源码
        body_node = node.child_by_field_name("body")
        body_source = self._get_node_text(body_node, source_bytes) if body_node else ""

        # docstring
        docstring = self._extract_docstring(body_node, source_bytes)

        # 装饰器：只收集紧邻函数定义之前的连续 decorator 节点
        decorators = []
        if node.parent:
            siblings = node.parent.children
            node_idx = None
            for i, sib in enumerate(siblings):
                if sib.id == node.id:
                    node_idx = i
                    break
            if node_idx is not None:
                for i in range(node_idx - 1, -1, -1):
                    if siblings[i].type == "decorator":
                        decorators.insert(0, self._get_node_text(siblings[i], source_bytes))
                    else:
                        break

        return FunctionInfo(
            name=name,
            params=params,
            return_type=return_type,
            docstring=docstring,
            body_source=body_source,
            class_name=class_name,
            decorators=decorators,
            start_line=node.start_point[0] + 1,
            end_line=node.end_point[0] + 1,
        )

    def _extract_params(self, func_node, source_bytes: bytes) -> list[dict]:
        params = []
        params_node = func_node.child_by_field_name("parameters")
        if not params_node:
            return params

        for child in params_node.children:
            if child.type in ("identifier",):
                name = self._get_node_text(child, source_bytes)
                if name != "self" and name != "cls":
                    params.append({"name": name, "type": None, "default": None})

            elif child.type == "typed_parameter":
                name = None
                type_hint = None
                default = None
                for subchild in child.children:
                    if subchild.type == "identifier" and name is None:
                        name = self._get_node_text(subchild, source_bytes)
                    elif subchild.type == "type":
                        type_hint = self._get_node_text(subchild, source_bytes)
                if name and name not in ("self", "cls"):
                    params.append({"name": name, "type": type_hint, "default": default})

            elif child.type == "default_parameter":
                parts = self._get_node_text(child, source_bytes).split("=", 1)
                name = parts[0].strip()
                default = parts[1].strip() if len(parts) > 1 else None
                if name not in ("self", "cls"):
                    params.append({"name": name, "type": None, "default": default})

            elif child.type == "typed_default_parameter":
                name = None
                type_hint = None
                default = None
                raw = self._get_node_text(child, source_bytes)
                # name: type = default
                m = re.match(r"(\w+)\s*:\s*([^=]+)\s*=\s*(.+)", raw)
                if m:
                    name, type_hint, default = m.group(1), m.group(2).strip(), m.group(3).strip()
                if name and name not in ("self", "cls"):
                    params.append({"name": name, "type": type_hint, "default": default})

        return params

    def _extract_docstring(self, body_node, source_bytes: bytes) -> Optional[str]:
        if not body_node:
            return None
        for child in body_node.children:
            if child.type == "expression_statement":
                for sub in child.children:
                    if sub.type == "string":
                        raw = self._get_node_text(sub, source_bytes)
                        return raw.strip('"""').strip("'''").strip()
        return None

    def _query_nodes(self, root, node_type: str, depth: int = None):
        """递归查找指定类型节点"""
        results = []
        self._walk(root, node_type, results, current_depth=0, max_depth=depth)
        return results

    def _walk(self, node, node_type: str, results: list, current_depth: int, max_depth: Optional[int]):
        for child in node.children:
            if child.type == node_type:
                results.append(child)
                if max_depth is None:
                    self._walk(child, node_type, results, current_depth + 1, max_depth)
            elif max_depth is None or current_depth < max_depth:
                self._walk(child, node_type, results, current_depth + 1, max_depth)

    def _get_node_text(self, node, source_bytes: bytes) -> str:
        if node is None:
            return ""
        return source_bytes[node.start_byte:node.end_byte].decode("utf-8")
