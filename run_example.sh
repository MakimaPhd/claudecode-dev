#!/bin/bash
# 安装依赖
pip install anthropic tree-sitter tree-sitter-python pytest

# 设置环境变量（根据实际配置修改）
export ANTHROPIC_API_KEY="your-api-key"
export ANTHROPIC_BASE_URL="https://your-internal-proxy/v1"  # 可选，公司内部代理
export CLAUDE_MODEL="claude-sonnet-4-6"                      # 可选，默认 claude-sonnet-4-6

# 运行示例
python main.py example/sample.py -o tests/

# 预览模式（只解析不调用 API）
python main.py example/sample.py --dry-run

# 处理整个目录
# python main.py src/ -o tests/ --workers 5
