from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts import check_external_links as cel


class TestCheckExternalLinks(unittest.TestCase):
    def test_extract_skips_fenced_code_and_strips_trailing_punctuation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            doc = root / "README.md"
            doc.write_text(
                "\n".join(
                    [
                        "See [docs](https://example.com/ok), or https://example.org/info.",
                        "```bash",
                        "curl [https://ignored.example/in-fence](https://ignored.example/in-fence)",
                        "```",
                        "And https://example.net/final!",
                    ]
                ),
                encoding="utf-8",
            )
            refs = cel.extract_external_links(root)
            self.assertEqual(
                [(r.file, r.line, r.url) for r in refs],
                [
                    ("README.md", 1, "https://example.com/ok"),
                    ("README.md", 1, "https://example.org/info"),
                    ("README.md", 5, "https://example.net/final"),
                ],
            )

    def test_check_links_separates_dead_and_bot_blocked(self) -> None:
        refs = [
            cel.LinkRef("a.md", 1, "https://ok.example"),
            cel.LinkRef("a.md", 2, "https://blocked.example"),
            cel.LinkRef("a.md", 3, "https://ratelimit.example"),
            cel.LinkRef("b.md", 4, "https://missing.example"),
            cel.LinkRef("b.md", 5, "https://timeout.example"),
        ]
        mapping = {
            "https://ok.example": cel.CheckResult("https://ok.example", 200),
            "https://blocked.example": cel.CheckResult("https://blocked.example", 403),
            "https://ratelimit.example": cel.CheckResult("https://ratelimit.example", 429),
            "https://missing.example": cel.CheckResult("https://missing.example", 404),
            "https://timeout.example": cel.CheckResult(
"https://timeout.example", None, "timed out"
),
        }

        dead, blocked = cel.check_links(refs, fetcher=lambda url: mapping[url], max_workers=1)

        self.assertEqual([r.url for r, _ in blocked], [
            "https://blocked.example",
            "https://ratelimit.example",
        ])
        self.assertEqual([(r.file, r.line, r.url) for r, _ in dead], [
            ("b.md", 4, "https://missing.example"),
            ("b.md", 5, "https://timeout.example"),
        ])

    def test_check_links_deduplicates_fetcher_calls(self) -> None:
        calls: list[str] = []

        def fake_fetch(url: str) -> cel.CheckResult:
            calls.append(url)
            return cel.CheckResult(url, 200)

        refs = [
            cel.LinkRef("a.md", 1, "https://same.example"),
            cel.LinkRef("b.md", 9, "https://same.example"),
        ]
        dead, blocked = cel.check_links(refs, fetcher=fake_fetch, max_workers=1)
        self.assertEqual(dead, [])
        self.assertEqual(blocked, [])
        self.assertEqual(calls, ["https://same.example"])


if __name__ == "__main__":
    unittest.main()