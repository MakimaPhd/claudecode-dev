"""
Orchestrator Agent - 协调整个流程
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from core.claude_client import ClaudeClient
from core.test_writer import TestWriter
from agents.parser_agent import ParserAgent
from agents.generator_agent import GeneratorAgent
from agents.validator_agent import ValidatorAgent
from agents.cpp_generator_agent import CppGeneratorAgent, ALL_EXTENSIONS as CPP_EXTENSIONS
from agents.cpp_parser_agent import CppParserAgent


class OrchestratorAgent:
    def __init__(self, output_dir: str = "tests", max_workers: int = 5,
                 run_pytest: bool = False, include_paths: list = None):
        self.client = ClaudeClient()
        self.parser = ParserAgent()
        self.generator = GeneratorAgent(self.client)
        self.validator = ValidatorAgent()
        self.writer = TestWriter(output_dir)
        self.max_workers = max_workers
        self.run_pytest = run_pytest
        self.cpp_generator = CppGeneratorAgent(self.client)
        self.cpp_parser = CppParserAgent()
        self.include_paths = include_paths or []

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

        # 根据验证结果决定状态
        if not validation["syntax_ok"]:
            status = "error"
        elif validation["pytest_passed"] is False:
            status = "warning"
        else:
            status = "success"

        test_file = None
        if validation["final_code"]:
            test_file = self.writer.write(file_path, validation["final_code"])
            print(f"\n[Orchestrator] 测试文件已写入: {test_file}")

        summary = {
            "file": file_path,
            "status": status,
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

        # Phase 3: 批量生成（含依赖上下文）
        print(f"\n[Orchestrator] 为 {len(functions)} 个函数生成测试")
        dependency_context = ""
        if self.include_paths:
            try:
                from core.include_resolver import IncludeResolver, DependencyContextBuilder
                resolver = IncludeResolver(include_paths=self.include_paths)
                builder = DependencyContextBuilder(resolver)
                dependency_context = builder.build_context(file_path)
                if dependency_context:
                    print(f"[Orchestrator] 依赖上下文: {len(dependency_context)} 字符")
            except Exception as e:
                print(f"[Orchestrator] 依赖上下文构建失败: {e}")
        test_code = self.cpp_generator.run_batch(
            functions, file_path, includes=includes,
            dependency_context=dependency_context,
        )

        # Phase 4: 验证 + 条件写文件
        validation = self.validator.run_cpp(test_code, file_path, run_gtest=self.run_pytest,
                                            include_paths=self.include_paths)
        final_code = validation["final_code"]

        if not validation["syntax_ok"]:
            status = "error"
        else:
            status = "success"

        test_file = None
        if final_code:
            test_file = self.writer.write_cpp(file_path, final_code)
            print(f"\n[Orchestrator] 测试文件已写入: {test_file}")

        summary = {
            "file": file_path,
            "status": status,
            "test_file": test_file,
            "functions_processed": len(functions),
            "details": [
                {"function": f"{f.class_name + '.' if f.class_name else ''}{f.name}",
                 "syntax_ok": validation["syntax_ok"], "pytest_passed": validation["pytest_passed"]}
                for f in functions
            ],
        }
        self._print_summary(summary)
        return summary

    def run_directory(self, dir_path: str, function_filter: list = None) -> list[dict]:
        """并发处理目录下所有源文件（Python + C/C++）"""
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

        results = []
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = {
                executor.submit(self.run, str(f), function_filter): f
                for f in source_files
            }
            for future in as_completed(futures):
                src = futures[future]
                try:
                    results.append(future.result())
                except Exception as e:
                    print(f"[Orchestrator] 处理失败: {src} - {e}")
                    results.append({"file": str(src), "status": "error", "reason": str(e)})
        return results

    def _print_summary(self, summary: dict):
        print(f"\n{'='*60}")
        print(f"[Orchestrator] 处理完成 (状态: {summary['status']})")
        print(f"  处理函数数: {summary['functions_processed']}")
        details = summary['details']
        syntax_ok_count = sum(1 for d in details if d.get('syntax_ok'))
        pytest_passed_count = sum(1 for d in details if d.get('pytest_passed') is True)
        pytest_skipped = all(d.get('pytest_passed') is None for d in details)
        print(f"  语法通过: {syntax_ok_count}/{len(details)}")
        if pytest_skipped:
            print(f"  pytest: 未执行")
        else:
            print(f"  pytest 通过: {pytest_passed_count}/{len(details)}")
        print(f"  测试文件: {summary.get('test_file', 'N/A')}")
        print(f"{'='*60}\n")
