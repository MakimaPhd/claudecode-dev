"""
Parser Agent - 负责调用 AST 解析，返回结构化函数信息
"""
import json
from core.ast_parser import PythonASTParser, FunctionInfo


class ParserAgent:
    def __init__(self):
        self.parser = PythonASTParser()

    def run(self, file_path: str) -> dict:
        """
        解析文件，返回：
        {
          "file": str,
          "functions": [FunctionInfo...],
          "imports": [str...]
        }
        """
        print(f"  [ParserAgent] 解析文件: {file_path}")
        functions, imports = self.parser.parse_file(file_path)
        print(f"  [ParserAgent] 发现 {len(functions)} 个函数/方法")
        return {
            "file": file_path,
            "functions": functions,
            "imports": imports,
        }
