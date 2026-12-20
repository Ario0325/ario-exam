#!/usr/bin/env python
"""Local code-review gate for Ario Exam.

Runs the automated checks that every change must pass before human review.
Only the Python standard library is required; Ruff is used as an extra lint
pass when it is installed (``pip install -r requirements-dev.txt``).

Usage:
    python scripts/code_review.py              # full gate, including tests
    python scripts/code_review.py --skip-tests # quick static pass
    python scripts/code_review.py --strict     # treat warnings as failures

Exit code 0 means no errors (and, with ``--strict``, no warnings).
"""

from __future__ import annotations

import argparse
import ast
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_DIRS = [
    "config",
    "AI_Module",
    "Accounts_Module",
    "Attempts_Module",
    "Classes_Module",
    "Core_Module",
    "Exams_Module",
    "Notifications_Module",
    "Questions_Module",
]
SIZE_BUDGET_LINES = 700
SEED_COMMANDS = {"seed_demo.py"}  # data/seed commands are exempt from the size budget


class Report:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def section(self, ok: bool, title: str, details: list[str] | None = None) -> None:
        mark = "PASS" if ok else "FAIL"
        print(f"[{mark}] {title}")
        for detail in details or []:
            print(f"       - {detail}")
        if not ok:
            self.errors.extend(details or [title])

    def warn(self, title: str, details: list[str]) -> None:
        print(f"[WARN] {title}")
        for detail in details:
            print(f"       - {detail}")
        self.warnings.extend(details)

    def skip(self, title: str, reason: str) -> None:
        print(f"[SKIP] {title} ({reason})")


def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def app_python_files(include_tests: bool = True) -> list[Path]:
    files: list[Path] = []
    for directory in APP_DIRS:
        for path in (ROOT / directory).rglob("*.py"):
            parts = set(path.relative_to(ROOT).parts)
            if parts & {"migrations", "__pycache__"}:
                continue
            if not include_tests and path.name.startswith("tests"):
                continue
            files.append(path)
    return sorted(files)


def check_django(report: Report) -> None:
    result = run([sys.executable, "manage.py", "check"])
    ok = result.returncode == 0
    details = []
    if not ok:
        details = [line.strip() for line in (result.stdout + result.stderr).splitlines() if line.strip()]
    report.section(ok, "Django system check", details)

    result = run([sys.executable, "manage.py", "makemigrations", "--check", "--dry-run"])
    ok = result.returncode == 0
    details = [] if ok else ["Model changes exist without a migration; run makemigrations."]
    report.section(ok, "No missing migrations", details)


def _is_test_file(path: Path) -> bool:
    return path.name.startswith("tests")


def _is_seed_command(path: Path) -> bool:
    return path.name in SEED_COMMANDS


