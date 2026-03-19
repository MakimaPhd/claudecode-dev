"""
Claude API 客户端封装
"""
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from anthropic import Anthropic, APITimeoutError, APIConnectionError, RateLimitError


_MAX_RETRIES = 3
_RETRY_BASE_DELAY = 2  # 秒，指数退避基数
_LOG_LOCK = Lock()


class ClaudeClient:
    def __init__(self):
        self.client = Anthropic(
            api_key=os.environ.get("ANTHROPIC_API_KEY"),
            base_url=os.environ.get("ANTHROPIC_BASE_URL"),  # 支持公司内部代理
            timeout=120.0,
        )
        self.model = os.environ.get("CLAUDE_MODEL", "claude-sonnet-4-6")
        # 累计 token 统计
        self._usage_lock = Lock()
        self._accumulated_usage = {"input_tokens": 0, "output_tokens": 0,
                                   "cache_creation_input_tokens": 0,
                                   "cache_read_input_tokens": 0}

    def reset_usage(self):
        """重置累计 token 统计"""
        with self._usage_lock:
            for k in self._accumulated_usage:
                self._accumulated_usage[k] = 0

    def get_usage(self) -> dict:
        """获取累计 token 统计"""
        with self._usage_lock:
            u = dict(self._accumulated_usage)
            u["total_tokens"] = u["input_tokens"] + u["output_tokens"]
            return u

    def chat(self, system: str, user: str, max_tokens: int = 4096, trace: dict | None = None) -> str:
        """带指数退避重试的单轮对话调用"""
        last_exc = None
        for attempt in range(_MAX_RETRIES):
            try:
                response = self.client.messages.create(
                    model=self.model,
                    max_tokens=max_tokens,
                    system=system,
                    messages=[{"role": "user", "content": user}],
                )
                self._log_usage(response, trace=trace)
                return response.content[0].text
            except (APITimeoutError, APIConnectionError, RateLimitError) as e:
                last_exc = e
                delay = _RETRY_BASE_DELAY * (2 ** attempt)
                print(f"  [ClaudeClient] API 调用失败 (尝试 {attempt + 1}/{_MAX_RETRIES}): {e}")
                if attempt < _MAX_RETRIES - 1:
                    print(f"  [ClaudeClient] {delay}秒后重试...")
                    time.sleep(delay)
        raise RuntimeError(f"Claude API 调用在 {_MAX_RETRIES} 次重试后仍失败: {last_exc}") from last_exc

    def _log_usage(self, response, trace: dict | None = None):
        """将 Anthropic usage 写入 JSONL 并累计到内存统计"""
        usage = getattr(response, "usage", None)
        if usage is None:
            return

        input_tokens = int(getattr(usage, "input_tokens", 0) or 0)
        output_tokens = int(getattr(usage, "output_tokens", 0) or 0)
        cache_creation_input_tokens = int(getattr(usage, "cache_creation_input_tokens", 0) or 0)
        cache_read_input_tokens = int(getattr(usage, "cache_read_input_tokens", 0) or 0)

        # 累计到内存
        with self._usage_lock:
            self._accumulated_usage["input_tokens"] += input_tokens
            self._accumulated_usage["output_tokens"] += output_tokens
            self._accumulated_usage["cache_creation_input_tokens"] += cache_creation_input_tokens
            self._accumulated_usage["cache_read_input_tokens"] += cache_read_input_tokens

        # 写入日志文件
        log_path = os.environ.get("TESTGENIUS_TOKEN_LOG")
        if not log_path:
            return

        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "model": self.model,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cache_creation_input_tokens": cache_creation_input_tokens,
            "cache_read_input_tokens": cache_read_input_tokens,
            "total_tokens": input_tokens + output_tokens,
            "trace": trace or {},
        }

        path = Path(log_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with _LOG_LOCK:
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
