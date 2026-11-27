# Releasing

The version tracks the **contract**, not the engine and not the prose.

## What counts as a contract change

**The canonical form.** Anything that changes the bytes `Workflow.to_json()`
produces for a workflow that was already valid. `definition_hash` is a SHA-256
over those bytes, so a change here changes the identity of definitions already
registered against an engine. The diff can be one character: a new field
written at its default rather than elided, a changed default value, different
`sort_keys` or `separators`, a change to which list fields are sorted.
Minimum **minor** bump pre-1.0, with migration notes.

**The public API.** `__all__`, a field added, removed or renamed, a changed
signature. Additive is **minor**; a removal or rename is breaking.

**Behavioural guarantees.** What `validate()` catches, how
`validate_output_vars` coerces, `deep_freeze` semantics. **Minor** if
additive, breaking if it rejects what it used to accept.

A documentation fix is a **patch** bump. PyPI renders the README of a specific
release, so the published page cannot be corrected without one.

## How to tell

```bash
python -m pytest
```

`tests/test_contract.py` compares the package against two committed snapshots:
`tests/hashes.json` (the canonical form of a fixture corpus) and
`tests/surface.json` (exports, field order, types, defaults). A failure names
which of the three surfaces moved.

If the change is intended, regenerate and commit the snapshots alongside it:

```bash
python -m tests.corpus  > tests/hashes.json
python -m tests.surface > tests/surface.json
```

A regenerated snapshot without a matching CHANGELOG entry defeats the point.

## Steps

1. Bump `__contract_version__` in `validance/__init__.py`
2. Add the CHANGELOG entry: contract surface, behavioural guarantees, engine
   compatibility, migration notes
3. `python -m pytest` green
4. Commit, push `main`, confirm Tests is green
5. Tag `vX.Y.Z` and push the tag, which publishes

The engine computes `definition_hash` by importing this package, so a change
to the canonical form ships on both sides together.
