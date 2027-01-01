"""Check external HTTP(S) links in tracked Markdown files.

Reports dead links (file:line) separately from bot-blocked or rate-limited sites
(HTTP 403, 429, 999) so CI surfaces broken sources without false alarms.
Run it from anywhere: python scripts/check_external_links.py
"""

from __future__ import annotations

import argparse
import concurrent.futures
import re
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent.parent
FENCE_OPEN = re.compile(r"^\s*(`{3,}|~{3,})")
URL_RE = re.compile(r"https?://[^\s<>)\]]+")
BLOCKED_STATUSES = {403, 429, 999}
USER_AGENT = "Mozilla/5.0 (compatible; system-design-lab-link-checker/1.0)"
DEFAULT_TIMEOUT = 10.0


@dataclass(frozen=True)
class LinkRef:
    file: str
    line: int
    url: str


@dataclass(frozen=True)
class CheckResult:
    url: str
    status: int | None
    error: str | None = None

    @property
    def is_blocked(self) -> bool:
        return self.status in BLOCKED_STATUSES

    @property
    def is_dead(self) -> bool:
        if self.is_blocked:
            return False
        if self.status is None:
            return True
        return self.status >= 400


def _markdown_files(root: Path) -> list[Path]:
    if (root / ".git").exists():
        result = subprocess.run(
            ["git", "ls-files", "-z", "--", "*.md"],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        if result.returncode == 0:
            return sorted(
                root / p for p in result.stdout.split("\0") if p and (root / p).is_file()
            )
    return sorted(
        p
        for p in root.rglob("*.md")
        if not any(part.startswith(".") for part in p.relative_to(root).parts)
    )


def _clean_url(raw: str) -> str:
    return raw.rstrip(".,;:!?'\"")


def extract_external_links(root: Path) -> list[LinkRef]:
    """Return all external HTTP(S) links outside fenced code blocks under `root`."""
    refs: list[LinkRef] = []
    for md in _markdown_files(root):
        rel_md = md.relative_to(root).as_posix()
        fence: tuple[str, int] | None = None
        for line_no, text in enumerate(md.read_text(encoding="utf-8").splitlines(), start=1):
            stripped = text.strip()
            if fence is not None:
                char, length = fence
                if len(stripped) >= length and set(stripped) == {char}:
                    fence = None
                continue
            if open_match := FENCE_OPEN.match(text):
                marker = open_match.group(1)
                if marker[0] != "`" or "`" not in text[open_match.end():]:
                    fence = (marker[0], len(marker))
                    continue
            for match in URL_RE.finditer(text):
                url = _clean_url(match.group(0))
                if url:
                    refs.append(LinkRef(file=rel_md, line=line_no, url=url))
    return refs


def fetch_status(url: str, timeout: float = DEFAULT_TIMEOUT) -> CheckResult:
    """Fetch HTTP status using HEAD, falling back to GET when HEAD is rejected."""
    headers = {"User-Agent": USER_AGENT}
    for method in ("HEAD", "GET"):
        req = urllib.request.Request(url, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return CheckResult(url=url, status=resp.status)
        except urllib.error.HTTPError as exc:
            if method == "HEAD" and exc.code in (403, 405, 501):
                continue
            return CheckResult(url=url, status=exc.code, error=str(exc.reason))
        except Exception as exc:  # noqa: BLE001
            if method == "HEAD":
                continue
            return CheckResult(url=url, status=None, error=str(exc))
    return CheckResult(url=url, status=None, error="request failed")


def check_links(
    refs: list[LinkRef],
    fetcher: Callable[[str], CheckResult] = fetch_status,
    max_workers: int = 8,
) -> tuple[list[tuple[LinkRef, CheckResult]], list[tuple[LinkRef, CheckResult]]]:
    """Return `(dead, blocked)` lists of `(LinkRef, CheckResult)`."""
    unique_urls = sorted({ref.url for ref in refs})
    results: dict[str, CheckResult] = {}
    if max_workers <= 1 or len(unique_urls) <= 1:
        for url in unique_urls:
            results[url] = fetcher(url)
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
            for res in pool.map(fetcher, unique_urls):
                results[res.url] = res

    dead: list[tuple[LinkRef, CheckResult]] = []
    blocked: list[tuple[LinkRef, CheckResult]] = []
    for ref in refs:
        res = results[ref.url]
        if res.is_blocked:
            blocked.append((ref, res))
        elif res.is_dead:
            dead.append((ref, res))
    return dead, blocked


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args(argv)

    refs = extract_external_links(ROOT)
    unique_count = len({r.url for r in refs})
    print(f"Checking {unique_count} unique external link(s) ({len(refs)} occurrence(s))...")

    dead, blocked = check_links(
        refs,
        fetcher=lambda url: fetch_status(url, timeout=args.timeout),
        max_workers=args.workers,
    )

    if blocked:
        print(f"\nBot-blocked / rate-limited ({len(blocked)} occurrence(s), not counted as dead):")
        for ref, res in blocked:
            print(f"  {ref.file}:{ref.line}: {ref.url} -> HTTP {res.status}")

    if dead:
        print(f"\nDead links ({len(dead)} occurrence(s)):")
        for ref, res in dead:
            detail = f"HTTP {res.status}" if res.status is not None else (res.error or "error")
            print(f"  {ref.file}:{ref.line}: {ref.url} -> {detail}")
        return 1

    print("\nNo dead external links found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())