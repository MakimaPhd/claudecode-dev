"""
Claude API 客户端封装
"""
import os
from anthropic import Anthropic


class ClaudeClient:
    def __init__(self):
        self.client = Anthropic(
            api_key=os.environ.get("ANTHROPIC_API_KEY"),
            base_url=os.environ.get("ANTHROPIC_BASE_URL"),  # 支持公司内部代理
        )
        self.model = os.environ.get("CLAUDE_MODEL", "claude-sonnet-4-6")

    def chat(self, system: str, user: str, max_tokens: int = 4096) -> str:
        response = self.client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        return response.content[0].text
