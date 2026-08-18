"""Vibe Hero — approve your coding agent's actions with a guitar controller."""

import os

__version__ = "0.2.0"

#: Where the discovered controller mapping lives. Override with
#: VIBE_HERO_MAPPINGS to keep the file outside the checkout (useful when
#: vibe-hero is pip-installed rather than run from a clone).
MAPPINGS_ENV_VAR = "VIBE_HERO_MAPPINGS"

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def mappings_path() -> str:
    """Absolute path to mappings.json.

    Both the listener and `diagnose --template` resolve the path through
    this function, so a template written by diagnose always lands where
    the listener will look for it, whatever the current directory is.
    """
    override = os.environ.get(MAPPINGS_ENV_VAR)
    if override:
        return os.path.abspath(os.path.expanduser(override))
    return os.path.join(_REPO_ROOT, "mappings.json")


def example_mappings_path() -> str:
    """Absolute path to the committed mappings.example.json starting point."""
    return os.path.join(_REPO_ROOT, "mappings.example.json")
