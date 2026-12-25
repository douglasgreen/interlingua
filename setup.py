"""Setuptools build configuration that bundles data files into distributions.

Canonical grammar, lexicon, and schema files live at the repository root
(``grammar/``, ``data/lexicon/``, and ``docs/spec/v0.2/ast.schema.json``) so the
source checkout keeps one authoritative copy. This ``build_py`` step copies them
into ``interlingua/data/`` inside the build tree, and ``MANIFEST.in`` includes
the originals in sdists, so wheel, sdist-to-wheel, and editable installs all
work. At runtime, modules prefer the packaged ``interlingua/data/`` copy and
fall back to the repository-root paths in a source checkout.
"""

from __future__ import annotations

from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py

ROOT = Path(__file__).resolve().parent

# (source path relative to ROOT, destination path relative to interlingua/)
BUNDLED_FILES = (
    ("grammar/interlingua.lark", "data/grammar/interlingua.lark"),
    ("docs/spec/v0.2/ast.schema.json", "data/spec/v0.2/ast.schema.json"),
    (
        "docs/spec/v0.2/envelope.schema.json",
        "data/spec/v0.2/envelope.schema.json",
    ),
    (
        "data/corpora/smoke/v0.2/smoke.json",
        "data/corpora/smoke/v0.2/smoke.json",
    ),
    ("data/lexicon/README.md", "data/lexicon/README.md"),
)


class BuildPyWithData(build_py):
    def run(self) -> None:
        super().run()
        package_dir = Path(self.build_lib) / "interlingua"
        for source_rel, target_rel in BUNDLED_FILES:
            source = ROOT / source_rel
            if not source.is_file():
                raise RuntimeError(
                    f"required data file missing from build tree: {source}"
                )
            target = package_dir / target_rel
            target.parent.mkdir(parents=True, exist_ok=True)
            self.copy_file(str(source), str(target))

        lexicon_root = ROOT / "data" / "lexicon"
        if not lexicon_root.is_dir():
            raise RuntimeError(f"lexicon data directory missing: {lexicon_root}")
        for source in sorted(lexicon_root.rglob("*.json")):
            target = (
                package_dir / "data" / "lexicon" / source.relative_to(lexicon_root)
            )
            target.parent.mkdir(parents=True, exist_ok=True)
            self.copy_file(str(source), str(target))


setup(cmdclass={"build_py": BuildPyWithData})
