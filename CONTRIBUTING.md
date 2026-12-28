# Contributing to System Design Lab

Thank you for helping make system design practical and runnable. Manish Tiwari maintains this edition. Every chapter follows a consistent format so readers know what to expect.
Please read the short [code of conduct](CODE_OF_CONDUCT.md) too.

## Your first pull request

You need Git and Python 3.11 or newer. There is nothing else to install.

1. Star this repository. You must do this before you contribute. Then pick a [good first issue](https://github.com/manishtiwari2/system-design-lab/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22). Comment that you want to work on it, wait until it is assigned to you, and ask about anything unclear before you start.
2. Fork the repository on GitHub, then clone your fork and create a branch:

   ```bash
   git clone https://github.com/YOUR-USERNAME/system-design-lab.git
   cd system-design-lab
   git switch -c fix/short-description
   ```

3. Make your change and run `python learn.py check`.
4. Commit, push your branch and open a pull request. Put `Closes #<number>` in the description so the issue closes on merge.

CI also runs a basic lint and compile check. It needs nothing from you unless it fails. To run the lint locally (optional): `pip install ruff==0.16.1`, then `ruff check --isolated --select E4,E7,E9,F .`

## Winter of Code Social 2026

This project is part of [Winter of Code Social 2026](https://woc.codesocial.tech). Register there so your merged pull requests earn points.

**Claiming an issue**

- Comment on a `wocs` issue and wait until a maintainer or mentor assigns it to you.
- Take one issue at a time.
- If there is no update for 7 days, the issue may be given to someone else.

**Levels and points**

| Label | Work | Points |
|---|---|---|
| `level 1` | Small and beginner friendly | 2 |
| `level 2` | Moderate: more code or understanding | 5 |
| `level 3` | Large or complex | 11 |

A maintainer or mentor adds `wocs` and one level label to your pull request before merging it. The level cannot change after the merge.

Ask questions on the issue or in the [Code Social Discord](https://discord.gg/MSTNyRSPYW), so others can learn from the answers.

## AI-assisted contributions

You may use AI tools. If you do:

- Say so in the pull request description.
- Understand every line of your change and be ready to explain it.
- Run `python learn.py check` yourself.

## Core rules

1. **Python 3.11+ standard library only.** No `pip install`, no third-party packages. `python demo.py` and `python -m unittest` must work out of the box.
2. **Keep it small.** Aim for ~150 lines or less in the implementation file so a developer can read it in one sitting.
3. **Explain the *why*.** Comment non-obvious lines with *why* they exist, not *what* the syntax does. Define every technical term the first time it appears.
4. **Deterministic demos.** Seed any randomness (for example `random.seed(42)`) so `demo.py` produces consistent output that matches the chapter `README.md`.
5. **Accurate production notes.** Only cite real-world system behavior (Redis, Nginx, DynamoDB, etc.) that you can back up with a link in the **Go further** section.
6. **Lines of 100 characters or less** in every `.py` file, so code reads without scrolling in a diff. `python scripts/check_line_length.py` checks it.
7. **Keep README code links in sync** when moving lines in a chapter's `.py` file. `python scripts/check_code_links.py` checks it.

## Chapter structure

Every chapter lives in a numbered kebab-case folder (`NN-chapter-name/`) and contains exactly five files:

```text
NN-chapter-name/
├── README.md          # lesson following the template below
├── <name>.py          # core implementation (~150 lines)
├── demo.py            # runnable terminal demo importing <name>.py
├── test_<name>.py     # unittest suite covering happy path, edge cases, and core property
└── challenges.py      # 2 exercises for readers: tests that FAIL until the reader builds them
```

`challenges.py` is deliberately not named `test_*.py`, so CI's test discovery skips it. Before adding a challenge, solve it yourself in a scratch copy and check that its tests pass with your solution, the chapter's own tests still pass, and the challenge tests fail without it.

### Chapter README outline

```markdown
# NN · Chapter Name

> One-sentence summary of what this solves.

## The problem
## How it works
## The code
## Run it
## Trade-offs
## How it's done in production
## Interview angle
## Red flags
## Challenges
## Go further
```

## Diagrams

Each chapter has one SVG in `assets/`, named `NN-chapter-name.svg`. Every diagram uses the same palette, and each colour means one thing:

| Role | Colour | Use it for |
|---|---|---|
| Background | `#0B0D10` | An opaque background rect, so the diagram reads the same in light and dark mode |
| Panel | `#12151A` | Boxes: servers, clients, buckets |
| Line | `#262B33` | Borders, edges, dividers |
| Text | `#ECE8E1` | Labels |
| Muted | `#8B919B` | Secondary labels, axes |
| Amber | `#FFB224` | Traffic: requests, data in flight |
| Coral | `#FF5A4E` | Rejected or failed |
| Teal | `#3DD6B5` | Healthy or available |

Keep fills flat (no gradients, glows or shadows), and keep text at 14px or larger.

Each chapter's animated terminal recording (`assets/demos/NN-chapter-name.svg`) is generated from a real run by `python scripts/make_terminal_svg.py`. Regenerate it whenever a demo's output changes: CI checks it with `--check`.

The Anki flashcard deck (`flashcards/system-design-lab.tsv`) is generated from every chapter's "Interview angle" by `python scripts/make_flashcards.py`. Run it whenever you add or edit an interview question: a test fails if the deck and the READMEs differ.

Every chapter's "Predict, then run" section holds experiments: change one line of `demo.py`, then compare with the hidden answer. Each answer has a marker, `<!-- predict: OLD => NEW -->`, followed by a ```` ```text ```` block of lines copied from a real run of the changed demo. `python scripts/check_predictions.py` makes each change in memory, runs the demo and fails if a quoted line is missing, so run it after changing a demo's output. `OLD` must appear exactly once in `demo.py`, and the demo's printed sentences must stay true for every experiment (derive labels from constants, and make claims conditional).

The animated banner is generated by `scripts/make_banner.py`. Edit the script and regenerate the file rather than editing `assets/banner.svg` by hand.

## Submitting a pull request

1. Fork the repository and create a branch from `main`.
2. Run `python demo.py` and `python -m unittest` inside the chapter folder and confirm both pass.
3. Paste the real terminal output of `demo.py` into the chapter's `README.md`, between the `<!-- demo-output:start -->` and `<!-- demo-output:end -->` markers (inside a ```` ```text ```` block).
4. Before opening a pull request, run `python learn.py check` from the repository root to execute the complete local test suite and documentation checks. CI runs these checks on Linux and Windows, and on macOS once a day.
5. Open a pull request describing what you added or changed.

For first-time contributors, GitHub may require maintainer approval before running CI workflows. This is a security measure that helps protect the repository from untrusted workflow runs. If your CI checks are pending, please wait for a maintainer to approve the workflow run.
