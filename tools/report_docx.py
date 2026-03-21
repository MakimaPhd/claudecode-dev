#!/usr/bin/env python3
"""
Minimal .docx report generator without external dependencies.
"""
from __future__ import annotations

import html
from datetime import datetime
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


CONTENT_TYPES_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>
"""

RELS_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>
"""


def _p(text: str) -> str:
    escaped = html.escape(text, quote=False)
    return f"<w:p><w:r><w:t xml:space=\"preserve\">{escaped}</w:t></w:r></w:p>"


def _table(rows: list[list[str]]) -> str:
    tr_xml = []
    for row in rows:
        tcs = []
        for cell in row:
            escaped = html.escape(str(cell), quote=False)
            tcs.append(
                "<w:tc>"
                "<w:tcPr><w:tcW w:w=\"4500\" w:type=\"dxa\"/></w:tcPr>"
                f"<w:p><w:r><w:t xml:space=\"preserve\">{escaped}</w:t></w:r></w:p>"
                "</w:tc>"
            )
        tr_xml.append("<w:tr>" + "".join(tcs) + "</w:tr>")
    return (
        "<w:tbl>"
        "<w:tblPr><w:tblW w:w=\"0\" w:type=\"auto\"/></w:tblPr>"
        "<w:tblGrid><w:gridCol w:w=\"4500\"/><w:gridCol w:w=\"4500\"/></w:tblGrid>"
        + "".join(tr_xml)
        + "</w:tbl>"
    )


def _document_xml(body_nodes: list[str]) -> str:
    return (
        "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>"
        "<w:document xmlns:w=\"http://schemas.openxmlformats.org/wordprocessingml/2006/main\">"
        "<w:body>"
        + "".join(body_nodes)
        + "<w:sectPr><w:pgSz w:w=\"11906\" w:h=\"16838\"/><w:pgMar w:top=\"1440\" w:right=\"1440\" w:bottom=\"1440\" w:left=\"1440\"/></w:sectPr>"
        "</w:body></w:document>"
    )


def _percent(v: float) -> str:
    return f"{(v * 100):.2f}%"


def generate_docx_report(output_path: Path, metrics: dict):
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    files_total = int(metrics.get("files_total", 0))
    generated = int(metrics.get("generated_count", 0))
    compile_rate = float(metrics.get("compile_rate", 0.0))
    pass_rate = float(metrics.get("pass_rate", 0.0))
    branch_cov = float(metrics.get("branch_coverage_pct", 0.0))
    mutation_score = float(metrics.get("mutation_score", 0.0))
    elapsed = float(metrics.get("elapsed_sec_total", 0.0))
    token_total = int((metrics.get("token_usage") or {}).get("total_tokens", 0))
    token_in = int((metrics.get("token_usage") or {}).get("input_tokens", 0))
    token_out = int((metrics.get("token_usage") or {}).get("output_tokens", 0))
    compile_ok = int(metrics.get("compile_ok", 0))
    pass_ok = int(metrics.get("pass_ok", 0))

    failed_compile = generated - compile_ok
    failed_run = compile_ok - pass_ok

    problem_lines = []
    if failed_compile > 0:
        problem_lines.append(f"- {failed_compile} 个生成测试未通过编译，主要集中在 include/符号依赖或宏兼容。")
    if failed_run > 0:
        problem_lines.append(f"- {failed_run} 个可编译测试执行失败，反映断言质量或测试数据构造不足。")
    if mutation_score < 0.5:
        problem_lines.append("- Mutation Score 偏低，说明测试对语义扰动敏感度不足。")
    if not problem_lines:
        problem_lines.append("- 当前批次未发现显著结构性失败点。")

    metric_table = [
        ["指标", "结果"],
        ["Compile Rate", _percent(compile_rate)],
        ["Pass Rate", _percent(pass_rate)],
        ["Branch Coverage", f"{branch_cov:.2f}%"],
        ["Mutation Score", _percent(mutation_score)],
        ["Token (Total)", str(token_total)],
        ["Token (Input)", str(token_in)],
        ["Token (Output)", str(token_out)],
        ["Files Evaluated", str(files_total)],
        ["Tests Generated", str(generated)],
        ["Elapsed (sec)", f"{elapsed:.2f}"],
    ]

    body = []
    body.append(_p("TestGenius C++ 测试评估报告"))
    body.append(_p(f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"))
    body.append(_p(""))

    body.append(_p("一、测试计划"))
    body.append(_p("- 对大型 C++ 项目进行静态分析驱动的单元测试生成。"))
    body.append(_p("- 覆盖生成、编译、执行、覆盖率与变异测试全链路。"))
    body.append(_p("- 输出核心质量与成本指标（含 token 消耗）。"))
    body.append(_p(""))

    body.append(_p("二、测试目的"))
    body.append(_p("- 验证项目在大型 C++ 代码库上的可用性与稳定性。"))
    body.append(_p("- 评估自动生成测试在编译可行性、执行正确性和缺陷检测能力上的表现。"))
    body.append(_p(""))

    body.append(_p("三、测试结果（关键指标）"))
    body.append(_table(metric_table))
    body.append(_p(""))

    body.append(_p("四、问题分析"))
    for line in problem_lines:
        body.append(_p(line))
    body.append(_p(""))

    body.append(_p("五、优化建议"))
    body.append(_p("1. 强化 C++ 生成提示词中的 include/命名空间/fixture 约束，降低编译失败。"))
    body.append(_p("2. 针对 survived mutants 反向补强边界与异常路径用例，提高 Mutation Score。"))
    body.append(_p("3. 按模块设置 token 预算与分层生成策略，优化成本-质量比。"))

    document_xml = _document_xml(body)

    with ZipFile(output_path, "w", compression=ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", CONTENT_TYPES_XML)
        zf.writestr("_rels/.rels", RELS_XML)
        zf.writestr("word/document.xml", document_xml)
