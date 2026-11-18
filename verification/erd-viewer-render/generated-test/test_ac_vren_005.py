# hotdocs-criterion: sha256:cbffbe395a281d2832c09e79edb4091ade05c5f8781458f22519279498dec8db
import re

import erd_viewer_render


REQUIRED_CLASSES = [
    "dmt-viewer",
    "dmt-node",
    "dmt-edge",
    "dmt-minimap",
    "chg-added",
    "chg-changed",
    "chg-dropped",
    "dmt-dim",
    "dmt-highlight",
]


def _strip_comments(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)


def _selector_preludes(css):
    # Text immediately preceding each "{" (rule selectors, and at-rule preludes).
    return re.findall(r"([^{}]*)\{", _strip_comments(css))


def _has_class_selector(css, class_name):
    pattern = re.compile(r"\." + re.escape(class_name) + r"(?![\w-])")
    return any(pattern.search(prelude) for prelude in _selector_preludes(css))


def test_ac_vren_005_stylesheet_defines_all_viewer_classes():
    css = erd_viewer_render.stylesheet()

    assert isinstance(css, str)
    assert css.strip() != ""
    assert "{" in css and "}" in css

    missing = [name for name in REQUIRED_CLASSES if not _has_class_selector(css, name)]
    assert missing == [], "stylesheet() lacks selectors for: " + repr(missing)


def test_ac_vren_005_stylesheet_is_deterministic():
    assert erd_viewer_render.stylesheet() == erd_viewer_render.stylesheet()