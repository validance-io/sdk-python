# Changelog

All notable changes to `validance-sdk` are recorded here.

This changelog is **part of Validance's contract-versioning story**, not a list of features. Each entry answers four questions:

1. **What changed in the SDK contract?** — the `Task` / `Workflow` shape, public exports, behavioural invariants.
2. **Was the change additive or breaking?** — the answer drives the semver bump.
3. **Which engine versions can safely accept this SDK?** — compatibility statement.
4. **Do existing workflow definitions need updating?** — workflow-author impact.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), extended with Validance-specific sections (**Contract surface**, **Behavioural guarantees**, **Engine compatibility**, **Migration notes**).

Versioning follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html). The PyPI release version is the same string as `validance.__contract_version__` — see `README.md` § *Contract Versioning*.

**Pre-1.0 semantics apply.** While at `0.x`, *any minor bump may introduce breaking changes*. The `1.0.0` release will mark the first stability commitment — at that point, breaking changes require a major bump and engine-side revalidation.

---

## [Unreleased]

(Nothing pending.)

---

## [0.3.0] - 2026-12-08

### Contract surface

Added `Task.implementation`, a mapping of filename-inside-container to source,
alongside `inputs`. It uses the same source forms as `inputs` and stages to the
same task directory.

The two fields differ in meaning, not in mechanism. `inputs` is the data a task
is run on. `implementation` is part of what the task *is*: the script it
executes, a rules file, a model. A definition commits to a command string, so a
task whose script is named only inside that string records nothing about the
script's content, and editing the script changes no declared identity. Naming it
here makes its content part of the declaration.

A name may not appear in both mappings. Both stage to one directory, so one name
cannot mean two files, and a declaration that cannot be staged is rejected at
construction rather than at an engine.

`implementation` is declared **last** in the field list. `Task` is constructible
positionally, so field order is part of the contract: placed next to `inputs`,
where it reads better, it would have silently turned an existing call's fifth
positional argument from `outputs` into this field. Two tests pin the placement
and the reason.

### Was the change additive or breaking?

Additive. Minor bump. Nothing was removed or renamed, no default changed, every
existing field keeps its position, and `to_dict()` omits the field when it is
empty, so a definition registered before 0.3.0 serializes byte-identically and
its content hash does not move.

### Engine compatibility

An engine that reads the field requires 0.3.0 or later.

An older engine ignores the field and does not stage the artifact. Whether
that is visible depends on where the code would otherwise come from. A command
that can only find the file in its working directory fails with an error. A
command whose code is also present in the image, or reachable through a path
the engine mounts, runs anyway, using bytes the declaration does not name. So
do not rely on an older engine refusing a declaration it does not understand:
pin the engine alongside the SDK.

### Migration notes

None required. Existing declarations are unaffected. A task whose command names
a script that is staged as an ordinary input can move that entry from `inputs`
to `implementation`; doing so changes the task's serialized form, and therefore
its definition hash, which is a new registered version by design.

---

## [0.2.0] — 2026-11-27

**Breaking: canonical form changed, so every `definition_hash` changes.**
No workflow needs editing, but every registered definition must be
re-registered to pick up its new hash.

### Contract surface

Exports, fields, methods and defaults are unchanged. What changed is the
canonical JSON that `to_json()` produces and `definition_hash` is computed
over.

### Behavioural guarantees

Task declaration order is no longer part of a workflow's identity. Previously
`tasks` was serialized in the order tasks were added, so two callers declaring
the same DAG in different orders produced different hashes for the same
workflow. Tasks are now emitted in dependency order with names breaking ties
inside a level, which is both deterministic and the order a reader wants, since
a task always follows what it depends on.

Two list-valued fields are now sorted for the same reason: `depends_on` is a
set of prerequisites and `secret_refs` a set of names, so neither carries
meaning in its order.

A workflow whose graph has a cycle falls back to name order rather than
failing, so serialization stays total. Such a workflow is still rejected by
`validate()`.

