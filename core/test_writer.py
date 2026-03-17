"""
测试文件写入器
"""
import os
from pathlib import Path


class TestWriter:
    def __init__(self, output_dir: str = "tests"):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def write_cpp(self, source_file: str, test_code: str) -> str:
        """Write C++ test code with merge/dedup for TEST() macros"""
        import re
        source_path = Path(source_file)
        test_filename = f"TestGenius_{source_path.stem}.cpp"
        test_path = self.output_dir / test_filename

        if test_path.exists():
            existing = test_path.read_text(encoding="utf-8")
            # Extract existing TEST(Suite, Name) identifiers
            existing_tests = set(re.findall(r'TEST(?:_F)?\s*\(\s*(\w+)\s*,\s*(\w+)\s*\)', existing))
            new_tests = set(re.findall(r'TEST(?:_F)?\s*\(\s*(\w+)\s*,\s*(\w+)\s*\)', test_code))

            truly_new = new_tests - existing_tests
            if truly_new:
                # Extract includes from new code
                new_includes = set(re.findall(r'#include\s+[<"].*?[>"]', test_code))
                existing_includes = set(re.findall(r'#include\s+[<"].*?[>"]', existing))
                missing_includes = new_includes - existing_includes

                # Append missing includes and new test blocks
                addition = "\n"
                if missing_includes:
                    addition += "\n".join(sorted(missing_includes)) + "\n\n"

                # Extract only new TEST blocks
                for suite, name in truly_new:
                    pattern = rf'TEST(?:_F)?\s*\(\s*{re.escape(suite)}\s*,\s*{re.escape(name)}\s*\).*?\n\}}'
                    matches = re.findall(pattern, test_code, re.DOTALL)
                    for m in matches:
                        addition += "\n" + m + "\n"

                merged = existing.rstrip() + "\n" + addition
                test_path.write_text(merged, encoding="utf-8")
            # else: all tests already exist, skip
        else:
            test_path.write_text(test_code, encoding="utf-8")

        return str(test_path)

    def write(self, source_file: str, test_code: str) -> str:
        """将测试代码写入对应的测试文件，返回测试文件路径"""
        source_path = Path(source_file)
        test_filename = f"TestGenius_{source_path.stem}.py"
        test_path = self.output_dir / test_filename

        if test_path.exists():
            existing = test_path.read_text(encoding="utf-8")
            # 去重：只追加不存在的测试函数
            new_functions = self._extract_function_names(test_code)
            existing_functions = self._extract_function_names(existing)
            to_add = [name for name in new_functions if name not in existing_functions]
            if to_add:
                merged = existing.rstrip() + "\n\n" + self._filter_functions(test_code, to_add)
                test_path.write_text(merged, encoding="utf-8")
        else:
            test_path.write_text(test_code, encoding="utf-8")

        return str(test_path)

    def _extract_function_names(self, code: str) -> list[str]:
        import re
        return re.findall(r"^def (test_\w+)", code, re.MULTILINE)

    def _filter_functions(self, code: str, names: list[str]) -> str:
        import re
        pattern = r"((?:^def " + "|^def ".join(names) + r").*?)(?=^def |\Z)"
        matches = re.findall(pattern, code, re.MULTILINE | re.DOTALL)
        return "\n\n".join(m.strip() for m in matches)
