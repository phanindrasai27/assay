"""Regenerate the README's `assay check` transcript from a real run of this tree.

The transcript had drifted three ways at once: it said "5 of 5 command id(s)" where the registry
declares twelve, it listed two metrics where the package ships eight, and it gave a not-attempted
reason that had been reworded since. Three counts of one thing, each written by hand at a
different time. Correcting the numbers would have gone stale the same way, so the block is
generated here, and `tests/test_docs.py` fails when it stops matching a run of the tree.

    python3 scripts/transcript.py            # print the difference, exit 1 if there is one
    python3 scripts/transcript.py --write    # rewrite the block in README.md
"""
from __future__ import annotations

import difflib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
START = "<!-- check-transcript:start -->"
END = "<!-- check-transcript:end -->"


def run_check(*args) -> str:
    done = subprocess.run([sys.executable, "-m", "assay.cli", "check", *args],
                          cwd=str(ROOT), capture_output=True, text=True)
    return done.stdout


def render(*args) -> str:
    """The transcript block, from a real run. `args` narrows the run, for the tests."""
    lines = run_check(*args).rstrip("\n").splitlines()
    if lines and lines[0].strip() == "assay check":
        lines = lines[1:]
    while lines and not lines[0].strip():
        lines.pop(0)
    return "\n".join(["```", "$ assay check", ""] + lines + ["```"])


def block(readme_text: str) -> str:
    start = readme_text.index(START) + len(START)
    return readme_text[start:readme_text.index(END)].strip("\n")


def replaced(readme_text: str, new_block: str) -> str:
    start = readme_text.index(START) + len(START)
    end = readme_text.index(END)
    return readme_text[:start] + "\n" + new_block + "\n" + readme_text[end:]


def main(argv) -> int:
    text = README.read_text(encoding="utf-8")
    new = render()
    if "--write" in argv:
        README.write_text(replaced(text, new), encoding="utf-8")
        print("README.md: check transcript regenerated from a run of this tree")
        return 0
    diff = list(difflib.unified_diff(block(text).splitlines(), new.splitlines(),
                                     "README.md", "a run of this tree", lineterm=""))
    if not diff:
        print("the transcript is what this tree prints")
        return 0
    print("\n".join(diff))
    print("\nregenerate it: python3 scripts/transcript.py --write")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
