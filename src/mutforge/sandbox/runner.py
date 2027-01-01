"""Sandboxed test execution backend with traceback compression and failure signatures."""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
import time
from abc import ABC, abstractmethod
from pathlib import Path

from mutforge.protocol.models import TestRunResult

NODE_RESULT_RE = re.compile(r"^([^\s]+::[^\s]+)\s+(PASSED|FAILED|ERROR)\b", re.MULTILINE)
SUMMARY_FAILED_RE = re.compile(r"^(?:FAILED|ERROR)\s+([^\s]+::[^\s]+)", re.MULTILINE)
SUMMARY_COUNT_RE = re.compile(r"(\d+)\s+(passed|failed|error|errors)\b")
HEX_ADDR_RE = re.compile(r"0x[0-9a-fA-F]+")
FLOAT_LITERAL_RE = re.compile(r"\b\d+\.\d+\b")


def compress_pytest_output(raw_output: str, max_chars: int = 4000) -> str:
    """Keep assertion/traceback signal while dropping repetitive pytest noise."""
    has_failure = any(
        token in raw_output for token in ("FAILED", "ERROR", "Traceback", "AssertionError")
    )
    cleaned_lines: list[str] = []
    omitted_passed = 0
    for line in raw_output.splitlines():
        if line.startswith(("platform ", "cachedir:", "rootdir:", "plugins:", "collecting ...")):
            continue
        if has_failure and " PASSED" in line and "::" in line:
            omitted_passed += 1
            continue
        cleaned_lines.append(line)
    if omitted_passed:
        cleaned_lines.insert(0, f"[{omitted_passed} passed verbose test lines omitted]")
    text = "\n".join(cleaned_lines).strip()
    if len(text) <= max_chars:
        return text
    head = text[: int(max_chars * 0.45)]
    tail = text[-int(max_chars * 0.50) :]
    omitted = len(text) - len(head) - len(tail)
    return f"{head}\n\n... [{omitted} chars omitted by MutForge log compressor] ...\n\n{tail}"


def build_failure_signature(failed_tests: list[str], raw_output: str, exit_code: int) -> str:
    """Build a deterministic signature to detect oscillation / repeated identical failures."""
    if exit_code == 0:
        return ""
    error_lines = [
        FLOAT_LITERAL_RE.sub("NUM", HEX_ADDR_RE.sub("0xADDR", line.strip()))
        for line in raw_output.splitlines()
        if line.strip().startswith(("E   ", "FAILED ", "ERROR ", "SyntaxError", "ImportError"))
    ][:8]
    canonical = "|".join(sorted(set(failed_tests))) + "||" + "|".join(error_lines)
    return hashlib.sha1(canonical.encode("utf-8", errors="ignore")).hexdigest()[:12]


class SandboxBackend(ABC):
    """Execution backend seam (LocalSubprocessSandbox in v0.1, DockerSandbox in v0.5)."""

    @abstractmethod
    def run_pytest(
        self,
        workspace_dir: Path,
        args: list[str] | None = None,
        timeout_seconds: float = 30.0,
    ) -> TestRunResult:
        """Run pytest inside the target workspace and return structured results."""


class LocalSubprocessSandbox(SandboxBackend):
    """Isolated local subprocess runner with strict timeout and structured pytest parsing."""

    def run_pytest(
        self,
        workspace_dir: Path,
        args: list[str] | None = None,
        timeout_seconds: float = 30.0,
    ) -> TestRunResult:
        cmd = [sys.executable, *(args or ["-m", "pytest", "-v", "--tb=short"])]
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONPATH"] = str(workspace_dir) + (
            os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
        )

        t0 = time.perf_counter()
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(workspace_dir),
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
            duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            raw_output = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
            return self._parse_result(proc.returncode, raw_output, duration_ms)
        except subprocess.TimeoutExpired as exc:
            duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            raw = f"TIMEOUT after {timeout_seconds}s\n{(exc.stdout or '')}\n{(exc.stderr or '')}"
            return TestRunResult(
                passed=False,
                exit_code=124,
                error_count=1,
                failure_signature="timeout",
                compressed_output=compress_pytest_output(raw),
                raw_output=raw,
                duration_ms=duration_ms,
            )

    def _parse_result(self, exit_code: int, raw_output: str, duration_ms: float) -> TestRunResult:
        passed_tests: list[str] = []
        failed_tests: list[str] = []
        for match in NODE_RESULT_RE.finditer(raw_output):
            node_id, status = match.group(1), match.group(2)
            if status == "PASSED":
                passed_tests.append(node_id)
            elif node_id not in failed_tests:
                failed_tests.append(node_id)
        for match in SUMMARY_FAILED_RE.finditer(raw_output):
            node_id = match.group(1)
            if node_id not in failed_tests:
                failed_tests.append(node_id)

        counts = {"passed": 0, "failed": 0, "error": 0}
        summary_tail = "\n".join(raw_output.splitlines()[-6:])
        for count_str, kind in SUMMARY_COUNT_RE.findall(summary_tail):
            norm = "error" if kind.startswith("error") else kind
            counts[norm] = int(count_str)

        passed_count = max(counts["passed"], len(passed_tests))
        failed_count = max(counts["failed"], len([t for t in failed_tests]))
        error_count = counts["error"]
        total_count = passed_count + failed_count + error_count
        # Exit code 5 means "no tests collected" -> treat as not passed.
        passed = exit_code == 0 and passed_count > 0

        return TestRunResult(
            passed=passed,
            exit_code=exit_code,
            passed_count=passed_count,
            failed_count=failed_count,
            error_count=error_count,
            total_count=total_count,
            passed_tests=passed_tests,
            failed_tests=failed_tests,
            failure_signature=build_failure_signature(failed_tests, raw_output, exit_code),
            compressed_output=compress_pytest_output(raw_output),
            raw_output=raw_output,
            duration_ms=duration_ms,
        )
