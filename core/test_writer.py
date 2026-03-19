"""
测试文件写入器
"""
import re
from pathlib import Path


class TestWriter:
    def __init__(self, output_dir: str = "tests"):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def write_cpp(self, source_file: str, test_code: str) -> str:
        """Write C++ test code with merge/dedup for TEST() macros"""
        source_path = Path(source_file)
        test_filename = f"TestGenius_{source_path.stem}.cpp"
        test_path = self.output_dir / test_filename

        if test_path.exists():
            existing = test_path.read_text(encoding="utf-8")
            existing_tests = set(re.findall(
                r'TEST(?:_F)?\s*\(\s*(\w+)\s*,\s*(\w+)\s*\)', existing))
            new_tests = set(re.findall(
                r'TEST(?:_F)?\s*\(\s*(\w+)\s*,\s*(\w+)\s*\)', test_code))

            truly_new = new_tests - existing_tests
            if truly_new:
                new_includes = set(re.findall(r'#include\s+[<"].*?[>"]', test_code))
                existing_includes = set(re.findall(r'#include\s+[<"].*?[>"]', existing))
                missing_includes = new_includes - existing_includes

                addition = "\n"
                if missing_includes:
                    addition += "\n".join(sorted(missing_includes)) + "\n\n"

                # 用大括号深度追踪提取完整的 TEST block
                new_blocks = self._extract_test_blocks(test_code)
                for suite, name, block in new_blocks:
                    if (suite, name) in truly_new:
                        addition += "\n" + block + "\n"

                merged = existing.rstrip() + "\n" + addition
                test_path.write_text(merged, encoding="utf-8")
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
            new_functions = self._extract_function_names(test_code)
            existing_functions = self._extract_function_names(existing)
            to_add = [name for name in new_functions if name not in existing_functions]
            if to_add:
                merged = existing.rstrip() + "\n\n" + self._filter_functions(test_code, to_add)
                test_path.write_text(merged, encoding="utf-8")
        else:
            test_path.write_text(test_code, encoding="utf-8")

        return str(test_path)

    def _extract_test_blocks(self, code: str) -> list[tuple[str, str, str]]:
        """用大括号深度追踪提取所有 TEST/TEST_F block，返回 [(suite, name, full_block)]"""
        results = []
        lines = code.splitlines()
        i = 0
        while i < len(lines):
            stripped = lines[i].strip()
            match = re.match(r'TEST(?:_F)?\s*\(\s*(\w+)\s*,\s*(\w+)\s*\)', stripped)
            if match:
                suite, name = match.group(1), match.group(2)
                block_lines = [lines[i]]
                brace_depth = lines[i].count('{') - lines[i].count('}')
                i += 1
                # 如果第一行没有 '{'，先找到开始的 '{'
                if brace_depth == 0:
                    while i < len(lines):
                        block_lines.append(lines[i])
                        brace_depth += lines[i].count('{') - lines[i].count('}')
                        i += 1
                        if brace_depth > 0:
                            break
                # 继续直到大括号闭合
                while i < len(lines) and brace_depth > 0:
                    block_lines.append(lines[i])
                    brace_depth += lines[i].count('{') - lines[i].count('}')
                    i += 1
                results.append((suite, name, "\n".join(block_lines)))
            else:
                i += 1
        return results

    def _extract_function_names(self, code: str) -> list[str]:
        return re.findall(r"^def (test_\w+)", code, re.MULTILINE)

    def _filter_functions(self, code: str, names: list[str]) -> str:
        pattern = r"((?:^def " + "|^def ".join(names) + r").*?)(?=^def |\Z)"
        matches = re.findall(pattern, code, re.MULTILINE | re.DOTALL)
        return "\n\n".join(m.strip() for m in matches)
