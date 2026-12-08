"""Validance SDK — Contract Interface

This is the ONLY module that workflow definitions should import.
All workflow interactions with the Validance engine pass through this
interface.  Engine internals are not exposed.

    from validance import Task, Workflow

Contract versioning (semver):
    Patch  — bug fixes, no behavioral change, no revalidation.
    Minor  — new features, backward compatible, no revalidation.
    Major  — breaking change, revalidation required.
"""

__contract_version__ = "0.3.0"

from validance.task import Task, deep_freeze
from validance.workflow import Workflow


__all__ = [
    "Task",
    "Workflow",
    "deep_freeze",
    "__contract_version__",
]
