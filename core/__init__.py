from .ast_parser import PythonASTParser, FunctionInfo
from .claude_client import ClaudeClient
from .test_writer import TestWriter
from .utils import clean_code_fences

# CppASTParser 依赖 tree_sitter_cpp，延迟导入避免环境缺包时阻塞其他模块
def __getattr__(name):
    if name == "CppASTParser":
        from .cpp_ast_parser import CppASTParser
        return CppASTParser
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = ["PythonASTParser", "FunctionInfo", "ClaudeClient", "TestWriter", "CppASTParser", "clean_code_fences"]