def check_unused_imports(report: Report) -> None:
    problems: list[str] = []
    files = app_python_files()
    for path in files:
        source = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source, filename=str(path))
        except SyntaxError as error:  # pragma: no cover - safety net
            problems.append(f"{path.relative_to(ROOT)}:{error.lineno}: syntax error")
            continue
        imported: dict[str, int] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    name = alias.asname or alias.name.split(".")[0]
                    imported.setdefault(name, node.lineno)
            elif isinstance(node, ast.ImportFrom):
                if node.module == "__future__":
                    continue
                for alias in node.names:
                    if alias.name == "*":
                        continue
                    name = alias.asname or alias.name
                    imported.setdefault(name, node.lineno)
        if not imported:
            continue
        used: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                used.add(node.id)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                # Names referenced from string annotations or __all__.
                used.update(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", node.value))
        lines = source.splitlines()
        for name, lineno in sorted(imported.items(), key=lambda item: item[1]):
            if name in used:
                continue
            if lineno <= len(lines) and "noqa" in lines[lineno - 1]:
                continue
            problems.append(f"{path.relative_to(ROOT)}:{lineno}: unused import '{name}'")
    report.section(
        not problems,
        f"Unused imports ({len(files)} Python files scanned)",
        problems,
    )


def check_debug_leftovers(report: Report) -> None:
    problems: list[str] = []
    for path in app_python_files(include_tests=False):
        if _is_test_file(path) or _is_seed_command(path):
            continue
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if re.match(r"^\s*print\(", line):
                problems.append(f"{path.relative_to(ROOT)}:{lineno}: print() left in application code")
            if re.match(r"^\s*except\s*:", line):
                problems.append(f"{path.relative_to(ROOT)}:{lineno}: bare except clause")
    for path in sorted((ROOT / "static" / "js").glob("*.js")):
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if "console.log(" in line or re.search(r"\bdebugger\b", line):
                problems.append(f"{path.relative_to(ROOT)}:{lineno}: debug statement left in JavaScript")
    report.section(not problems, "No debug leftovers (print / bare except / console.log / debugger)", problems)


def _python_corpus() -> str:
    chunks = []
    for path in app_python_files(include_tests=False):
        if not _is_test_file(path):
            chunks.append(path.read_text(encoding="utf-8"))
    return "\n".join(chunks)


def check_dead_assets(report: Report) -> None:
    templates = {p.relative_to(ROOT / "templates").as_posix(): p for p in (ROOT / "templates").rglob("*.html")}
    template_texts = {name: p.read_text(encoding="utf-8") for name, p in templates.items()}
    all_template_text = "\n".join(template_texts.values())
    python_text = _python_corpus()
    js_text = "\n".join(
        p.read_text(encoding="utf-8") for p in sorted((ROOT / "static" / "js").glob("*.js"))
    )
    css_text = "\n".join(
        p.read_text(encoding="utf-8") for p in sorted((ROOT / "static" / "css").glob("*.css"))
    )

    problems: list[str] = []
    for name in template_texts:
        others = "\n".join(value for key, value in template_texts.items() if key != name)
        quoted = (f'"{name}"', f"'{name}'")
        if any(token in python_text for token in quoted):
            continue
        if any(token in others for token in quoted):
            continue
        if any(token in js_text for token in quoted):
            continue
        problems.append(f"templates/{name}: not referenced by any view, template or script")

    assets = [
        p for p in sorted((ROOT / "static").rglob("*"))
        if p.is_file() and p.parts[-2] in {"js", "css", "img", "fonts", "vendor", "art", "cobalt"}
    ]
    haystack = all_template_text + "\n" + python_text + "\n" + js_text + "\n" + css_text
    for asset in assets:
        rel = asset.relative_to(ROOT / "static").as_posix()
        if rel in haystack or asset.name in haystack:
            continue
        problems.append(f"static/{rel}: not referenced anywhere")

    report.section(
        not problems,
        f"No orphan templates or static assets ({len(templates)} templates, {len(assets)} assets)",
        problems,
    )


def check_module_size(report: Report) -> None:
    oversized: list[str] = []
    for path in app_python_files(include_tests=False):
        if _is_test_file(path) or _is_seed_command(path):
            continue
        lines = len(path.read_text(encoding="utf-8").splitlines())
        if lines > SIZE_BUDGET_LINES:
            oversized.append(
                f"{path.relative_to(ROOT)}: {lines} lines (budget {SIZE_BUDGET_LINES}); "
                "split by workflow into a package"
            )
    if oversized:
        report.warn("Module size budget", oversized)
    else:
        report.section(True, f"Module size budget (≤ {SIZE_BUDGET_LINES} lines per logic module)")


def check_ruff(report: Report) -> None:
    executable = shutil.which("ruff")
    if executable is None:
        report.skip("Ruff lint", "not installed - optional: pip install -r requirements-dev.txt")
        return
    result = run([executable, "check", ".", "--output-format", "concise"])
    details = []
    if result.returncode != 0:
        details = [line for line in result.stdout.splitlines() if line.strip()][-15:]
    report.section(result.returncode == 0, "Ruff lint (project rules in pyproject.toml)", details)


def check_tests(report: Report) -> None:
    result = run([sys.executable, "manage.py", "test"])
    output = (result.stdout + "\n" + result.stderr).splitlines()
    summary = [line.strip() for line in output if line.strip().startswith("Ran ") or line.strip() in {"OK", "FAILED"}]
    ok = result.returncode == 0
    report.section(ok, "Django test suite", summary if ok else summary + output[-15:])


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the Ario Exam local code-review gate.")
    parser.add_argument("--skip-tests", action="store_true", help="skip the Django test suite")
    parser.add_argument("--strict", action="store_true", help="treat warnings as failures")
    args = parser.parse_args()

    print("Ario Exam - code review gate")
    print("=" * 60)
    report = Report()
    check_django(report)
    check_unused_imports(report)
    check_debug_leftovers(report)
    check_dead_assets(report)
    check_module_size(report)
    check_ruff(report)
    if args.skip_tests:
        report.skip("Django test suite", "--skip-tests")
    else:
        check_tests(report)

    print("=" * 60)
    failed = bool(report.errors) or (args.strict and bool(report.warnings))
    status = "FAIL" if failed else "PASS"
    print(
        f"Result: {status} "
        f"({len(report.errors)} error(s), {len(report.warnings)} warning(s))"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
