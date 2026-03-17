"""
Prompt 模板
"""

# ── 批量版：一次调用生成整个文件的所有函数测试 ─────────────────────────
BATCH_SYSTEM = """你是一位资深的 Python 测试工程师，使用 pytest 编写高质量单元测试。
直接输出纯 Python 代码，不要包含任何 markdown 标记（不要 ```python 或 ``` 包裹）。
- 每个测试函数必须以 test_ 开头
- 覆盖正常情况、边界条件和异常路径（每个被测函数至少 3 个测试函数）
- 使用清晰的断言（assert）
- 异常测试使用 pytest.raises
- 尽量不依赖外部资源，使用 mock 隔离依赖
- 输出一个完整的测试文件，包含所有函数的测试"""

BATCH_USER = """为以下 Python 文件中的所有函数生成完整的 pytest 单元测试文件：

## 源文件: {source_file}

{functions_info}

## 要求
1. 文件开头写好所有必要的 import（包括 from {module_name} import ...）
2. 如果是类方法，先实例化类再调用
3. 为每个函数生成测试，覆盖：正常输入、边界条件、异常/错误路径
4. 只输出纯 Python 代码，不加任何解释
"""

# ── 合并版：单次调用同时完成分析 + 生成 ──────────────────────────────
COMBINED_SYSTEM = """你是一位资深的 Python 测试工程师，使用 pytest 编写高质量单元测试。
直接输出纯 Python 代码，不要包含任何 markdown 标记（不要 ```python 或 ``` 包裹）。
- 每个测试函数必须以 test_ 开头
- 覆盖正常情况、边界条件和异常路径（至少 3 个测试函数）
- 使用清晰的断言（assert）
- 异常测试使用 pytest.raises
- 尽量不依赖外部资源，使用 mock 隔离依赖"""

COMBINED_USER = """为以下 Python 函数生成完整的 pytest 单元测试代码：

## 被测函数
文件: {source_file}
{class_line}函数名: {name}
签名: {signature}
参数: {params}
返回类型: {return_type}
文档字符串: {docstring}

## 函数体
```python
{body}
```

## 导入信息
{imports}

## 要求
1. 文件开头写好所有必要的 import
2. 如果是类方法，先实例化类再调用
3. 生成测试函数覆盖：正常输入、边界条件、异常/错误路径
4. 只输出纯 Python 代码
"""

# ── C/C++ Google Test ────────────────────────────────────────────────
CPP_COMBINED_SYSTEM = """你是一位资深的 C/C++ 测试工程师，使用 Google Test (gtest) 编写高质量单元测试。
直接输出纯 C++ 代码，不要包含任何 markdown 标记（不要 ```cpp 或 ``` 包裹）。
- 每个测试用例使用 TEST(SuiteName, CaseName) 宏
- 使用 EXPECT_EQ / EXPECT_NEAR / EXPECT_TRUE / EXPECT_THROW 等断言
- 覆盖正常输入、边界条件、异常/错误路径
- 文件末尾不需要 main()（gtest 提供）
- 如需 include 原始文件，使用 #include "{filename}" 形式"""

CPP_COMBINED_USER = """为以下 {lang} 代码生成完整的 Google Test 单元测试：

## 源文件
文件名: {filename}

## 源代码
{source_code}

## 要求
1. 文件顶部写好所有 #include（包括 <gtest/gtest.h> 和被测文件）
2. 为每个函数/方法各写至少 2 个 TEST 用例（正常 + 边界/异常）
3. C 代码测试用 extern "C" 包裹 include
4. 只输出纯 C++ 代码，不加任何解释
"""

# ── 分离版（保留以备用）────────────────────────────────────────────────
ANALYSIS_SYSTEM = """你是一位资深的 Python 测试工程师，擅长识别函数的边界条件和异常路径。
请分析给定函数，输出 JSON 格式的测试用例规划，不要输出任何解释文字。"""

ANALYSIS_USER = """分析以下 Python 函数，识别需要测试的场景：

函数名: {name}
所属类: {class_name}
参数: {params}
返回类型: {return_type}
文档字符串: {docstring}
函数体:
```python
{body}
```

输出 JSON 格式（不要 markdown 代码块）：
{{
  "test_scenarios": [
    {{
      "scenario": "场景描述",
      "input": {{"param_name": "value"}},
      "expected": "期望结果描述",
      "test_type": "normal|boundary|exception"
    }}
  ]
}}"""


GENERATION_SYSTEM = """你是一位资深的 Python 测试工程师，使用 pytest 编写高质量单元测试。
直接输出纯 Python 代码，不要包含任何 markdown 标记（不要 ```python 或 ``` 包裹）。
- 每个测试函数必须以 test_ 开头
- 使用清晰的断言（assert）
- 异常测试使用 pytest.raises
- 尽量不依赖外部资源，使用 mock 隔离依赖"""

GENERATION_USER = """根据以下信息生成 pytest 单元测试代码：

## 被测函数
文件: {source_file}
{class_line}函数名: {name}
签名: {signature}

## 导入信息
{imports}

## 测试场景
{scenarios}

## 要求
1. 文件开头写好所有必要的 import
2. 如果是类方法，先实例化类再调用
3. 生成 {scenario_count} 个测试函数，覆盖所有场景
4. 只输出纯 Python 代码
"""
