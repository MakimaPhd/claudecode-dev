"""
示例文件 - 用于测试 TestGenius
"""
from typing import Optional


def add(a: int, b: int) -> int:
    """两数相加"""
    return a + b


def divide(a: float, b: float) -> float:
    """除法，b 为零时抛出 ValueError"""
    if b == 0:
        raise ValueError("除数不能为零")
    return a / b


def find_max(nums: list[int]) -> Optional[int]:
    """返回列表最大值，空列表返回 None"""
    if not nums:
        return None
    return max(nums)


def is_palindrome(s: str) -> bool:
    """判断字符串是否为回文"""
    cleaned = s.lower().replace(" ", "")
    return cleaned == cleaned[::-1]


class BankAccount:
    def __init__(self, owner: str, balance: float = 0.0):
        self.owner = owner
        self.balance = balance

    def deposit(self, amount: float) -> float:
        """存款，金额必须大于 0"""
        if amount <= 0:
            raise ValueError("存款金额必须大于 0")
        self.balance += amount
        return self.balance

    def withdraw(self, amount: float) -> float:
        """取款，余额不足时抛出 ValueError"""
        if amount <= 0:
            raise ValueError("取款金额必须大于 0")
        if amount > self.balance:
            raise ValueError(f"余额不足，当前余额: {self.balance}")
        self.balance -= amount
        return self.balance
