"""Frozen workflow fixtures whose canonical JSON and hash are pinned.

The corpus exists to make a canonicalization change impossible to land
silently. Any edit to default elision, key sorting, JSON separators, or the
set of fields written by ``to_dict()`` changes these hashes, which breaks
every ``definition_hash`` already registered against an engine.

Regenerate the expected values only when that break is intended:

    python -m tests.corpus > tests/hashes.json
"""

from __future__ import annotations

import json
from typing import Callable, Dict

from validance import Task, Workflow


def _wf(name: str, *tasks: Task) -> Workflow:
    wf = Workflow(name)
    for t in tasks:
        wf.add_task(t)
    return wf


def minimal() -> Workflow:
    """Smallest valid workflow: one task, nothing but the required fields."""
    return _wf("minimal", Task(name="only", command="true"))


def linear_chain() -> Workflow:
    """Two tasks with a file dependency between them."""
    return _wf(
        "linear.chain",
        Task(
            name="extract",
            command="python extract.py --output raw.csv",
            output_files={"raw_data": "raw.csv"},
        ),
        Task(
            name="transform",
            command="python transform.py raw.csv cleaned.csv",
            inputs={"raw.csv": "@extract:raw_data"},
            output_files={"cleaned": "cleaned.csv"},
            output_vars={"row_count": "int", "passed": "bool"},
            depends_on=["extract"],
        ),
    )


def every_field() -> Workflow:
    """Every Task field set to a non-default value.

    This is the fixture that pins each field's contribution to the hash. A new
    field changes this hash only if it is written at its default, which is the
    exact condition that invalidates previously registered definitions.
    """
    return _wf(
        "every.field",
        Task(
            name="full",
            command="python run.py",
            docker_image="python:3.11-slim",
            inputs={"in.csv": "${source}"},
            outputs={"legacy": "legacy.json"},
            output_files={"result": "out.json"},
            output_vars={"score": "float"},
            depends_on=[],
            environment={"MODE": "strict"},
            volumes={"/host/data": {"bind": "/data", "mode": "ro"}},
            parallel=True,
            timeout=7200,
            token_budget=10_000,
            cost_budget=1.5,
            gate="human-confirm",
            gate_timeout=600,
            persistent=True,
            trigger_inputs=True,
            secret_refs=["api_key"],
        ),
    )


def fan_out() -> Workflow:
    """Two parallel tasks at the same dependency level, then a join."""
    return _wf(
        "fan.out",
        Task(name="prepare", command="python prepare.py",
             output_files={"data": "data.csv"}),
        Task(name="check_schema", command="python schema.py",
             inputs={"data.csv": "@prepare:data"},
             depends_on=["prepare"], parallel=True),
        Task(name="check_quality", command="python quality.py",
             inputs={"data.csv": "@prepare:data"},
             depends_on=["prepare"], parallel=True),
        Task(name="load", command="python load.py",
             depends_on=["check_schema", "check_quality"]),
    )


FIXTURES: Dict[str, Callable[[], Workflow]] = {
    "minimal": minimal,
    "linear_chain": linear_chain,
    "every_field": every_field,
    "fan_out": fan_out,
}


def describe() -> Dict[str, Dict[str, str]]:
    return {
        key: {"json": build().to_json(), "hash": build().definition_hash}
        for key, build in sorted(FIXTURES.items())
    }


if __name__ == "__main__":
    print(json.dumps(describe(), indent=2, sort_keys=True))
