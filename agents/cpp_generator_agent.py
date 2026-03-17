"""
CppGeneratorAgent - 为 C/C++ 源文件生成 Google Test 测试代码

不依赖 tree-sitter，将整个源文件交给 Claude 一次性生成测试，
适用于 .c / .cpp / .h / .hpp 文件。
"""
from pathlib import Path
from core.claude_client import ClaudeClient
from prompts.templates import CPP_COMBINED_SYSTEM, CPP_COMBINED_USER

# 扩展名 → 语言标签（用于 prompt）
_LANG_MAP = {
    ".c":   "C",
    ".h":   "C",
    ".cpp": "C++",
    ".hpp": "C++",
    ".cc":  "C++",
    ".cxx": "C++",
}

C_EXTENSIONS   = {".c", ".h"}
CPP_EXTENSIONS = {".cpp", ".hpp", ".cc", ".cxx"}
ALL_EXTENSIONS = C_EXTENSIONS | CPP_EXTENSIONS


class CppGeneratorAgent:
    def __init__(self, client: ClaudeClient):
        self.client = client

    def run(self, source_file: str) -> str:
        """
        读取 source_file，调用 Claude 生成对应的 Google Test 代码。
        返回生成的 .cpp 测试代码字符串。
        """
        path = Path(source_file)
        suffix = path.suffix.lower()
        lang = _LANG_MAP.get(suffix, "C++")

        print(f"  [CppGeneratorAgent] 生成 {lang} 测试: {path.name}")

        source_code = path.read_text(encoding="utf-8")

        user_prompt = CPP_COMBINED_USER.format(
            lang=lang,
            filename=path.name,
            source_code=source_code,
        )

        code = self.client.chat(CPP_COMBINED_SYSTEM, user_prompt, max_tokens=8192)
        code = self._clean_code(code)

        print(f"  [CppGeneratorAgent] 生成完成，代码长度: {len(code)} 字符")
        return code

    @staticmethod
    def _clean_code(code: str) -> str:
        """清理可能残留的 markdown 代码块包裹"""
        code = code.strip()
        for fence in ("```cpp", "```c++", "```c", "```"):
            if code.startswith(fence):
                code = code[len(fence):].lstrip("\n")
                break
        if code.endswith("```"):
            code = code[:-3].rstrip()
        return code
