"""
公共工具函数
"""


def clean_code_fences(code: str, lang_tags: tuple = ("python",)) -> str:
    """清理 markdown 代码块包裹"""
    code = code.strip()
    for tag in lang_tags:
        fence = f"```{tag}"
        if code.startswith(fence):
            code = code[len(fence):].lstrip("\n")
            break
    else:
        if code.startswith("```"):
            code = code[3:].lstrip("\n")
    if code.endswith("```"):
        code = code[:-3].rstrip()
    return code
