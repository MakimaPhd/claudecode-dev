"""
C++ 解析 Agent — 封装 CppASTParser
"""
from core.cpp_ast_parser import CppASTParser


class CppParserAgent:
    def __init__(self):
        self.parser = CppASTParser()

    def run(self, file_path: str) -> dict:
        """解析 C/C++ 文件，返回 {file, functions, includes}"""
        functions, includes = self.parser.parse_file(file_path)
        print(f"  [CppParserAgent] 解析完成: {len(functions)} 个函数, {len(includes)} 个 include")
        return {"file": file_path, "functions": functions, "includes": includes}
