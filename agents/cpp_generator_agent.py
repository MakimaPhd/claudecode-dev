"""
CppGeneratorAgent - Generate Google Test code for C/C++ source files.

Provides two modes:
- run()       : legacy fallback — passes the full source file to Claude in one shot
- run_batch() : structured mode — takes parsed FunctionInfo objects and generates
                targeted tests, chunking large function lists automatically
"""
from pathlib import Path
from core.claude_client import ClaudeClient
from core.ast_parser import FunctionInfo
from core.utils import clean_code_fences
from prompts.templates import (
    CPP_COMBINED_SYSTEM,
    CPP_COMBINED_USER,
    CPP_BATCH_SYSTEM,
    CPP_BATCH_USER,
    CPP_FUNCTION_INFO_TEMPLATE,
    CPP_EIGEN_HINTS,
)

# Extension -> language label (used in prompts)
_LANG_MAP = {
    ".c":   "C",
    ".h":   "C",
    ".cpp": "C++",
    ".hpp": "C++",
    ".cc":  "C++",
    ".cxx": "C++",
}

C_EXTENSIONS   = {".c", ".h"}
CPP_EXTENSIONS = {".cpp", ".hpp", ".cc", ".cxx"}
ALL_EXTENSIONS = C_EXTENSIONS | CPP_EXTENSIONS

# Maximum number of functions sent in a single API call
_CHUNK_SIZE = 10


