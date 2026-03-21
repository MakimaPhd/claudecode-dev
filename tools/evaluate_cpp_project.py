#!/usr/bin/env python3
"""
Evaluate TestGenius on a large C++ project.

Metrics:
- Compile Rate
- Pass Rate
- Branch Coverage (gcov -b)
- Mutation Score (lightweight fallback mutator)
- Token consumption (from TESTGENIUS_TOKEN_LOG JSONL)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
FAKE_GTEST_INCLUDE = ROOT / "tools" / "fake_gtest" / "include"
FAKE_GTEST_MAIN = ROOT / "tools" / "fake_gtest" / "src" / "gtest_main.cpp"


@dataclass
class RunResult:
    returncode: int
    stdout: str
    stderr: str
    elapsed_sec: float


def run_cmd(cmd: list[str], cwd: Path | None = None, timeout_sec: int = 180) -> RunResult:
    t0 = time.time()
    try:
        p = subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
        return RunResult(
            returncode=p.returncode,
            stdout=p.stdout,
            stderr=p.stderr,
            elapsed_sec=time.time() - t0,
        )
    except subprocess.TimeoutExpired as e:
        return RunResult(
            returncode=124,
            stdout=e.stdout or "",
            stderr=(e.stderr or "") + "\n[timeout]",
            elapsed_sec=time.time() - t0,
        )


def discover_cpp_files(target_dir: Path) -> list[Path]:
    files = []
    for ext in (".cpp", ".cc", ".cxx", ".c", ".h", ".hpp"):
        files.extend(target_dir.rglob(f"*{ext}"))
    files = [f for f in files if f.is_file()]
    files.sort()
    return files


def parse_token_log(path: Path) -> dict[str, Any]:
    by_source: dict[str, dict[str, int]] = {}
    total_input = 0
    total_output = 0
    total_all = 0
    calls = 0
    if not path.exists():
        return {
            "calls": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "by_source": {},
        }

    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        calls += 1
        inp = int(rec.get("input_tokens", 0) or 0)
        out = int(rec.get("output_tokens", 0) or 0)
        ttl = int(rec.get("total_tokens", inp + out) or (inp + out))
        total_input += inp
        total_output += out
        total_all += ttl
        source = ((rec.get("trace") or {}).get("source_file")) or "unknown"
        entry = by_source.setdefault(source, {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "calls": 0})
        entry["input_tokens"] += inp
        entry["output_tokens"] += out
        entry["total_tokens"] += ttl
        entry["calls"] += 1

    return {
        "calls": calls,
        "input_tokens": total_input,
        "output_tokens": total_output,
        "total_tokens": total_all,
        "by_source": by_source,
    }


def compile_test(
    generated_test: Path,
    source_file: Path,
    build_dir: Path,
    eigen_root: Path,
    extra_include_first: Path | None = None,
) -> tuple[bool, Path, RunResult]:
    bin_path = build_dir / (generated_test.stem + ".bin")
    include_dirs = []
    if extra_include_first is not None:
        include_dirs.append(extra_include_first)
    include_dirs.extend(
        [
            FAKE_GTEST_INCLUDE,
            eigen_root,
            eigen_root / "test",
            eigen_root / "unsupported" / "test",
            source_file.parent,
            generated_test.parent,
        ]
    )
    include_args: list[str] = []
    seen: set[str] = set()
    for inc in include_dirs:
        key = str(inc.resolve())
        if key in seen:
            continue
        seen.add(key)
        include_args.extend(["-I", key])

    cmd = [
        "g++",
        "-std=c++17",
        "-O0",
        "-g",
        "--coverage",
        *include_args,
        str(generated_test),
        str(FAKE_GTEST_MAIN),
        "-o",
        str(bin_path),
    ]
    result = run_cmd(cmd, cwd=build_dir, timeout_sec=300)
    return (result.returncode == 0), bin_path, result


def run_binary(bin_path: Path) -> RunResult:
    return run_cmd([str(bin_path)], cwd=bin_path.parent, timeout_sec=180)


def parse_branch_summary(gcov_stdout: str) -> tuple[float, int] | None:
    matches = re.findall(r"Branches executed:([0-9.]+)% of ([0-9]+)", gcov_stdout)
    if not matches:
        return None
    total = 0
    weighted = 0.0
    for pct_s, cnt_s in matches:
        cnt = int(cnt_s)
        pct = float(pct_s)
        if cnt <= 0:
            continue
        total += cnt
        weighted += pct * cnt
    if total == 0:
        return None
    return weighted / total, total


def collect_branch_coverage(bin_path: Path, generated_test_stem: str) -> tuple[float, int] | None:
    gcno = bin_path.parent / f"{bin_path.name}-{generated_test_stem}.gcno"
    if not gcno.exists():
        return None
    result = run_cmd(
        ["gcov", "-b", "-c", gcno.name],
        cwd=bin_path.parent,
        timeout_sec=120,
    )
    merged = (result.stdout or "") + "\n" + (result.stderr or "")
    return parse_branch_summary(merged)


def create_mutants(source_text: str, max_mutants: int) -> list[tuple[str, str]]:
    operators = [
        ("==", "!="),
        ("!=", "=="),
        (">=", "<"),
        ("<=", ">"),
        (">", "<="),
        ("<", ">="),
        (" + ", " - "),
        (" - ", " + "),
        (" * ", " / "),
        (" / ", " * "),
        (" true", " false"),
        (" false", " true"),
    ]
    lines = source_text.splitlines()
    mutants: list[tuple[str, str]] = []
    for li, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if stripped.startswith("//"):
            continue
        for src, dst in operators:
            idx = line.find(src)
            if idx < 0:
                continue
            new_line = line[:idx] + dst + line[idx + len(src):]
            new_lines = list(lines)
            new_lines[li] = new_line
            desc = f"line {li+1}: {src.strip()} -> {dst.strip()}"
            mutants.append((desc, "\n".join(new_lines) + "\n"))
            if len(mutants) >= max_mutants:
                return mutants
    return mutants


def compute_mutation_score(
    generated_test: Path,
    source_file: Path,
    build_dir: Path,
    eigen_root: Path,
    max_mutants: int,
) -> dict[str, Any]:
    source_text = source_file.read_text(encoding="utf-8", errors="replace")
    mutants = create_mutants(source_text, max_mutants=max_mutants)
    killed = 0
    survived = 0
    invalid = 0
    details: list[dict[str, Any]] = []

    if not mutants:
        return {"killed": 0, "survived": 0, "invalid": 0, "score": None, "details": details}

    for i, (desc, mutant_src) in enumerate(mutants, start=1):
        mutant_dir = build_dir / "mutants" / generated_test.stem / f"m{i:03d}"
        mutant_dir.mkdir(parents=True, exist_ok=True)
        mutant_file = mutant_dir / source_file.name
        mutant_file.write_text(mutant_src, encoding="utf-8")

        ok, bin_path, comp = compile_test(
            generated_test=generated_test,
            source_file=source_file,
            build_dir=build_dir,
            eigen_root=eigen_root,
            extra_include_first=mutant_dir,
        )
        if not ok:
            invalid += 1
            details.append({"mutant": i, "desc": desc, "status": "invalid_compile"})
            continue

        run = run_binary(bin_path)
        if run.returncode == 0:
            survived += 1
            details.append({"mutant": i, "desc": desc, "status": "survived"})
        else:
            killed += 1
            details.append({"mutant": i, "desc": desc, "status": "killed"})

    denom = killed + survived
    score = (killed / denom) if denom > 0 else None
    return {"killed": killed, "survived": survived, "invalid": invalid, "score": score, "details": details}


def ensure_import_path():
    import sys
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description="Evaluate TestGenius on a large C++ project.")
    parser.add_argument("--target-dir", default=str(ROOT / "ToBeTested" / "eigen" / "test"))
    parser.add_argument("--eigen-root", default=str(ROOT / "ToBeTested" / "eigen"))
    parser.add_argument("--output-dir", default=str(ROOT / "eval_artifacts"))
    parser.add_argument("--max-files", type=int, default=0, help="0 means all files")
    parser.add_argument("--max-mutants-per-file", type=int, default=3)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()

    ensure_import_path()
    from agents.orchestrator import OrchestratorAgent
    from tools.report_docx import generate_docx_report

    target_dir = Path(args.target_dir).resolve()
    eigen_root = Path(args.eigen_root).resolve()
    out_root = Path(args.output_dir).resolve() / datetime.now().strftime("%Y%m%d_%H%M%S")
    generated_dir = out_root / "generated_tests"
    build_dir = out_root / "build"
    out_root.mkdir(parents=True, exist_ok=True)
    generated_dir.mkdir(parents=True, exist_ok=True)
    build_dir.mkdir(parents=True, exist_ok=True)

    token_log = out_root / "token_usage.jsonl"
    os.environ["TESTGENIUS_TOKEN_LOG"] = str(token_log)

    files = discover_cpp_files(target_dir)
    if args.max_files > 0:
        files = files[:args.max_files]

    orchestrator = OrchestratorAgent(output_dir=str(generated_dir), max_workers=args.workers)

    per_file: list[dict[str, Any]] = []
    generated_count = 0
    compile_ok = 0
    pass_ok = 0
    branch_weighted_sum = 0.0
    branch_total = 0
    mutation_killed = 0
    mutation_survived = 0
    mutation_invalid = 0

    start_all = time.time()

    for idx, src in enumerate(files, start=1):
        print(f"[{idx}/{len(files)}] generate: {src}")
        t0 = time.time()
        entry: dict[str, Any] = {
            "source_file": str(src),
            "generation_elapsed_sec": 0.0,
            "status": "error",
            "test_file": None,
            "compile_ok": False,
            "pass_ok": False,
            "branch_coverage_pct": None,
            "branch_count": None,
            "mutation_score": None,
        }
        try:
            result = orchestrator.run(str(src))
            entry["generation_elapsed_sec"] = time.time() - t0
            entry["status"] = result.get("status", "error")
            entry["test_file"] = result.get("test_file")
        except Exception as e:
            entry["status"] = "error"
            entry["error"] = str(e)

        test_file = entry.get("test_file")
        if not test_file:
            per_file.append(entry)
            continue
        generated_count += 1
        gen_path = Path(test_file)
        if not gen_path.exists():
            per_file.append(entry)
            continue

        ok_compile, bin_path, comp_res = compile_test(
            generated_test=gen_path,
            source_file=src,
            build_dir=build_dir,
            eigen_root=eigen_root,
        )
        entry["compile_ok"] = ok_compile
        entry["compile_elapsed_sec"] = comp_res.elapsed_sec
        if not ok_compile:
            entry["compile_stderr_tail"] = (comp_res.stderr or "")[-2000:]
            per_file.append(entry)
            continue

        compile_ok += 1
        run_res = run_binary(bin_path)
        entry["run_elapsed_sec"] = run_res.elapsed_sec
        entry["pass_ok"] = run_res.returncode == 0
        if entry["pass_ok"]:
            pass_ok += 1
        else:
            entry["run_stderr_tail"] = (run_res.stderr or "")[-2000:]

        br = collect_branch_coverage(bin_path, gen_path.stem)
        if br is not None:
            pct, cnt = br
            entry["branch_coverage_pct"] = pct
            entry["branch_count"] = cnt
            branch_weighted_sum += (pct * cnt)
            branch_total += cnt

        mut = compute_mutation_score(
            generated_test=gen_path,
            source_file=src,
            build_dir=build_dir,
            eigen_root=eigen_root,
            max_mutants=args.max_mutants_per_file,
        )
        entry["mutation_score"] = mut["score"]
        entry["mutation"] = mut
        mutation_killed += mut["killed"]
        mutation_survived += mut["survived"]
        mutation_invalid += mut["invalid"]

        per_file.append(entry)

    elapsed_all = time.time() - start_all

    tokens = parse_token_log(token_log)

    compile_rate = (compile_ok / generated_count) if generated_count else 0.0
    pass_rate = (pass_ok / compile_ok) if compile_ok else 0.0
    branch_cov = (branch_weighted_sum / branch_total) if branch_total else 0.0
    mut_denom = mutation_killed + mutation_survived
    mutation_score = (mutation_killed / mut_denom) if mut_denom else 0.0

    metrics = {
        "target_dir": str(target_dir),
        "eigen_root": str(eigen_root),
        "files_total": len(files),
        "generated_count": generated_count,
        "compile_ok": compile_ok,
        "pass_ok": pass_ok,
        "compile_rate": compile_rate,
        "pass_rate": pass_rate,
        "branch_coverage_pct": branch_cov,
        "branch_total_count": branch_total,
        "mutation_score": mutation_score,
        "mutation_killed": mutation_killed,
        "mutation_survived": mutation_survived,
        "mutation_invalid": mutation_invalid,
        "token_usage": tokens,
        "elapsed_sec_total": elapsed_all,
        "per_file": per_file,
    }

    (out_root / "metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    generate_docx_report(
        output_path=out_root / "TestGenius_Evaluation_Report.docx",
        metrics=metrics,
    )

    print("\n=== Evaluation Complete ===")
    print(f"Output dir: {out_root}")
    print(f"Compile Rate: {compile_rate:.2%}")
    print(f"Pass Rate: {pass_rate:.2%}")
    print(f"Branch Coverage: {branch_cov:.2f}%")
    print(f"Mutation Score: {mutation_score:.2%}")
    print(f"Total Tokens: {tokens['total_tokens']}")


if __name__ == "__main__":
    main()
