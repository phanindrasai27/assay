"""Regenerate the README's `assay check` transcripts from runs, one block per environment.

The page shows two, because there are two readers: a stranger who installed the package, and
somebody working in a checkout with the family's reader installed. One block that silently showed
the better environment is what put a red on the build: the guard compared a checkout's transcript
with a bare clone's output and the block was the wrong one for the page.

  installed   `pip install git+...assay && assay check`, in a directory that is not a checkout,
              with no family reader: every metric proved, and the two family steps named as not
              attempted. This is the block the page leads with, because it is what a stranger sees.
  checkout    the same command in a checkout with the family's reader: the command ids resolve and
              the claim set is read.

    python3 scripts/transcript.py            # print any difference, exit 1 if there is one
    python3 scripts/transcript.py --write    # rewrite both blocks
"""
from __future__ import annotations

import difflib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
INSTALLED = ("<!-- check-transcript:start -->", "<!-- check-transcript:end -->")
CHECKOUT = ("<!-- check-transcript-checkout:start -->", "<!-- check-transcript-checkout:end -->")
DATA_DIRS = ("cases", "claims", "examples", "external")


def _as_block(stdout: str) -> str:
    lines = stdout.rstrip("\n").splitlines()
    if lines and lines[0].strip() == "assay check":
        lines = lines[1:]
    while lines and not lines[0].strip():
        lines.pop(0)
    return "\n".join(["```", "$ assay check", ""] + lines + ["```"])


def _wheel_layout(tmp: Path) -> Path:
    """The package as a wheel installs it: the modules, and the data setup.py's build_py copies.

    This is the same copy the build hook makes, in the same place, so the run below is a run of
    the installed layout rather than a run of a checkout pretending to be one.
    """
    import assay

    package = tmp / "assay"
    shutil.copytree(Path(assay.__file__).parent, package,
                    ignore=shutil.ignore_patterns("__pycache__", "data"))
    (package / "data").mkdir()
    for name in DATA_DIRS:
        # linked rather than copied: the build hook copies the bytes, and this needs the shape
        (package / "data" / name).symlink_to(ROOT / name)
    return tmp


def render_installed() -> str:
    """What `pip install git+...assay && assay check` prints, with no family reader."""
    with tempfile.TemporaryDirectory(prefix="assay-installed-") as tmp:
        root = _wheel_layout(Path(tmp))
        elsewhere = Path(tmp) / "elsewhere"
        elsewhere.mkdir()
        script = ("import sys; sys.modules['basis'] = None\n"
                  "from assay.cli import main\n"
                  "raise SystemExit(main(['check']))\n")
        done = subprocess.run([sys.executable, "-c", script], cwd=str(elsewhere),
                              env=dict(os.environ, PYTHONPATH=str(root)),
                              capture_output=True, text=True)
        return _as_block(done.stdout)


def render_checkout(no_run_ids: bool = False) -> str:
    """What the same command prints in a checkout with the family's reader installed.

    `no_run_ids` is for the guard: the ids include the test suite, and a guard inside that suite
    that ran them would run the suite inside the suite. The block itself is generated with them.
    """
    argv = [sys.executable, "-m", "assay.cli", "check"] + (["--no-run-ids"] if no_run_ids else [])
    done = subprocess.run(argv, cwd=str(ROOT), capture_output=True, text=True)
    return _as_block(done.stdout)


RENDERERS = {"installed": render_installed, "checkout": render_checkout}


def block(text: str, markers) -> str:
    start = text.index(markers[0]) + len(markers[0])
    return text[start:text.index(markers[1])].strip("\n")


def replaced(text: str, markers, new_block: str) -> str:
    start = text.index(markers[0]) + len(markers[0])
    end = text.index(markers[1])
    return text[:start] + "\n" + new_block + "\n" + text[end:]


def main(argv) -> int:
    text = README.read_text(encoding="utf-8")
    worst = 0
    for name, markers in (("installed", INSTALLED), ("checkout", CHECKOUT)):
        new = RENDERERS[name]()
        if "--write" in argv:
            text = replaced(text, markers, new)
            print("%s transcript regenerated from a run" % name)
            continue
        diff = list(difflib.unified_diff(block(text, markers).splitlines(), new.splitlines(),
                                         "README.md (%s)" % name, "a run of this tree",
                                         lineterm=""))
        if diff:
            worst = 1
            print("\n".join(diff))
    if "--write" in argv:
        README.write_text(text, encoding="utf-8")
        return 0
    if worst:
        print("\nregenerate them: python3 scripts/transcript.py --write")
    else:
        print("both transcripts are what this tree prints")
    return worst


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