### Engine compatibility

Requires an engine built against this SDK. The engine computes
`definition_hash` by importing this package, so the two must move together: an
engine on `0.1.x` and a caller on `0.2.0` would disagree about the identity of
the same workflow.

### Migration notes

Re-register every workflow definition, then compare. The JSON you send does
not change; the hash it is stored under may. Runs recorded against an old hash
keep pointing at the definition revision that produced them.

In practice most definitions are unaffected, because a workflow written in
dependency order with sorted `depends_on` was already in canonical form. A
definition only moves if it was declared out of dependency order. To find out
before changing anything, rebuild each stored definition against this version
and compare the hash to the one it is registered under.

---

## [0.1.1] — 2026-11-27

Documentation release. **No contract change, no behavioural change.** The package
code is unchanged apart from the version string.

### Contract surface

Unchanged from 0.1.0. Same exports, same fields, same methods, same
`definition_hash` for any given workflow.

### Behavioural guarantees

Unchanged.

### What changed

- README: corrected the description of contract-version handling. The engine does
  not enforce SDK version compatibility at load time; the SDK exposes the version
  for callers to record and compare.
- README: the API examples now show the credentials the endpoint requires.
- README: removed a description of `deep_freeze` usage that no longer matched the
  engine.
- Docstring examples now use a generic container image and the current
  `output_files` mapping rather than the deprecated `outputs` field.

### Engine compatibility

Identical to 0.1.0. Any engine build that accepts `0.1.0` accepts this unchanged.

### Migration notes

None.

---

## [0.1.0] — 2026-05-03

First publish to PyPI. This release establishes the public contract baseline.
It is no longer available on PyPI; install `0.1.1` or later.

### Contract surface

Public exports from `validance` (use as `from validance import …`):

- `Task` — frozen dataclass declaring a unit of containerised work. Fields: `name`, `command`, `docker_image`, `inputs`, `output_files`, `output_vars`, `depends_on`, `environment`, `volumes`, `parallel`, `timeout`, `token_budget`, `cost_budget`.
- `Workflow` — DAG container. Methods: `add_task()`, `validate()`, `to_dict()`, `to_json()`. Property: `definition_hash` (SHA-256 of canonical JSON).
- `deep_freeze(obj)` — recursive immutability helper for context structures (returns `MappingProxyType` / `tuple` / primitives).
- `__contract_version__` — string, currently `"0.1.0"`.

No other names are part of the contract. Anything reachable via `validance.task` or `validance.workflow` submodule paths is an implementation detail and may change without a contract bump.

### Behavioural guarantees

- `Task` is immutable after construction (`frozen=True` dataclass). Attempting to mutate raises `dataclasses.FrozenInstanceError`.
- `Workflow.validate()` detects (a) references to undeclared task names in `depends_on`, and (b) DAG cycles (Kahn's algorithm). Returns a list of error strings; empty list = valid.
- `Workflow.to_json()` produces canonical JSON: keys sorted, deterministic separators. Same workflow definition → same JSON bytes → same `definition_hash`.
- `Workflow.tasks` returns a defensive copy; external mutation of the returned dict does not affect the workflow.
- `output_vars` declared types are enforced by the engine at task completion (the SDK declares; the engine validates and coerces).
- `parallel=False` is the default for tasks at the same dependency level (sequential execution, safe by default).

### Engine compatibility

- Compatible with Validance engine builds that accept SDK contract `0.x`.
- Engine-side load-time enforcement of `__contract_version__` is not yet implemented; contract compatibility between SDK and engine is currently by convention rather than an automated check. Pin both ends explicitly when version mismatches matter.

### Migration notes

- N/A (first publish).

---

[Unreleased]: https://github.com/validance-io/sdk-python/compare/v0.1.1...HEAD
[0.1.1]: https://github.com/validance-io/sdk-python/releases/tag/v0.1.1
