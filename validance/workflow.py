"""Workflow declaration — a directed acyclic graph of tasks.

A workflow is a named, ordered collection of tasks with declared
dependencies.  The engine resolves the DAG, executes tasks, manages
file transport, and builds the provenance chain.  The workflow author
only declares the graph.
"""

import hashlib
import json
from typing import Dict, List, Optional

from validance.task import Task


class Workflow:
    """Declare a workflow (a DAG of tasks).

    This is a **definition-only** object — it holds no database handles,
    no execution context, no environment info.  The engine consumes
    this object and wraps it in its own orchestration machinery.

    Args:
        name: Unique workflow identifier (e.g. ``"data.pipeline"``).

    Example::

        from validance import Task, Workflow

        def create_workflow():
            wf = Workflow("data.pipeline")

            extract = Task(
                name="extract",
                docker_image="python:3.11-slim",
                command="python extract.py --output raw.csv",
                output_files={"raw_data": "raw.csv"},
            )

            transform = Task(
                name="transform",
                docker_image="python:3.11-slim",
                command="python transform.py raw.csv cleaned.csv",
                inputs={"raw.csv": "@extract:raw_data"},
                output_files={"cleaned": "cleaned.csv"},
                depends_on=["extract"],
            )

            wf.add_task(extract)
            wf.add_task(transform)
            return wf
    """

    def __init__(self, name: str):
        if not name:
            raise ValueError("Workflow name is required")
        self.name: str = name
        self._tasks: Dict[str, Task] = {}

    # ------------------------------------------------------------------
    # Builder API (fluent)
    # ------------------------------------------------------------------

    def add_task(self, task: Task) -> "Workflow":
        """Add a task to the workflow.  Returns *self* for chaining.

        Raises:
            TypeError:  If *task* is not a :class:`validance.Task`.
            ValueError: If a task with the same name already exists.
        """
        if not isinstance(task, Task):
            raise TypeError(
                f"Expected validance.Task, got {type(task).__name__}. "
                f"Workflow tasks must be declared with the SDK."
            )
        if task.name in self._tasks:
            raise ValueError(
                f"Duplicate task name '{task.name}' in workflow '{self.name}'"
            )
        self._tasks[task.name] = task
        return self

    # ------------------------------------------------------------------
    # Read-only accessors
    # ------------------------------------------------------------------

    @property
    def tasks(self) -> Dict[str, Task]:
        """Read-only copy of the registered tasks."""
        return dict(self._tasks)

    # ------------------------------------------------------------------
    # Contract validation
    # ------------------------------------------------------------------

    def validate(self, existing_tasks: Optional[Dict[str, "Task"]] = None) -> List[str]:
        """Check the workflow definition for structural errors.

        Returns a list of error messages.  An empty list means the
        definition is valid.  Checks performed:

        1. Missing dependencies — a task declares ``depends_on`` a name
           that is not defined in this workflow or ``existing_tasks``.
        2. Circular dependencies — detected via Kahn's algorithm
           (across both this workflow's tasks and ``existing_tasks``).

        Args:
            existing_tasks: Optional dict of tasks from prior workflows
                (e.g. from a continuation chain). New tasks may declare
                dependencies on these. Backward-compatible: ``None`` =
                current behavior.

        Workflow authors can call this for early feedback.  The engine
        also calls it before execution.
        """
        errors: List[str] = []
        task_names = set(self._tasks.keys())

        # Merge with existing tasks for dependency resolution
        all_known = set(task_names)
        if existing_tasks:
            all_known |= set(existing_tasks.keys())

        # --- missing dependencies ---
        for task in self._tasks.values():
            for dep in task.depends_on:
                if dep not in all_known:
                    errors.append(
                        f"Task '{task.name}' depends on '{dep}' "
                        f"which is not defined in workflow '{self.name}'"
                    )

        # --- cycle detection (Kahn's algorithm) ---
        # Include existing tasks in the graph for cross-boundary detection
        all_tasks = dict(self._tasks)
        if existing_tasks:
            all_tasks.update(existing_tasks)
        all_task_names = set(all_tasks.keys())

        in_degree = {name: 0 for name in all_task_names}
        for task in all_tasks.values():
            for dep in task.depends_on:
                if dep in in_degree:
                    in_degree[task.name] += 1

        queue = [n for n, d in in_degree.items() if d == 0]
        visited = 0
        while queue:
            node = queue.pop(0)
            visited += 1
            for task in all_tasks.values():
                if node in task.depends_on:
                    in_degree[task.name] -= 1
                    if in_degree[task.name] == 0:
                        queue.append(task.name)

        if visited != len(all_task_names):
            errors.append(
                f"Circular dependency detected in workflow '{self.name}'"
            )

        return errors

    # ------------------------------------------------------------------
    # Serialization
    # ------------------------------------------------------------------

    def to_dict(self) -> dict:
        """Serialize to a JSON-safe dict.

        Delegates to ``Task.to_dict()`` for each task.

        Tasks are emitted in canonical order: dependency order, with names
        breaking ties inside a level. ``depends_on`` carries the structure, so
        declaration order is not part of the definition's identity, and two
        callers that declare the same DAG in different orders must produce the
        same ``definition_hash``. The order is also the readable one, since a
        task always follows everything it depends on.
        """
        d: dict = {
            "name": self.name,
            "tasks": [t.to_dict() for t in self._canonical_task_order()],
        }
        return d

    def _canonical_task_order(self) -> List["Task"]:
        """Tasks in dependency order, ties broken by name.

        Falls back to name order if the graph has a cycle, so serialization
        stays total; a cyclic workflow fails ``validate()`` and can never be
        registered, so its canonical form carries no meaning.
        """
        tasks = self._tasks
        pending = {
            name: {d for d in t.depends_on if d in tasks}
            for name, t in tasks.items()
        }
        ordered: List[str] = []
        while pending:
            ready = sorted(n for n, deps in pending.items() if not deps)
            if not ready:  # cycle
                return [tasks[n] for n in sorted(tasks)]
            ordered.extend(ready)
            for n in ready:
                del pending[n]
            for deps in pending.values():
                deps.difference_update(ready)
        return [tasks[n] for n in ordered]

    def to_json(self, indent=None) -> str:
        """Canonical JSON string (deterministic, sorted keys)."""
        return json.dumps(
            self.to_dict(),
            sort_keys=True,
            separators=(',', ':') if indent is None else None,
            indent=indent,
        )

    @property
    def definition_hash(self) -> str:
        """SHA-256 of the canonical JSON representation."""
        return hashlib.sha256(self.to_json().encode('utf-8')).hexdigest()
