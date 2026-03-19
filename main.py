#!/usr/bin/env python3
"""
TestGenius CLI - AI 驱动的测试用例生成工具

用法:
  python main.py <file>                    # 处理单个文件（Python 或 C/C++）
  python main.py <directory/>              # 处理目录下所有源文件
  python main.py <file> -f func1 func2     # 只测试指定函数
  python main.py <file> --list-functions   # 列出检测到的函数
  python main.py <file> -o tests/          # 指定输出目录
"""
import argparse
import sys
import os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from agents.orchestrator import OrchestratorAgent
from agents.cpp_generator_agent import ALL_EXTENSIONS as CPP_EXTENSIONS

SUPPORTED_EXTENSIONS = {".py"} | CPP_EXTENSIONS


def main():
    parser = argparse.ArgumentParser(
        prog="testgenius",
        description="AI 驱动的测试用例生成工具（Python + C/C++）",
    )
    parser.add_argument("target", help="目标源文件或目录")
    parser.add_argument("-o", "--output", default="tests", help="输出目录（默认: tests/）")
    parser.add_argument("-w", "--workers", type=int, default=3, help="并发数（默认: 3）")
    parser.add_argument("-f", "--function", nargs="*", default=None,
                        help="指定要测试的函数名（默认: 全部）")
    parser.add_argument("--list-functions", action="store_true",
                        help="列出所有检测到的函数并退出")
    parser.add_argument("-I", "--include-path", action="append", default=[],
                        help="额外的 include 搜索路径（类似 g++ -I）")
    parser.add_argument("--dry-run", action="store_true",
                        help="仅解析不生成（--list-functions 的别名）")

    args = parser.parse_args()
    target = Path(args.target)

    if not target.exists():
        print(f"错误: 路径不存在 - {target}", file=sys.stderr)
        sys.exit(1)

    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("警告: 未设置 ANTHROPIC_API_KEY", file=sys.stderr)

    if args.dry_run:
        args.list_functions = True

    if args.list_functions:
        _list_functions(target)
        return

    if target.is_file():
        if target.suffix.lower() not in SUPPORTED_EXTENSIONS:
            print(f"错误: 不支持的文件类型 {target.suffix}。支持: {SUPPORTED_EXTENSIONS}", file=sys.stderr)
            sys.exit(1)

    orchestrator = OrchestratorAgent(
        output_dir=args.output,
        max_workers=args.workers,
        include_paths=args.include_path,
    )

    if target.is_file():
        result = orchestrator.run(str(target), function_filter=args.function)
        sys.exit(0 if result["status"] in ("success", "skipped") else 1)
    elif target.is_dir():
        results = orchestrator.run_directory(str(target), function_filter=args.function)
        failed = [r for r in results if r.get("status") == "error"]
        if failed:
            print(f"\n{len(failed)} 个文件处理失败")
            sys.exit(1)


def _list_functions(target: Path):
    """列出所有检测到的函数（Python + C/C++）"""
    if target.is_file():
        files = [target]
    else:
        files = []
        for ext in SUPPORTED_EXTENSIONS:
            files.extend(target.rglob(f"*{ext}"))
        files = [f for f in files if not f.name.startswith("test_")
                 and f.name != "__init__.py"
                 and "build/" not in str(f)
                 and ".git/" not in str(f)]

    for f in sorted(files):
        suffix = f.suffix.lower()
        try:
            if suffix in CPP_EXTENSIONS:
                from agents.cpp_parser_agent import CppParserAgent
                p = CppParserAgent()
                result = p.run(str(f))
            else:
                from agents.parser_agent import ParserAgent
                p = ParserAgent()
                result = p.run(str(f))

            functions = result["functions"]
            print(f"\n{f}: ({len(functions)} functions)")
            for fn in functions:
                ns = f"{fn.namespace}::" if getattr(fn, 'namespace', None) else ""
                cls = f"{fn.class_name}." if fn.class_name else ""
                tp = "<...>" if getattr(fn, 'template_params', None) else ""
                params = ", ".join(p.get("name", "?") for p in fn.params)
                ret = f" -> {fn.return_type}" if fn.return_type else ""
                body = " [has body]" if fn.body_source else " [declaration]"
                print(f"  {ns}{cls}{fn.name}{tp}({params}){ret}{body}  L{fn.start_line}-{fn.end_line}")
        except Exception as e:
            print(f"  解析失败: {e}")


if __name__ == "__main__":
    main()
