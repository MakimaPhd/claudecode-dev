#!/usr/bin/env python3
"""
简易测试运行器 - 无需 pytest，纯 Python 标准库实现
"""
import sys
import traceback
import importlib.util
from pathlib import Path


class FakePytest:
    """模拟 pytest.raises"""
    class RaisesContext:
        def __init__(self, expected_exc, match=None):
            self.expected_exc = expected_exc
            self.match = match
            self.value = None

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_val, exc_tb):
            if exc_type is None:
                raise AssertionError(f"期望抛出 {self.expected_exc.__name__}，但没有异常")
            if not issubclass(exc_type, self.expected_exc):
                raise AssertionError(f"期望 {self.expected_exc.__name__}，实际抛出 {exc_type.__name__}: {exc_val}")
            if self.match and self.match not in str(exc_val):
                raise AssertionError(f"异常信息 '{exc_val}' 不包含 '{self.match}'")
            self.value = exc_val
            return True  # 吞掉异常

    @staticmethod
    def raises(expected_exc, match=None):
        return FakePytest.RaisesContext(expected_exc, match)


def load_test_module(test_file: str):
    """加载测试文件为模块，注入 pytest mock，完成后恢复 sys.modules"""
    spec = importlib.util.spec_from_file_location("test_module", test_file)
    module = importlib.util.module_from_spec(spec)
    # 保存原始 pytest 模块（如果存在）
    original_pytest = sys.modules.get("pytest")
    try:
        sys.modules["pytest"] = FakePytest
        module.pytest = FakePytest
        spec.loader.exec_module(module)
    finally:
        # 恢复原始状态
        if original_pytest is not None:
            sys.modules["pytest"] = original_pytest
        else:
            sys.modules.pop("pytest", None)
    return module


def run_tests(test_file: str):
    source_dir = str(Path(test_file).parent.parent)
    if source_dir not in sys.path:
        sys.path.insert(0, source_dir)

    print(f"\n{'='*60}")
    print(f"运行测试: {test_file}")
    print(f"{'='*60}")

    module = load_test_module(test_file)

    # 收集所有 test_ 开头的函数
    test_funcs = [
        (name, obj)
        for name, obj in vars(module).items()
        if name.startswith("test_") and callable(obj)
    ]

    passed, failed, errors = [], [], []

    for name, func in test_funcs:
        try:
            func()
            passed.append(name)
            print(f"  ✓ {name}")
        except AssertionError as e:
            failed.append((name, str(e)))
            print(f"  ✗ {name}  →  AssertionError: {e}")
        except Exception as e:
            errors.append((name, traceback.format_exc()))
            print(f"  ! {name}  →  {type(e).__name__}: {e}")

    # 汇总
    total = len(test_funcs)
    print(f"\n{'─'*60}")
    print(f"结果: {len(passed)} 通过 / {len(failed)} 失败 / {len(errors)} 错误 / 共 {total} 个")

    if failed:
        print("\n[失败详情]")
        for name, msg in failed:
            print(f"  {name}: {msg}")

    if errors:
        print("\n[错误详情]")
        for name, tb in errors:
            print(f"  {name}:\n{tb}")

    print(f"{'='*60}\n")
    return len(failed) == 0 and len(errors) == 0


if __name__ == "__main__":
    test_file = sys.argv[1] if len(sys.argv) > 1 else "tests/test_sample.py"
    ok = run_tests(test_file)
    sys.exit(0 if ok else 1)
