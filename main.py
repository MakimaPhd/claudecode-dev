#!/usr/bin/env python3
"""
TestGenius CLI - 静态分析单元测试用例生成工具

用法:
  python main.py <file.py>              # 处理单个文件
  python main.py <directory/>           # 处理整个目录
  python main.py <file.py> -o tests/   # 指定输出目录
  python main.py <file.py> --workers 5 # 指定并发数
"""
import argparse
import sys
import os
from pathlib import Path

# 确保项目根目录在 PYTHONPATH 中
sys.path.insert(0, str(Path(__file__).parent))

from agents.orchestrator import OrchestratorAgent


def main():
    parser = argparse.ArgumentParser(
        prog="testgenius",
        description="静态分析单元测试用例生成工具",
    )
    parser.add_argument("target", help="目标 Python 文件或目录")
    parser.add_argument("-o", "--output", default="tests", help="测试文件输出目录（默认: tests/）")
    parser.add_argument("-w", "--workers", type=int, default=3, help="并发处理函数数（默认: 3）")
    parser.add_argument("--dry-run", action="store_true", help="只解析不生成，用于预览")

    args = parser.parse_args()
    target = Path(args.target)

    if not target.exists():
        print(f"错误: 路径不存在 - {target}", file=sys.stderr)
        sys.exit(1)

    # 检查 API Key
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("警告: 未设置 ANTHROPIC_API_KEY 环境变量", file=sys.stderr)

    orchestrator = OrchestratorAgent(output_dir=args.output, max_workers=args.workers)

    if args.dry_run:
        _dry_run(target)
        return

    if target.is_file():
        if target.suffix != ".py":
            print(f"错误: 仅支持 .py 文件，got {target.suffix}", file=sys.stderr)
            sys.exit(1)
        result = orchestrator.run(str(target))
        sys.exit(0 if result["status"] in ("success", "skipped") else 1)

    elif target.is_dir():
        results = orchestrator.run_directory(str(target))
        failed = [r for r in results if r["status"] == "error"]
        if failed:
            print(f"\n{len(failed)} 个文件处理失败")
            sys.exit(1)


def _dry_run(target: Path):
    from agents.parser_agent import ParserAgent
    parser = ParserAgent()

    files = [target] if target.is_file() else list(target.rglob("*.py"))
    files = [f for f in files if not f.name.startswith("test_") and f.name != "__init__.py"]

    for f in files:
        try:
            result = parser.run(str(f))
            print(f"\n{f}:")
            for fn in result["functions"]:
                prefix = f"  {fn.class_name}." if fn.class_name else "  "
                params = ", ".join(p["name"] for p in fn.params)
                print(f"  {prefix}{fn.name}({params}) [行 {fn.start_line}-{fn.end_line}]")
        except Exception as e:
            print(f"  解析失败: {e}")


if __name__ == "__main__":
    main()
