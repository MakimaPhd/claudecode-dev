"""
解析结果缓存 — 避免重复解析同一文件
"""
import os
from typing import Optional


class ParseCache:
    """基于文件路径 + mtime 的内存缓存"""

    def __init__(self):
        # key: file_path, value: (mtime, result)
        self._cache: dict[str, tuple[float, tuple]] = {}

    def get(self, file_path: str) -> Optional[tuple]:
        """命中缓存返回 (functions, includes)，否则 None"""
        try:
            mtime = os.path.getmtime(file_path)
            entry = self._cache.get(file_path)
            if entry and entry[0] == mtime:
                return entry[1]
            return None
        except OSError:
            return None

    def put(self, file_path: str, result: tuple):
        """存入缓存（同一路径自动覆盖旧条目）"""
        try:
            mtime = os.path.getmtime(file_path)
            self._cache[file_path] = (mtime, result)
        except OSError:
            pass

    def clear(self):
        self._cache.clear()

    @property
    def size(self) -> int:
        return len(self._cache)
