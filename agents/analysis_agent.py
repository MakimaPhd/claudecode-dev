"""
Analysis Agent - 调用 Claude 分析函数边界条件和测试场景
"""
import json
from core.claude_client import ClaudeClient
from core.ast_parser import FunctionInfo
from prompts.templates import ANALYSIS_SYSTEM, ANALYSIS_USER


class AnalysisAgent:
    def __init__(self, client: ClaudeClient):
        self.client = client

    def run(self, fn: FunctionInfo) -> dict:
        """
        分析函数，返回测试场景列表：
        {"test_scenarios": [...]}
        """
        print(f"  [AnalysisAgent] 分析函数: {fn.class_name + '.' if fn.class_name else ''}{fn.name}")

        params_desc = ", ".join(
            f"{p['name']}: {p['type'] or 'Any'}" + (f" = {p['default']}" if p['default'] else "")
            for p in fn.params
        ) or "无参数"

        user_prompt = ANALYSIS_USER.format(
            name=fn.name,
            class_name=fn.class_name or "无（模块级函数）",
            params=params_desc,
            return_type=fn.return_type or "未标注",
            docstring=fn.docstring or "无",
            body=fn.body_source,
        )

        response = self.client.chat(ANALYSIS_SYSTEM, user_prompt)

        try:
            # 清理可能的 markdown 包裹
            cleaned = response.strip()
            if cleaned.startswith("```"):
                cleaned = "\n".join(cleaned.split("\n")[1:])
            if cleaned.endswith("```"):
                cleaned = "\n".join(cleaned.split("\n")[:-1])
            result = json.loads(cleaned)
        except json.JSONDecodeError:
            # 降级：返回基础场景
            result = {
                "test_scenarios": [
                    {
                        "scenario": "正常输入",
                        "input": {},
                        "expected": "正常返回",
                        "test_type": "normal",
                    }
                ]
            }

        print(f"  [AnalysisAgent] 识别到 {len(result.get('test_scenarios', []))} 个测试场景")
        return result
