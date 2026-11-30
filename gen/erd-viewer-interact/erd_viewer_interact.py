"""ERD viewer interaction: the browser-side explorer asset."""

import os


def asset_text():
    path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "static", "explorer.js"
    )
    with open(path, encoding="utf-8", newline="") as fh:
        return fh.read()
