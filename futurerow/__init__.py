"""Exercise one trusted SQLite write against hypothetical schema changes."""

from .core import CaseError, check, replay_sql

__all__ = ["CaseError", "check", "replay_sql"]
__version__ = "0.1.0"
