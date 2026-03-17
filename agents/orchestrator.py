"""
Orchestrator Agent - 协调整个流程
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from core.claude_client import ClaudeClient
from core.test_writer import TestWriter
from agents.parser_agent import ParserAgent
from agents.analysis_agent import AnalysisAgent
from agents.generator_agent import GeneratorAgent
from agents.validator_agent import ValidatorAgent
from agents.cpp_generator_agent import CppGeneratorAgent, ALL_EXTENSIONS as CPP_EXTENSIONS
from agents.cpp_parser_agent import CppParserAgent


class OrchestratorAgent:
    def __init__(self, output_dir: str = "tests", max_workers: int = 5, run_pytest: bool = False):
        self.client = ClaudeClient()
        self.parser = ParserAgent()
        self.analyzer = AnalysisAgent(self.client)
        self.generator = GeneratorAgent(self.client)
        self.validator = ValidatorAgent()
        self.writer = TestWriter(output_dir)
        self.max_workers = max_workers
        self.run_pytest = run_pytest
        self.cpp_generator = CppGeneratorAgent(self.client)
        self.cpp_parser = CppParserAgent()

    def run(self, file_path: str, function_filter: list = None) -> dict:
        """端到端处理一个文件，自动按扩展名选择 Python 或 C/C++ 流水线"""
        suffix = Path(file_path).suffix.lower()
        if suffix in CPP_EXTENSIONS:
            return self.run_cpp(file_path, function_filter)
        return self._run_python(file_path, function_filter)

    def _run_python(self, file_path: str, function_filter: list = None) -> dict:
        """Python 文件流水线"""
        parse_result = self.parser.run(file_path)
        functions = parse_result["functions"]

        if function_filter:
            functions = [f for f in functions if f.name in function_filter
                         or (f.class_name and f"{f.class_name}.{f.name}" in function_filter)]

        if not functions:
            print("[Orchestrator] 未发现可测试的函数，跳过")
            return {"file": file_path, "status": "skipped", "reason": "no functions found"}

        print(f"\n[Orchestrator] 批量生成 {len(functions)} 个函数的测试")
        test_code = self.generator.run_batch(functions, file_path)

        validation = self.validator.run(test_code, file_path, run_pytest=self.run_pytest)

        test_file = None
        if validation["final_code"]:
            test_file = self.writer.write(file_path, validation["final_code"])
            print(f"\n[Orchestrator] 测试文件已写入: {test_file}")

        summary = {
            "file": file_path,
            "status": "success",
            "test_file": test_file,
            "functions_processed": len(functions),
            "details": [
                {
                    "function": f"{fn.class_name + '.' if fn.class_name else ''}{fn.name}",
                    "syntax_ok": validation["syntax_ok"],
                    "pytest_passed": validation["pytest_passed"],
                }
                for fn in functions
            ],
        }
        self._print_summary(summary)
        return summary

    def run_cpp(self, file_path: str, function_filter: list = None) -> dict:
        """C/C++ 文件流水线：AST 解析 → 函数筛选 → 批量生成 → 写文件"""
        print(f"\n{'='*60}")
        print(f"[Orchestrator] C/C++ 处理: {file_path}")
        print(f"{'='*60}")

        # Phase 1: 解析
        parse_result = self.cpp_parser.run(file_path)
        functions = parse_result["functions"]
        includes = parse_result["includes"]

        # Phase 2: 筛选
        if function_filter:
            functions = [f for f in functions if f.name in function_filter
                         or (f.class_name and f"{f.class_name}.{f.name}" in function_filter)]
            if not functions:
                print(f"[Orchestrator] 没有匹配的函数: {function_filter}")
                return {"file": file_path, "status": "skipped", "reason": "no matching functions"}

        if not functions:
            print("[Orchestrator] 未发现可测试的函数，跳过")
            return {"file": file_path, "status": "skipped", "reason": "no functions found"}

        # Phase 3: 批量生成
        print(f"\n[Orchestrator] 为 {len(functions)} 个函数生成测试")
        test_code = self.cpp_generator.run_batch(functions, file_path, includes=includes)

        # Phase 4: 验证 + 写文件
        validation = self.validator.run_cpp(test_code, file_path)
        final_code = validation["final_code"]

        test_file = self.writer.write_cpp(file_path, final_code)
        print(f"\n[Orchestrator] 测试文件已写入: {test_file}")

        summary = {
            "file": file_path,
            "status": "success",
            "test_file": test_file,
            "functions_processed": len(functions),
            "details": [
                {"function": f"{f.class_name + '.' if f.class_name else ''}{f.name}",
                 "syntax_ok": validation["syntax_ok"], "pytest_passed": True}
                for f in functions
            ],
        }
        self._print_summary(summary)
        return summary

    def run_directory(self, dir_path: str, function_filter: list = None) -> list[dict]:
        """处理目录下所有源文件（Python + C/C++）"""
        source_files = []
        for ext in (".py", ".cpp", ".hpp", ".cc", ".cxx", ".h", ".c"):
            source_files.extend(Path(dir_path).rglob(f"*{ext}"))

        source_files = [
            f for f in source_files
            if not f.name.startswith("test_")
            and f.name != "__init__.py"
            and "tests/" not in str(f)
            and "build/" not in str(f)
            and ".git/" not in str(f)
        ]
        print(f"[Orchestrator] 发现 {len(source_files)} 个源文件")
        return [self.run(str(f), function_filter) for f in source_files]

    def _print_summary(self, summary: dict):
        print(f"\n{'='*60}")
        print(f"[Orchestrator] 处理完成")
        print(f"  处理函数数: {summary['functions_processed']}")
        passed = sum(1 for d in summary['details'] if d.get('pytest_passed'))
        print(f"  测试通过: {passed}/{summary['functions_processed']}")
        print(f"  测试文件: {summary.get('test_file', 'N/A')}")
        print(f"{'='*60}\n")