class CppGeneratorAgent:
    def __init__(self, client: ClaudeClient):
        self.client = client

    # ------------------------------------------------------------------ #
    #  Legacy mode                                                         #
    # ------------------------------------------------------------------ #

    def run(self, source_file: str) -> str:
        """
        Read source_file and ask Claude to generate the corresponding Google
        Test code in a single API call.  Returns the generated .cpp string.
        """
        path = Path(source_file)
        suffix = path.suffix.lower()
        lang = _LANG_MAP.get(suffix, "C++")

        print(f"  [CppGeneratorAgent] generating {lang} tests: {path.name}")

        source_code = path.read_text(encoding="utf-8")

        user_prompt = CPP_COMBINED_USER.format(
            lang=lang,
            filename=path.name,
            source_code=source_code,
        )

        code = self.client.chat(
            CPP_COMBINED_SYSTEM,
            user_prompt,
            max_tokens=8192,
            trace={"pipeline": "cpp", "mode": "legacy", "source_file": source_file},
        )
        code = self._clean_code(code)

        print(f"  [CppGeneratorAgent] done, code length: {len(code)} chars")
        return code

    # ------------------------------------------------------------------ #
    #  Batch mode                                                          #
    # ------------------------------------------------------------------ #

    def run_batch(
        self,
        functions: list,
        source_file: str,
        includes: list = None,
        dependency_context: str = "",
    ) -> str:
        """
        Generate Google Test code for a list of FunctionInfo objects.

        Parameters
        ----------
        functions : list[FunctionInfo]
            Parsed functions to generate tests for.
        source_file : str
            Path to the original source/header file (used for #include and
            Eigen detection).
        includes : list[str], optional
            Additional #include directives found in the source file.
        dependency_context : str, optional
            Extra context (e.g. related type definitions) appended to the
            prompt when non-empty.
        """
        if not functions:
            return ""

        includes = includes or []
        path = Path(source_file)

        # Detect Eigen usage: check include lines or source_file path
        eigen_detected = (
            "eigen" in str(source_file).lower()
            or any("Eigen" in inc for inc in includes)
        )

        system_prompt = CPP_BATCH_SYSTEM
        if eigen_detected:
            system_prompt = system_prompt + "\n\n" + CPP_EIGEN_HINTS
            print("  [CppGeneratorAgent] Eigen library detected — appending Eigen hints")

        print(
            f"  [CppGeneratorAgent] batch mode: {len(functions)} function(s) "
            f"from {path.name}"
        )

        # Chunk when there are many functions
        if len(functions) <= _CHUNK_SIZE:
            code = self._generate_chunk(
                functions=functions,
                source_file=source_file,
                includes=includes,
                dependency_context=dependency_context,
                system_prompt=system_prompt,
                chunk_index=1,
                chunk_total=1,
            )
            return self._clean_code(code)

        # Multiple chunks
        chunks = [
            functions[i : i + _CHUNK_SIZE]
            for i in range(0, len(functions), _CHUNK_SIZE)
        ]
        print(
            f"  [CppGeneratorAgent] splitting into {len(chunks)} chunk(s) "
            f"of up to {_CHUNK_SIZE} functions each"
        )
        code_parts = []
        for idx, chunk in enumerate(chunks, start=1):
            print(f"  [CppGeneratorAgent] chunk {idx}/{len(chunks)} ...")
            part = self._generate_chunk(
                functions=chunk,
                source_file=source_file,
                includes=includes,
                dependency_context=dependency_context,
                system_prompt=system_prompt,
                chunk_index=idx,
                chunk_total=len(chunks),
            )
            code_parts.append(self._clean_code(part))

        return self._merge_cpp_test_codes(code_parts, source_file)

    # ------------------------------------------------------------------ #
    #  Internal helpers                                                    #
    # ------------------------------------------------------------------ #

    def _generate_chunk(
        self,
        functions: list,
        source_file: str,
        includes: list,
        dependency_context: str,
        system_prompt: str,
        chunk_index: int,
        chunk_total: int,
    ) -> str:
        """Build the prompt for one chunk of functions and call the API."""
        path = Path(source_file)

        # Build the structured function descriptions
        functions_info = "\n\n".join(
            self._format_function_info(fn, idx)
            for idx, fn in enumerate(functions, start=1)
        )

        # Determine the header include path (use just the filename for
        # portability; the test file will sit alongside the source)
        header_include = path.name

        # Format extra includes, filtering out Eigen (handled by hints) and
        # standard library headers already implied by gtest
        extra_includes = ", ".join(includes) if includes else "none"

        # Optionally prepend dependency context section
        dep_section = ""
        if dependency_context.strip():
            dep_section = (
                "## Dependency context\n"
                + dependency_context.strip()
                + "\n"
            )

        user_prompt = CPP_BATCH_USER.format(
            filename=path.name,
            dependency_context=dep_section,
            functions_info=functions_info,
            header_include=header_include,
            extra_includes=extra_includes,
        )

        return self.client.chat(
            system_prompt,
            user_prompt,
            max_tokens=16384,
            trace={
                "pipeline": "cpp",
                "mode": "batch_chunk",
                "source_file": source_file,
                "chunk_index": chunk_index,
                "chunk_total": chunk_total,
                "functions_in_chunk": len(functions),
            },
        )

    def _format_function_info(self, fn: FunctionInfo, index: int) -> str:
        """
        Format a single FunctionInfo into the structured description expected
        by CPP_FUNCTION_INFO_TEMPLATE.
        """
        # Build the qualified name: namespace::class::name
        parts = []
        if fn.namespace:
            parts.append(fn.namespace)
        if fn.class_name:
            parts.append(fn.class_name)
        parts.append(fn.name)
        qualified_name = "::".join(parts)

        # Build a readable parameter string: "Type name = default, ..."
        param_strs = []
        for p in fn.params:
            p_type = p.get("type") or ""
            p_name = p.get("name") or ""
            p_default = p.get("default")
            if p_type and p_name:
                token = f"{p_type} {p_name}"
            elif p_type:
                token = p_type
            else:
                token = p_name
            if p_default is not None:
                token += f" = {p_default}"
            param_strs.append(token)
        params_str = ", ".join(param_strs) if param_strs else ""

        # Template parameter string
        template_str = (
            ", ".join(fn.template_params) if fn.template_params else "none"
        )

        return CPP_FUNCTION_INFO_TEMPLATE.format(
            index=index,
            qualified_name=qualified_name,
            namespace=fn.namespace or "global",
            template_params=template_str,
            return_type=fn.return_type or "void",
            name=fn.name,
            params=params_str,
            class_name=fn.class_name or "none",
            access=fn.access_specifier or "public",
            body_source=fn.body_source or "",
        )

    def _merge_cpp_test_codes(self, code_parts: list, source_file: str) -> str:
        """
        Merge multiple generated test code chunks into one file.

        Strategy:
        - Collect all #include lines, deduplicate while preserving order.
        - Discard duplicate include blocks that appear in later chunks.
        - Keep every TEST() / TEST_F() / TEST_P() block from all chunks.
        - Preserve any using-declarations that appear outside TEST blocks.
        """
        if not code_parts:
            return ""
        if len(code_parts) == 1:
            return code_parts[0]

        seen_includes: list[str] = []
        seen_includes_set: set[str] = set()
        test_blocks: list[str] = []
        extra_lines: list[str] = []  # using / namespace / helper code

        for part in code_parts:
            lines = part.splitlines()
            in_test_block = False
            brace_depth = 0
            current_block: list[str] = []

            for line in lines:
                stripped = line.strip()

                # Collect #include lines (deduplicated)
                if stripped.startswith("#include"):
                    if stripped not in seen_includes_set:
                        seen_includes.append(line)
                        seen_includes_set.add(stripped)
                    continue

                # Detect start of a TEST block
                if not in_test_block and (
                    stripped.startswith("TEST(")
                    or stripped.startswith("TEST_F(")
                    or stripped.startswith("TEST_P(")
                    or stripped.startswith("TYPED_TEST(")
                ):
                    in_test_block = True
                    brace_depth = 0
                    current_block = [line]
                    brace_depth += line.count("{") - line.count("}")
                    continue

                if in_test_block:
                    current_block.append(line)
                    brace_depth += line.count("{") - line.count("}")
                    if brace_depth <= 0:
                        # End of TEST block
                        test_blocks.append("\n".join(current_block))
                        current_block = []
                        in_test_block = False
                    continue

                # Everything else that is not blank or a pure closing brace
                # outside a test block: keep as shared setup / using lines
                if stripped and stripped not in {"}", "{"} :
                    if stripped not in {ln.strip() for ln in extra_lines}:
                        extra_lines.append(line)

        # Assemble final file
        sections = []

        if seen_includes:
            sections.append("\n".join(seen_includes))

        if extra_lines:
            sections.append("\n".join(extra_lines))

        if test_blocks:
            sections.append("\n\n".join(test_blocks))

        merged = "\n\n".join(sections)
        print(
            f"  [CppGeneratorAgent] merged {len(code_parts)} chunk(s) into "
            f"{len(test_blocks)} TEST block(s)"
        )
        return merged

    @staticmethod
    def _clean_code(code: str) -> str:
        return clean_code_fences(code, lang_tags=("cpp", "c++", "c"))
