"""Task declaration — the unit of work in a Validance workflow.

A task is an isolated, containerized computation with declared inputs,
outputs, and dependencies.  The engine handles execution, storage,
hashing, and audit logging.  The workflow author only declares intent.
"""

import warnings
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Dict, List, Optional


# ---------------------------------------------------------------------------
# Deep-freeze utility
# ---------------------------------------------------------------------------

def deep_freeze(obj: Any) -> Any:
    """Recursively make a JSON-like structure immutable.

    - ``dict``  → ``MappingProxyType`` (read-only mapping)
    - ``list``  → ``tuple``            (immutable sequence)
    - primitives (str, int, float, bool, None) are already immutable.

    The returned tree shares no mutable references with *obj*, so the
    caller's data cannot be modified through the frozen view.
    """
    if isinstance(obj, dict):
        return MappingProxyType({k: deep_freeze(v) for k, v in obj.items()})
    if isinstance(obj, list):
        return tuple(deep_freeze(item) for item in obj)
    return obj


# ---------------------------------------------------------------------------
# Task dataclass
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Task:
    """Declare a containerized task.

    This is a **definition-only** object — it holds no execution state,
    no database handles, no storage references.  The engine consumes
    this object and wraps it in its own execution machinery.

    Attributes:
        name:         Unique identifier within the workflow.
        command:      Shell command executed inside the container.
        docker_image: Docker image (tag or digest).  ``None`` means the
                      engine's ``DEFAULT_DOCKER_IMAGE`` setting applies.
        inputs:       Mapping of *filename-inside-container* → source.
                      Sources can be:
                        ``"@task_name:output"``  output of a prior task
                        ``"${parameter_name}"``  runtime parameter
                        ``"azure://..."``        direct storage URI
                        ``"path/to/file"``       relative to the engine's
                                                   working directory, so it
                                                   resolves only where the
                                                   engine shares a filesystem
                                                   with the declaration
        implementation:
                      Mapping of *filename-inside-container* → source, with
                      the same source forms as ``inputs``. Declares what the
                      task **is** rather than what it is run on: the script
                      it executes, a rules file, a model.

                      The distinction is not cosmetic. Both stage identically
                      and both are hashed, but only implementation artifacts
                      contribute to the identity of the implementation that
                      ran. Data is expected to differ between runs, so putting
                      it in that identity would make every run a different
                      implementation. Conversely, code reaching a task as an
                      ordinary input leaves the implementation unidentified,
                      which is the gap this field closes.

                      A name may not appear in both dicts, since both stage to
                      one directory.
        outputs:      **Deprecated.** Use ``output_files`` dict instead.
                      Mapping of *variable_name* → output filename.
                      If provided when ``output_files`` is empty, merged
                      into ``output_files`` during normalization.
        output_files: Mapping of *variable_name* → output filename.
        output_vars:  Mapping of *variable_name* → type string.
                      Allowed types: ``"str"``, ``"int"``, ``"float"``,
                      ``"bool"``, ``"json"``.  The task writes these
                      variables to ``_validance_vars.json``; the engine
                      reads and validates them after execution.
        depends_on:   Task names that must complete before this one.
        environment:  Extra environment variables passed to the container.
        volumes:      Additional volume mounts (host_path → mount config).
        parallel:     If ``True``, may execute concurrently with other
                      parallel tasks at the same dependency level.
        timeout:      Maximum execution time in seconds.

    Example::

        transform = Task(
            name="transform",
            docker_image="python:3.11-slim",
            command="python transform.py raw.csv cleaned.csv",
            inputs={"raw.csv": "@extract:raw_data"},
            output_files={"cleaned": "cleaned.csv"},
            timeout=600,
        )
    """

    name: str
    command: str = ""
    docker_image: Optional[str] = None
    inputs: Dict[str, str] = field(default_factory=dict)
    outputs: Dict[str, str] = field(default_factory=dict)
    output_files: Dict[str, str] = field(default_factory=dict)
    output_vars: Dict[str, str] = field(default_factory=dict)
    depends_on: List[str] = field(default_factory=list)
    environment: Dict[str, str] = field(default_factory=dict)
    volumes: Dict[str, Dict] = field(default_factory=dict)
    parallel: bool = False
    timeout: int = 3600
    token_budget: Optional[int] = None
    cost_budget: Optional[float] = None
    gate: str = "auto-approve"
    gate_timeout: int = 300
    persistent: bool = False
    trigger_inputs: bool = False
    secret_refs: List[str] = field(default_factory=list)
    # Added in contract 0.3.0, and placed last on purpose. Every field above
    # it keeps its position, so an existing positional call keeps its meaning.
    # Inserted next to `inputs`, where it reads better, it would have silently
    # turned a fifth positional argument from `outputs` into this.
    implementation: Dict[str, str] = field(default_factory=dict)

    _ALLOWED_VAR_TYPES = frozenset({"str", "int", "float", "bool", "json"})
    _VALID_GATES = frozenset({"auto-approve", "human-confirm", "always-deny"})

    def __post_init__(self):
        if not self.name:
            raise ValueError("Task name is required")

        # --- Validate output_vars types ---
        for var_name, var_type in self.output_vars.items():
            if var_type not in self._ALLOWED_VAR_TYPES:
                raise ValueError(
                    f"Task '{self.name}': output_vars type '{var_type}' for "
                    f"'{var_name}' is not allowed. "
                    f"Allowed types: {sorted(self._ALLOWED_VAR_TYPES)}"
                )

        # --- Validate gate ---
        if self.gate not in self._VALID_GATES:
            raise ValueError(
                f"Task '{self.name}': gate '{self.gate}' is not valid. "
                f"Allowed: {sorted(self._VALID_GATES)}"
            )

        # --- Validate implementation artifacts ---
        # Implementation artifacts and data inputs stage into the same task
        # directory, so one name cannot mean two files. Caught here because a
        # declaration that cannot be staged should never reach an engine.
        clash = sorted(set(self.implementation) & set(self.inputs))
        if clash:
            raise ValueError(
                f"Task '{self.name}': {clash} declared as both an "
                f"implementation artifact and a data input. Both stage to the "
                f"same task directory, so each name must appear once."
            )
        for art_name, source in self.implementation.items():
            if not isinstance(art_name, str) or not art_name:
                raise ValueError(
                    f"Task '{self.name}': each implementation artifact needs a "
                    f"non-empty name"
                )
            if not isinstance(source, str) or not source:
                raise ValueError(
                    f"Task '{self.name}': implementation artifact "
                    f"'{art_name}' needs a non-empty source"
                )

        # --- Validate secret_refs ---
        for ref in self.secret_refs:
            if not isinstance(ref, str) or not ref:
                raise ValueError(
                    f"Task '{self.name}': each secret_ref must be a non-empty string"
                )

    # -- Type coercion map for output_vars validation --
    _TYPE_COERCIONS = {
        "str": str,
        "int": int,
        "float": float,
        "bool": lambda v: v if isinstance(v, bool) else bool(v),
        "json": lambda v: v,  # already parsed from JSON
    }

    def validate_output_vars(self, raw: dict) -> dict:
        """Validate a raw dict against this task's ``output_vars`` contract.

        Called by the engine after reading ``_validance_vars.json``.
        The SDK owns validation; the engine owns I/O.

        Args:
            raw: Parsed JSON object from ``_validance_vars.json``.

        Returns:
            Dict of validated, type-coerced variable values.

        Raises:
            ValueError: If ``raw`` is not a dict, a required var is
                missing, or a value cannot be coerced to the declared type.
        """
        if not isinstance(raw, dict):
            raise ValueError(
                f"Task '{self.name}': _validance_vars.json must be a JSON object"
            )

        result = {}

        # Validate declared vars
        for var_name, var_type in self.output_vars.items():
            if var_name not in raw:
                raise ValueError(
                    f"Task '{self.name}': required output var '{var_name}' "
                    f"(type={var_type}) not found in _validance_vars.json"
                )
            coerce = self._TYPE_COERCIONS.get(var_type, str)
            try:
                result[var_name] = coerce(raw[var_name])
            except (TypeError, ValueError) as e:
                raise ValueError(
                    f"Task '{self.name}': output var '{var_name}' cannot be "
                    f"coerced to {var_type}: {e}"
                ) from e

        # Include undeclared vars with warning
        for var_name, value in raw.items():
            if var_name not in self.output_vars:
                warnings.warn(
                    f"Task '{self.name}': undeclared output var '{var_name}' "
                    f"in _validance_vars.json (not in output_vars)",
                    UserWarning,
                    stacklevel=2,
                )
                result[var_name] = value

        return result

    def to_dict(self) -> dict:
        """Serialize to a JSON-safe dict.

        Omits fields that match their defaults to keep the output compact, and
        sorts the list-valued fields whose order carries no meaning. Both rules
        feed ``definition_hash``: changing either one changes the identity of
        every definition already registered against an engine.
        """
        d: dict = {"name": self.name, "command": self.command}
        if self.docker_image is not None:
            d["docker_image"] = self.docker_image
        if self.inputs:
            d["inputs"] = dict(self.inputs)
        if self.implementation:
            d["implementation"] = dict(self.implementation)
        if self.outputs:  # deprecated, include if non-empty
            d["outputs"] = dict(self.outputs)
        if self.output_files:
            d["output_files"] = dict(self.output_files)
        if self.output_vars:
            d["output_vars"] = dict(self.output_vars)
        if self.depends_on:
            # A set of prerequisites, so order is not part of the identity.
            d["depends_on"] = sorted(self.depends_on)
        if self.environment:
            d["environment"] = dict(self.environment)
        if self.volumes:
            d["volumes"] = {k: dict(v) for k, v in self.volumes.items()}
        if self.parallel:
            d["parallel"] = True
        if self.timeout != 3600:
            d["timeout"] = self.timeout
        if self.token_budget is not None:
            d["token_budget"] = self.token_budget
        if self.cost_budget is not None:
            d["cost_budget"] = self.cost_budget
        if self.gate != "auto-approve":
            d["gate"] = self.gate
        if self.gate_timeout != 300:
            d["gate_timeout"] = self.gate_timeout
        if self.persistent:
            d["persistent"] = True
        if self.trigger_inputs:
            d["trigger_inputs"] = True
        if self.secret_refs:
            # A set of names, so order is not part of the identity.
            d["secret_refs"] = sorted(self.secret_refs)
        return d
