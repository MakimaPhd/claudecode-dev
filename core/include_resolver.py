"""
Include 解析器 — 解析 #include 指令并定位实际文件
"""
from pathlib import Path
from typing import Optional
import re


class IncludeResolver:
    """解析 C/C++ #include 指令，定位头文件真实路径"""

    def __init__(self, include_paths: list[str] = None):
        self.include_paths = [Path(p) for p in (include_paths or [])]

    def resolve(self, include_directive: str, source_file: str) -> Optional[str]:
        """
        解析单条 #include 指令，返回绝对路径。
        - #include "foo.h" → 先搜索源文件目录，再搜索 include_paths
        - #include <Eigen/Dense> → 只搜索 include_paths
        """
        match = re.match(r'#include\s*([<"])(.+?)[>"]', include_directive.strip())
        if not match:
            return None

        bracket, path_str = match.group(1), match.group(2)
        source_dir = Path(source_file).parent

        search_dirs = []
        if bracket == '"':
            search_dirs.append(source_dir)
        search_dirs.extend(self.include_paths)

        for d in search_dirs:
            candidate = d / path_str
            if candidate.is_file():
                return str(candidate.resolve())
        return None

    def resolve_all(self, includes: list[str], source_file: str) -> dict[str, Optional[str]]:
        """批量解析，返回 {指令: 路径 或 None}"""
        return {inc: self.resolve(inc, source_file) for inc in includes}

    def build_dependency_graph(self, file_path: str, max_depth: int = 3) -> dict[str, list[str]]:
        """
        递归解析 include 依赖树（限制深度防止爆炸）
        返回 {file_path: [included_file_paths]}
        """
        graph = {}
        self._build_graph_recursive(file_path, graph, depth=0, max_depth=max_depth)
        return graph

    def _build_graph_recursive(self, file_path: str, graph: dict,
                               depth: int, max_depth: int):
        if depth >= max_depth or file_path in graph:
            return

        try:
            from core.cpp_ast_parser import CppASTParser
            parser = CppASTParser()
            _, includes = parser.parse_file(file_path)
        except Exception:
            return

        resolved = self.resolve_all(includes, file_path)
        deps = [v for v in resolved.values() if v]
        graph[file_path] = deps

        for dep in deps:
            self._build_graph_recursive(dep, graph, depth + 1, max_depth)


class DependencyContextBuilder:
    """为 Claude 构建依赖上下文（类型定义、基类声明等）"""

    def __init__(self, resolver: IncludeResolver):
        self.resolver = resolver

    def build_context(self, source_file: str, target_functions: list = None,
                      max_context_chars: int = 20000) -> str:
        """
        构建依赖上下文字符串：
        1. 解析目标文件的 includes
        2. 从 include 的头文件中提取类型定义、typedef、class 声明
        3. 只保留目标函数可能用到的类型
        4. 限制在 max_context_chars 以内
        """
        try:
            from core.cpp_ast_parser import CppASTParser
            parser = CppASTParser()
        except Exception:
            return ""

        _, includes = parser.parse_file(source_file)
        resolved = self.resolver.resolve_all(includes, source_file)

        context_parts = []
        total_chars = 0

        for inc_directive, inc_path in resolved.items():
            if not inc_path:
                continue
            try:
                content = Path(inc_path).read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue

            # 提取关键声明（typedef, class, struct, enum, using）
            summary = self._extract_declarations(content)
            if not summary:
                continue

            section = f"// From {inc_directive}\n{summary}"
            if total_chars + len(section) > max_context_chars:
                break
            context_parts.append(section)
            total_chars += len(section)

        if not context_parts:
            return ""
        return "## Dependency context (types from included headers):\n```cpp\n" + \
               "\n\n".join(context_parts) + "\n```"

    def _extract_declarations(self, content: str, max_lines: int = 50) -> str:
        """从头文件中提取关键声明（不含函数体）"""
        lines = content.split("\n")
        result = []
        in_comment = False

        for line in lines:
            stripped = line.strip()

            # 跳过多行注释
            if "/*" in stripped:
                in_comment = True
            if "*/" in stripped:
                in_comment = False
                continue
            if in_comment:
                continue

            # 保留关键声明
            if any(stripped.startswith(kw) for kw in
                   ("typedef ", "using ", "enum ", "struct ", "class ",
                    "template", "namespace ", "#define ")):
                result.append(line)
                if len(result) >= max_lines:
                    break

        return "\n".join(result)
