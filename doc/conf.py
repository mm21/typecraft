"""
Configuration file for the Sphinx documentation builder.

See: https://www.sphinx-doc.org/en/master/usage/configuration.html
"""

import tomllib
from pathlib import Path

DOC_PATH = Path(__file__).resolve().parent

# -- Project information -------------------------------------------------------

project = "TypeCraft"
copyright = "2026, mm21"
author = "mm21"
release = tomllib.loads((DOC_PATH.parent / "pyproject.toml").read_text())["project"][
    "version"
]

# -- General configuration -----------------------------------------------------

# pyprojkit-general-start
default_role = "any"
toc_object_entries_show_parents = "hide"
# pyprojkit-general-end

extensions = [
    # pyprojkit-extensions-start
    "myst_parser",
    "pyprojkit.sphinx",
    "sphinx.ext.githubpages",
    "sphinx.ext.intersphinx",
    "sphinx_better_fieldlist",
    "sphinx_copybutton",
    # pyprojkit-extensions-end
]

myst_enable_extensions = [
    # pyprojkit-myst-extensions-start
    "attrs_inline",
    "colon_fence",
    "fieldlist",
    # pyprojkit-myst-extensions-end
]

# included in other pages
exclude_patterns = ["_motivation.md"]

# pyprojkit-autodoc2-start
autodoc2_packages = [
    "../src/typecraft",
]
autodoc2_render_plugin = "pyprojkit.sphinx.MystRenderer"
autodoc2_output_dir = "api"
autodoc2_index_template = None
autodoc2_skip_module_regexes = [r".*\._.*"]
autodoc2_hidden_objects = ["dunder", "private"]
autodoc2_class_inheritance = True
autodoc2_docstrings = "all"
# pyprojkit-autodoc2-end

intersphinx_mapping = {
    "python": ("https://docs.python.org/3", None),
    "tomlkit": ("https://tomlkit.readthedocs.io/en/latest", None),
}

# -- Options for HTML output ---------------------------------------------------

# pyprojkit-html-start
html_baseurl = "https://mm21.github.io/typecraft/"
html_theme = "furo"
html_title = f"{project} {release}"
html_static_path = ["_static"]
# pyprojkit-html-end
