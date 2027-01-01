"""metrics: the metrics this package ships, found by looking, not by a list someone maintains.

A metric is a module in this directory. The checker imports every one of them, so a metric that
does not declare how to prove it is a metric the package refuses to ship. That is the whole
mechanism: the rule is not a convention in a contributing guide, it is the discovery loop.
"""
from __future__ import annotations

import importlib
import importlib.util
import pkgutil
import sys
from pathlib import Path

HERE = Path(__file__).parent

#: what a deterministic metric must declare to be proved
REQUIRED = ("command", "claim_set", "threshold", "known_right", "known_wrong", "declared_miss")

#: what a judge metric must declare instead: a labelled set it did not write, and the agreement it
#: said in advance it would have to reach
REQUIRED_JUDGE = ("command", "claim_set", "threshold", "labelled", "agreement_bar")


class NoProof(Exception):
    """A metric with no assay of itself."""


def discover(package: str = "assay", directory=None) -> dict:
    """Every metric module in a package's metrics directory, by name.

    The directory is a parameter because the checker has to be able to look at a copy: a test
    that adds a metric with no proof and asserts the checker refuses it is only a test if the
    checker reads the copy rather than the package that is already imported.
    """
    directory = Path(directory) if directory else HERE
    out = {}
    for info in sorted(pkgutil.iter_modules([str(directory)]), key=lambda i: i.name):
        if info.name.startswith("_"):
            continue
        out[info.name] = importlib.import_module("%s.metrics.%s" % (package, info.name))
    return out


def load_package(root, name: str = "assay_scanned"):
    """Import the package that lives at ``root`` under its own name, so a copy can be checked."""
    root = Path(root)
    pkg_dir = root / "assay"
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    for key in [k for k in sys.modules if k == name or k.startswith(name + ".")]:
        del sys.modules[key]
    spec = importlib.util.spec_from_file_location(
        name, pkg_dir / "__init__.py", submodule_search_locations=[str(pkg_dir)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def proof_of(name: str, module) -> dict:
    """The metric's declared proof, refused if it is missing or incomplete."""
    proof = getattr(module, "PROOF", None)
    if not isinstance(proof, dict):
        raise NoProof(
            "%s ships no PROOF. A metric without an assay of itself is not shipped here: it can "
            "report a score nobody has any reason to believe. Add a PROOF dict naming the "
            "command that proves it and the case files it is proved on." % name)
    required = REQUIRED_JUDGE if getattr(module, "KIND", "deterministic") == "judge" else REQUIRED
    missing = [k for k in required if proof.get(k) in (None, "")]
    if missing:
        raise NoProof("%s declares a PROOF with no %s" % (name, ", ".join(missing)))
    return proof
