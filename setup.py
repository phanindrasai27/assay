"""The build hook that ships the cases, the claim sets, the examples and the labelled set
inside the package.

They are the product. A proof is a claim about a metric measured on cases, so a wheel without the
cases is a wheel whose every metric refuses to run: `pip install git+...assay` followed by
`assay check` printed eight REFUSED lines, and a stranger who cannot see a proof has not seen one.
setuptools copies a package's Python modules and whatever `package-data` names inside the package
directory, and these directories sit at the repository root, so they are copied into the wheel
here, at `assay/data/`, which is where `assay.cli.project_root` looks when there is no checkout.
"""
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py as _build_py

ROOT = Path(__file__).resolve().parent


class build_py(_build_py):

    def run(self):
        super().run()
        for name in ("cases", "claims", "examples", "external"):
            source = ROOT / name
            if source.is_dir():
                self.copy_tree(str(source), str(Path(self.build_lib) / "assay" / "data" / name))


setup(cmdclass={"build_py": build_py})
