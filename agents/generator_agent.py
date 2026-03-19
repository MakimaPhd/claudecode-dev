"""
Generator Agent - 调用 Claude 生成 pytest 测试代码
"""
import json
from pathlib import Path
from core.claude_client import ClaudeClient
from core.ast_parser import FunctionInfo
from core.utils import clean_code_fences
from prompts.templates import (
    GENERATION_SYSTEM, GENERATION_USER,
    COMBINED_SYSTEM, COMBINED_USER,
    BATCH_SYSTEM, BATCH_USER,
)


class GeneratorAgent:
    def __init__(self, client: ClaudeClient):
        self.client = client

    def run_batch(self, functions: list, source_file: str) -> str:
        """单次 API 调用：批量生成所有函数的测试代码（最快路径）"""
        print(f"  [GeneratorAgent] 批量生成 {len(functions)} 个函数的测试（单次 API 调用）")

        fn_info_parts = []
        for i, fn in enumerate(functions, 1):
            params_str = ", ".join(
                f"{p['name']}: {p['type']}" if p['type'] else p['name']
                for p in fn.params
            )
            if fn.class_name:
                signature = f"def {fn.name}(self, {params_str})"
            else:
                signature = f"def {fn.name}({params_str})"
            if fn.return_type:
                signature += f" -> {fn.return_type}"

            class_line = f"所属类: {fn.class_name}\n" if fn.class_name else ""
            fn_info_parts.append(
                f"### 函数 {i}: {fn.name}\n"
                f"{class_line}"
                f"签名: {signature}\n"
                f"文档字符串: {fn.docstring or '无'}\n"
                f"函数体:\n```python\n{fn.body_source}\n```"
            )

        module_name = Path(source_file).stem
        functions_info = "\n\n".join(fn_info_parts)

        user_prompt = BATCH_USER.format(
            source_file=source_file,
            functions_info=functions_info,
            module_name=module_name,
        )

        code = self.client.chat(
            BATCH_SYSTEM,
            user_prompt,
            max_tokens=4096,
            trace={"pipeline": "python", "mode": "batch", "source_file": source_file},
        )
        code = self._clean_code(code)
        print(f"  [GeneratorAgent] 批量生成完成，代码长度: {len(code)} 字符")
        return code

    def run_direct(self, fn: FunctionInfo, source_file: str) -> str:
        """单次 API 调用：直接分析并生成测试代码（无需先调用 AnalysisAgent）"""
        fn_label = f"{fn.class_name + '.' if fn.class_name else ''}{fn.name}"
        print(f"  [GeneratorAgent] 直接生成测试: {fn_label}")

        params_str = ", ".join(
            f"{p['name']}: {p['type']}" if p['type'] else p['name']
            for p in fn.params
        )
        if fn.class_name:
            signature = f"def {fn.name}(self, {params_str})"
        else:
            signature = f"def {fn.name}({params_str})"
        if fn.return_type:
            signature += f" -> {fn.return_type}"

        params_desc = ", ".join(
            f"{p['name']}: {p['type'] or 'Any'}" + (f" = {p['default']}" if p['default'] else "")
            for p in fn.params
        ) or "无参数"
        imports_text = "\n".join(fn.imports) if fn.imports else "# 无额外导入"
        class_line = f"类: {fn.class_name}\n" if fn.class_name else ""

        user_prompt = COMBINED_USER.format(
            source_file=source_file,
            class_line=class_line,
            name=fn.name,
            signature=signature,
            params=params_desc,
            return_type=fn.return_type or "未标注",
            docstring=fn.docstring or "无",
            body=fn.body_source,
            imports=imports_text,
        )

        code = self.client.chat(
            COMBINED_SYSTEM,
            user_prompt,
            max_tokens=8192,
            trace={"pipeline": "python", "mode": "direct", "source_file": source_file, "function": fn_label},
        )
        code = self._clean_code(code)
        print(f"  [GeneratorAgent] 生成完成，代码长度: {len(code)} 字符")
        return code

    def run(self, fn: FunctionInfo, scenarios: dict, source_file: str) -> str:
        """生成测试代码字符串"""
        print(f"  [GeneratorAgent] 生成测试: {fn.class_name + '.' if fn.class_name else ''}{fn.name}")

        # 构建函数签名
        params_str = ", ".join(
            f"{p['name']}: {p['type']}" if p['type'] else p['name']
            for p in fn.params
        )
        if fn.class_name:
            signature = f"def {fn.name}(self, {params_str})"
        else:
            signature = f"def {fn.name}({params_str})"
        if fn.return_type:
            signature += f" -> {fn.return_type}"

        imports_text = "\n".join(fn.imports) if fn.imports else "# 无额外导入"

        scenarios_text = json.dumps(scenarios.get("test_scenarios", []), ensure_ascii=False, indent=2)
        scenario_count = len(scenarios.get("test_scenarios", []))

        class_line = f"类: {fn.class_name}\n" if fn.class_name else ""

        user_prompt = GENERATION_USER.format(
            source_file=source_file,
            class_line=class_line,
            name=fn.name,
            signature=signature,
            imports=imports_text,
            scenarios=scenarios_text,
            scenario_count=max(scenario_count, 1),
        )

        code = self.client.chat(
            GENERATION_SYSTEM,
            user_prompt,
            max_tokens=8192,
            trace={"pipeline": "python", "mode": "single", "source_file": source_file, "function": fn.name},
        )
        code = self._clean_code(code)
        print(f"  [GeneratorAgent] 生成完成，代码长度: {len(code)} 字符")
        return code

    @staticmethod
    def _clean_code(code: str) -> str:
        return clean_code_fences(code, lang_tags=("python",))
