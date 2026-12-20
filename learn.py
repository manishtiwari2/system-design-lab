"""Run the system design lessons and repository checks from any directory."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CHECKS = (
    ("check_readme_output.py",),
    ("make_terminal_svg.py", "--check"),
    ("check_predictions.py",),
    ("check_line_length.py",),
    ("check_code_links.py",),
)


def lessons() -> dict[str, Path]:
    """Numbered chapters and designs, keyed by their path relative to the repo."""
    return {
        path.relative_to(ROOT).as_posix(): path
        for base in (ROOT, ROOT / "designs")
        for path in sorted(base.glob("[0-9][0-9]-*"))
        if path.is_dir() and (path / "demo.py").is_file()
    }


def resolve_lesson(selection: str, available: dict[str, Path]) -> Path:
    # Short IDs refer to chapters (03) or explicitly to designs (designs/03).
    prefix, _, number = selection.rpartition("/")
    short_id = f"{prefix + '/' if prefix else ''}{number.zfill(2)}"
    for name, path in available.items():
        if selection == name or name.startswith(short_id + "-"):
            return path
    raise ValueError(f"Unknown lesson: {selection!r}. Run 'python learn.py list'.")


def run(args: list[str], directory: Path = ROOT) -> int:
    return subprocess.run([sys.executable, *args], cwd=directory).returncode


def test(paths: list[Path], include_repo: bool) -> int:
    failed = False
    for path in paths:
        print(f"\n=== {path.relative_to(ROOT).as_posix()} ===", flush=True)
        failed |= run(["-m", "unittest", "discover"], path) != 0
    if include_repo:
        print("\n=== Repository tests ===", flush=True)
        failed |= run(["-m", "unittest", "discover", "tests"]) != 0
    return int(failed)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="List all chapters and end-to-end designs")
    demo = commands.add_parser("demo", help="Run a demo by ID or folder name")
    demo.add_argument("lesson", help="For example: 03, 03-consistent-hashing, designs/01")
    demo.add_argument("demo_args", nargs=argparse.REMAINDER, help="Arguments for demo.py")
    tests = commands.add_parser("test", help="Run all unit tests or one lesson's tests")
    tests.add_argument("lesson", nargs="?", help="Optional chapter or design ID")
    commands.add_parser("check", help="Run all tests and documentation checks")
    args = parser.parse_args(argv)
    available = lessons()

    if args.command == "list":
        print("\n".join(available))
        return 0
    # "is not None", not truthiness: an empty lesson ID ("") is a mistake to report,
    # not the same as leaving the lesson out.
    if args.command in ("demo", "test") and args.lesson is not None:
        try:
            path = resolve_lesson(args.lesson, available)
        except ValueError as error:
            parser.error(str(error))
        if args.command == "demo":
            return run(["demo.py", *args.demo_args], path)
        return test([path], include_repo=False)

    failed = test(list(available.values()), include_repo=True) != 0
    if args.command == "check":
        for script, *options in CHECKS:
            print(f"\n=== {script} ===", flush=True)
            failed |= run([str(ROOT / "scripts" / script), *options]) != 0
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
