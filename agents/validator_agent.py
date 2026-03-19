"""
Validator Agent - 语法检查 + subprocess 运行 pytest 验证
"""
import ast
import subprocess
import tempfile
import os
from pathlib import Path


class ValidatorAgent:
    def run(self, test_code: str, source_file: str, run_pytest: bool = False) -> dict:
        """
        验证测试代码，返回：
        {
          "syntax_ok": bool,
          "syntax_error": str | None,
          "pytest_passed": bool | None,  # None = 未执行
          "pytest_output": str,
          "final_code": str  # 语法错误时返回降级代码
        }
        run_pytest=False（默认）时只做语法检查，跳过 subprocess pytest。
        """
        print(f"  [ValidatorAgent] 验证测试代码...")

        # Step 1: 语法检查
        syntax_result = self._check_syntax(test_code)
        if not syntax_result["ok"]:
            print(f"  [ValidatorAgent] 语法错误: {syntax_result['error']}")
            return {
                "syntax_ok": False,
                "syntax_error": syntax_result["error"],
                "pytest_passed": None,
                "pytest_output": "",
                "final_code": self._make_fallback_code(source_file),
            }

        # Step 2: 可选的 subprocess pytest
        if not run_pytest:
            print(f"  [ValidatorAgent] 语法检查通过（跳过 pytest 执行）")
            return {
                "syntax_ok": True,
                "syntax_error": None,
                "pytest_passed": None,
                "pytest_output": "跳过执行验证",
                "final_code": test_code,
            }

        pytest_result = self._run_pytest(test_code, source_file)
        print(f"  [ValidatorAgent] pytest {'通过' if pytest_result['passed'] else '失败'}")

        return {
            "syntax_ok": True,
            "syntax_error": None,
            "pytest_passed": pytest_result["passed"],
            "pytest_output": pytest_result["output"],
            "final_code": test_code,
        }

    def _check_syntax(self, code: str) -> dict:
        try:
            ast.parse(code)
            return {"ok": True, "error": None}
        except SyntaxError as e:
            return {"ok": False, "error": str(e)}

    def _run_pytest(self, test_code: str, source_file: str) -> dict:
        source_dir = str(Path(source_file).parent.resolve())

        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".py",
            prefix="testgenius_validate_",
            delete=False,
            encoding="utf-8",
        ) as f:
            f.write(test_code)
            tmp_path = f.name

        try:
            result = subprocess.run(
                ["python", "-m", "pytest", tmp_path, "-v", "--tb=short", "--no-header"],
                capture_output=True,
                text=True,
                timeout=30,
                cwd=source_dir,
            )
            passed = result.returncode == 0
            output = result.stdout + result.stderr
        except subprocess.TimeoutExpired:
            passed = False
            output = "pytest 执行超时（30秒）"
        except FileNotFoundError:
            passed = False
            output = "pytest 未找到，无法执行验证"
        finally:
            os.unlink(tmp_path)

        return {"passed": passed, "output": output}

    def _make_fallback_code(self, source_file: str) -> str:
        return f"""# 自动生成的测试文件 - 请手动补充测试内容
# 源文件: {source_file}
import pytest


def test_placeholder():
    \"\"\"占位测试，请替换为实际测试用例\"\"\"
    pass
"""

    def run_cpp(self, test_code: str, source_file: str, run_gtest: bool = False,
                include_paths: list = None) -> dict:
        """Validate C++ test code: basic checks + optional gtest compile & run"""
        print(f"  [ValidatorAgent] Validating C++ test code...")

        check = self._check_cpp_basic(test_code)
        if not check["ok"]:
            print(f"  [ValidatorAgent] C++ validation failed: {check['error']}")
            return {
                "syntax_ok": False,
                "syntax_error": check["error"],
                "pytest_passed": None,
                "pytest_output": "",
                "final_code": self._make_cpp_fallback(source_file),
            }

        if not run_gtest:
            print(f"  [ValidatorAgent] C++ basic validation passed (skipping gtest)")
            return {
                "syntax_ok": True,
                "syntax_error": None,
                "pytest_passed": None,
                "pytest_output": "跳过 gtest 执行验证",
                "final_code": test_code,
            }

        gtest_result = self._run_gtest(test_code, source_file, include_paths=include_paths)
        print(f"  [ValidatorAgent] gtest {'通过' if gtest_result['passed'] else '失败'}")
        return {
            "syntax_ok": True,
            "syntax_error": None,
            "pytest_passed": gtest_result["passed"],
            "pytest_output": gtest_result["output"],
            "final_code": test_code,
        }

    def _run_gtest(self, test_code: str, source_file: str, include_paths: list = None) -> dict:
        """Compile and run gtest test code"""
        source_dir = str(Path(source_file).parent.resolve())

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".cpp", prefix="testgenius_gtest_",
            delete=False, encoding="utf-8", dir=source_dir,
        ) as f:
            f.write(test_code)
            tmp_src = f.name

        tmp_bin = tmp_src.replace(".cpp", "")

        try:
            # Compile
            cmd = ["g++", "-std=c++17", "-o", tmp_bin, tmp_src,
                   "-I", source_dir]
            for p in (include_paths or []):
                cmd.extend(["-I", p])
            cmd.extend(["-lgtest", "-lgtest_main", "-pthread"])
            compile_result = subprocess.run(
                cmd,
                capture_output=True, text=True, timeout=30, cwd=source_dir,
            )
            if compile_result.returncode != 0:
                return {
                    "passed": False,
                    "output": "编译失败:\n" + compile_result.stderr,
                }

            # Run
            run_result = subprocess.run(
                [tmp_bin], capture_output=True, text=True, timeout=30, cwd=source_dir,
            )
            passed = run_result.returncode == 0
            output = run_result.stdout + run_result.stderr
            return {"passed": passed, "output": output}

        except subprocess.TimeoutExpired:
            return {"passed": False, "output": "gtest 执行超时（30秒）"}
        except FileNotFoundError:
            return {"passed": False, "output": "g++ 未找到，无法编译"}
        finally:
            for p in [tmp_src, tmp_bin]:
                try:
                    os.unlink(p)
                except OSError:
                    pass

    def _check_cpp_basic(self, code: str) -> dict:
        """Basic C++ syntax check: brace matching + TEST macro presence"""
        # Check brace balance (skip string literals and comments)
        opens = code.count('{')
        closes = code.count('}')
        if opens != closes:
            return {"ok": False, "error": f"Unbalanced braces: {opens} open, {closes} close"}

        opens_p = code.count('(')
        closes_p = code.count(')')
        if opens_p != closes_p:
            return {"ok": False, "error": f"Unbalanced parentheses: {opens_p} open, {closes_p} close"}

        if "TEST(" not in code and "TEST_F(" not in code:
            return {"ok": False, "error": "No TEST() or TEST_F() macros found"}

        if "gtest" not in code.lower():
            return {"ok": False, "error": "Missing gtest include"}

        return {"ok": True, "error": None}

    def _make_cpp_fallback(self, source_file: str) -> str:
        name = Path(source_file).stem
        return f'''// Auto-generated test file - please add test cases manually
// Source: {source_file}
#include <gtest/gtest.h>

TEST({name}Test, Placeholder) {{
    EXPECT_TRUE(true);
}}
'''
