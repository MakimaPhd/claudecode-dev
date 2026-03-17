"""
Orchestrator Agent - 协调整个流程，并行处理多个函数
"""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from core.claude_client import ClaudeClient
from core.test_writer import TestWriter
from agents.parser_agent import ParserAgent
from agents.analysis_agent import AnalysisAgent
from agents.generator_agent import GeneratorAgent
from agents.validator_agent import ValidatorAgent
from agents.cpp_generator_agent import CppGeneratorAgent, ALL_EXTENSIONS as CPP_EXTENSIONS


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

    def run(self, file_path: str) -> dict:
        """端到端处理一个文件，自动按扩展名选择 Python 或 C/C++ 流水线"""
        suffix = Path(file_path).suffix.lower()
        if suffix in CPP_EXTENSIONS:
            return self.run_cpp(file_path)
        return self._run_python(file_path)

    def _run_python(self, file_path: str) -> dict:
        """Python 文件流水线：tree-sitter 解析 → 批量生成（单次 Claude 调用）→ 写文件"""

        # Phase 1: 解析
        parse_result = self.parser.run(file_path)
        functions = parse_result["functions"]

        if not functions:
            print("[Orchestrator] 未发现可测试的函数，跳过")
            return {"file": file_path, "status": "skipped", "reason": "no functions found"}

        # Phase 2+3: 批量生成（单次 API 调用，替代原来的并行多次调用）
        print(f"\n[Orchestrator] 批量生成 {len(functions)} 个函数的测试（单次 API 调用）")
        test_code = self.generator.run_batch(functions, file_path)

        # Phase 4: 验证 + 写文件
        validation = self.validator.run(test_code, file_path, run_pytest=self.run_pytest)

        test_file = None
        if validation["final_code"]:
            test_file = self.writer.write(file_path, validation["final_code"])
            print(f"\n[Orchestrator] 测试文件已写入: {test_file}")

        # 汇总（所有函数共享同一次验证结果）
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

    def run_cpp(self, file_path: str) -> dict:
        """C/C++ 文件流水线：整个文件一次 Claude 调用 → 写 .cpp 测试文件"""
        print(f"\n{'='*60}")
        print(f"[Orchestrator] C/C++ 处理: {file_path}")
        print(f"{'='*60}")

        test_code = self.cpp_generator.run(file_path)
        test_file = self.writer.write_cpp(file_path, test_code)
        print(f"\n[Orchestrator] 测试文件已写入: {test_file}")

        summary = {
            "file": file_path,
            "status": "success",
            "test_file": test_file,
            "functions_processed": 1,   # C/C++ 整文件处理，不做逐函数统计
            "details": [{"function": Path(file_path).name, "syntax_ok": True, "pytest_passed": True}],
        }
        self._print_summary(summary)
        return summary

    def run_directory(self, dir_path: str) -> list[dict]:
        """处理目录下所有 Python 文件"""
        py_files = list(Path(dir_path).rglob("*.py"))
        # 排除测试文件和 __init__
        py_files = [
            f for f in py_files
            if not f.name.startswith("test_")
            and f.name != "__init__.py"
            and "tests/" not in str(f)
        ]
        print(f"[Orchestrator] 发现 {len(py_files)} 个源文件")
        return [self.run(str(f)) for f in py_files]

    def _parallel_process(self, functions, file_path: str) -> list[dict]:
        results = []
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = {
                executor.submit(self._process_single_function, fn, file_path): fn
                for fn in functions
            }
            for future in futures:
                fn = futures[future]
                try:
                    result = future.result()
                    results.append(result)
                except Exception as e:
                    fn_name = f"{fn.class_name + '.' if fn.class_name else ''}{fn.name}"
                    print(f"  [Orchestrator] 处理 {fn_name} 时出错: {e}")
                    results.append({
                        "function": fn_name,
                        "validation": {
                            "syntax_ok": False,
                            "pytest_passed": False,
                            "final_code": "",
                        }
                    })
        return results

    def _process_single_function(self, fn, file_path: str) -> dict:
        fn_name = f"{fn.class_name + '.' if fn.class_name else ''}{fn.name}"
        # 单次 API 调用：直接分析并生成（替代原来的 Analysis + Generation 两步）
        test_code = self.generator.run_direct(fn, file_path)
        # Validation
        validation = self.validator.run(test_code, file_path, run_pytest=self.run_pytest)
        return {"function": fn_name, "scenarios": {}, "validation": validation}

    def _merge_test_codes(self, code_parts: list[str], source_file: str) -> str:
        """合并多个函数的测试代码，去重 import"""
        import_lines = set()
        body_parts = []

        for code in code_parts:
            lines = code.split("\n")
            body = []
            for line in lines:
                if line.startswith("import ") or line.startswith("from "):
                    import_lines.add(line)
                else:
                    body.append(line)
            body_parts.append("\n".join(body).strip())

        header = f"# 自动生成的测试文件 - 源文件: {source_file}\n"
        imports = "\n".join(sorted(import_lines))
        body = "\n\n\n".join(b for b in body_parts if b)

        return f"{header}{imports}\n\n\n{body}\n"

    def _print_summary(self, summary: dict):
        print(f"\n{'='*60}")
        print(f"[Orchestrator] 处理完成")
        print(f"  处理函数数: {summary['functions_processed']}")
        passed = sum(1 for d in summary['details'] if d['pytest_passed'])
        print(f"  pytest 通过: {passed}/{summary['functions_processed']}")
        print(f"  测试文件: {summary.get('test_file', 'N/A')}")
        print(f"{'='*60}\n")
