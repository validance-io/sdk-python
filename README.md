# Validance SDK

Contract interface for **Validance**, a workflow orchestration engine for regulated environments. Quality and compliance evidence is a by-product of execution, not paperwork compiled afterwards.

The SDK defines two primitives: **Task** (a unit of work) and **Workflow** (a DAG of tasks). You declare **what** your workflow does (tasks, dependencies, inputs, outputs). The Validance engine handles **how** it runs (containers, scheduling, file transport, audit chain). The SDK has **zero dependencies** — only Python standard library.

```python
from validance import Task, Workflow
```

This page documents the SDK: the fields you declare and what the package
guarantees about them. How the engine executes a definition is documented at
**[docs.validance.io](https://docs.validance.io)**.

---

## Installation

```bash
pip install validance-sdk
```

Requires Python 3.9+. No dependencies.

---

## Quick Start

```python
from validance import Task, Workflow

# Define tasks
extract = Task(
    name="extract",
    command="python extract.py --output raw.csv",
    output_files={"raw_data": "raw.csv"},
)

transform = Task(
    name="transform",
    command="python transform.py raw.csv cleaned.csv",
    inputs={"raw.csv": "@extract:raw_data"},
    output_files={"cleaned": "cleaned.csv"},
    output_vars={"row_count": "int", "passed": "bool"},
    depends_on=["extract"],
)

# Build workflow
wf = Workflow("data.pipeline")
wf.add_task(extract)
wf.add_task(transform)

# Validate locally (checks for missing/circular dependencies)
errors = wf.validate()
assert not errors, errors

# Serialize to JSON for the engine API
print(wf.to_json(indent=2))
```

Register and trigger via the engine's REST API ([interactive docs](https://api.validance.io/docs)). The API requires credentials:

```bash
export VALIDANCE_API_URL="https://api.validance.io"
export VALIDANCE_API_USER="<your username>"
export VALIDANCE_API_PASSWORD="<your password>"

# Register
curl -X POST \
     -u "$VALIDANCE_API_USER:$VALIDANCE_API_PASSWORD" \
     -H "Content-Type: application/json" \
     -d @workflow.json \
     "$VALIDANCE_API_URL/api/workflows"

# Trigger
curl -X POST \
     -u "$VALIDANCE_API_USER:$VALIDANCE_API_PASSWORD" \
     "$VALIDANCE_API_URL/api/workflows/data.pipeline/trigger"
```

---

## Tasks

A `Task` is the smallest unit of work — a shell command that runs inside an isolated Docker container.

```python
from validance import Task

analysis = Task(
    name="run_analysis",
    command="python analyze.py --input data.csv --output results.json",
    docker_image="python:3.11-slim",
    inputs={"data.csv": "@prepare:cleaned_data"},
    output_files={"results": "results.json"},
    output_vars={"row_count": "int", "status": "str"},
    depends_on=["prepare"],
    environment={"MODEL_VERSION": "2.1"},
    timeout=7200,
)
```

Tasks are **immutable** (`frozen=True` dataclass). All fields are set at construction time.

### Task Fields


| Field          | Type              | Default    | Description                                                                                  |
| -------------- | ----------------- | ---------- | -------------------------------------------------------------------------------------------- |
| `name`         | `str`             | *required* | Unique identifier within the workflow                                                        |
| `command`      | `str`             | `""`       | Shell command to execute in the container                                                    |
| `docker_image` | `str | None`      | `None`     | Docker image (`None` = engine default)                                                       |
| `inputs`       | `dict[str, str]`  | `{}`       | Input files mapped into the container                                                        |
| `output_files` | `dict[str, str]`  | `{}`       | Files to capture: `{variable_name: filename}`                                                |
| `output_vars`  | `dict[str, str]`  | `{}`       | Typed scalar outputs: `{variable_name: type}`                                                |
| `depends_on`   | `list[str]`       | `[]`       | Task names that must complete first                                                          |
| `environment`  | `dict[str, str]`  | `{}`       | Extra environment variables for the container                                                |
| `volumes`      | `dict[str, dict]` | `{}`       | Additional volume mounts                                                                     |
| `parallel`     | `bool`            | `False`    | Opt in to concurrent execution with other `parallel=True` tasks at the same dependency level |
| `timeout`      | `int`             | `3600`     | Maximum execution time in seconds                                                            |


### Passing Data Between Tasks

Tasks exchange **files** through `inputs` and **scalar values** through the
environment. Both are resolved by the engine at execution time, so the rules
live with the engine rather than here:

- [Tasks: Inputs](https://docs.validance.io/concepts/tasks/#inputs) for the
  `@task:key`, `${parameter}` and storage-URI source forms
- [Tasks: Passing values between tasks](https://docs.validance.io/concepts/tasks/#passing-values-between-tasks)
  for `output_vars`, the `_validance_vars.json` file a task writes, and the
  `CTX_*` environment variables later tasks read

The SDK's part is the declaration:

```python
Task(
    name="count_rows",
    command="python count.py",
    inputs={"data.csv": "@prepare:cleaned_data"},
    output_files={"report": "report.json"},
    output_vars={"total_rows": "int", "accuracy": "float", "passed": "bool"},
)
```

Allowed `output_vars` types: `"str"`, `"int"`, `"float"`, `"bool"`, `"json"`.

### Serialization

```python
task.to_dict()   # JSON-safe dict (omits fields matching defaults)
```

---

## Workflows

A `Workflow` is a directed acyclic graph (DAG) of tasks.

```python
from validance import Task, Workflow

wf = Workflow("data.pipeline")
wf.add_task(extract)
wf.add_task(transform)
wf.add_task(load)
```

`add_task()` returns the workflow for chaining:

```python
wf = Workflow("data.pipeline")
wf.add_task(extract).add_task(transform).add_task(load)
```

### Dependencies and Parallelism

`depends_on` declares what a task waits for, and `parallel` opts a task in to
running beside its peers. How the engine groups tasks into dependency levels
and what it does with the flag is described in
[Workflows: Execution order and concurrency](https://docs.validance.io/concepts/workflows/#execution-order-and-concurrency).

```python
wf.add_task(Task(name="check_schema",  ..., depends_on=["extract"], parallel=True))
wf.add_task(Task(name="check_quality", ..., depends_on=["extract"], parallel=True))
wf.add_task(Task(name="load", ..., depends_on=["check_schema", "check_quality"]))
```

### Validation

Check for structural errors before registering:

```python
errors = wf.validate()
if errors:
    for e in errors:
        print(f"Error: {e}")
```

Checks:

- **Missing dependencies** — `depends_on` references a task not in the workflow
- **Circular dependencies** — the DAG contains a cycle (detected via Kahn's algorithm)

### Serialization and Hashing

```python
wf.to_dict()                # JSON-safe dict
wf.to_json(indent=2)        # Canonical JSON string (sorted keys, deterministic)
wf.definition_hash           # SHA-256 of canonical JSON — changes only when the definition changes
```

### Naming Convention

Use dot-separated names: `data.pipeline`, `samples.ingest`, `analysis.monthly`.

---

## Utilities

### `deep_freeze(obj)`

Recursively makes a JSON-like structure immutable:

- `dict` becomes `MappingProxyType` (read-only)
- `list` becomes `tuple`
- Primitives (`str`, `int`, `float`, `bool`, `None`) are already immutable

```python
from validance import deep_freeze

context = {"scores": [0.9, 0.8], "meta": {"version": 1}}
frozen = deep_freeze(context)

frozen["scores"]        # (0.9, 0.8) — tuple, not list
frozen["meta"]["version"]  # 1
frozen["meta"]["x"] = 2   # TypeError: 'mappingproxy' object does not support item assignment
```

Useful when handing a context structure to code that must not mutate it.

---

## Contract Versioning

```python
from validance import __contract_version__
print(__contract_version__)  # "0.1.1"
```

The contract version follows semver:

- **Patch** — bug fixes, no behavioral change
- **Minor** — new features, backward compatible
- **Major** — breaking change; definitions must be re-registered, and may need requalification in your environment

The SDK exposes its contract version for callers to record and compare. Compatibility is not
currently enforced by the engine at load time.

---

## Architecture

The SDK is one layer of a three-layer architecture:

```
SDK (this package)     Engine (server)       Worker (execution)
─────────────────     ─────────────────     ─────────────────
Task, Workflow         Orchestration          Docker containers
declarations           state, audit           file I/O, uploads
(zero deps)            (persistent store)     (Docker socket)
```

**What the SDK does:** Pure declaration. Define tasks and workflows as immutable data structures with validation. Serialize to JSON.

**What the SDK does NOT do:** No HTTP calls, no database access, no Docker interaction, no file I/O, no side effects. The engine handles all of that.

Any system that can make HTTP calls can orchestrate Validance workflows — Python, Go, bash, CI pipelines. The SDK is a convenience for Python users, not a requirement.

---

## Further reading

- [docs.validance.io](https://docs.validance.io) for engine behaviour: how
  definitions execute, what is recorded, and how to read it back
- [api.validance.io/docs](https://api.validance.io/docs) for the REST contract
- [CHANGELOG.md](CHANGELOG.md) for what each version changed about this
  contract, and [RELEASING.md](RELEASING.md) for what counts as a change

---

## License

Apache 2.0