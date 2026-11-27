# Releasing `validance-sdk`

The version number tracks **the contract**, not the engine and not the prose.
This file says how to tell what changed and which bump it deserves.

## What the contract is

Three surfaces, in descending order of how much damage a change does.

### Tier 1: the canonical form

Anything that changes the bytes `Workflow.to_json()` produces for a workflow
that was already valid. `definition_hash` is a SHA-256 over those bytes, so a
change here **changes the identity of every definition already registered
against an engine**, and every one of them has to be re-registered.

It is the most dangerous tier because the diff can be one character:

- a new `Task` field written at its default, rather than elided
- a **changed default value**, which silently flips whether the old value gets
  written at all
- different `sort_keys` or `separators` in `to_json()`
- a change to the order of a list-valued field, or to which fields are sorted
- coercion changes in `Task.__post_init__`

Minimum **minor** bump pre-1.0, major after, always with migration notes.

### Tier 2: the public API

`__all__`, a field added, removed or renamed, a changed method signature, a
different exception type. Affects code that workflow authors wrote; leaves
existing hashes alone.

Additive is a **minor** bump. A removal or rename is **breaking**.

### Tier 3: behavioural guarantees

What `validate()` catches, how `validate_output_vars` coerces, `deep_freeze`
semantics. These change what an engine will accept without changing any name.

**Minor** if additive, **breaking** if it rejects something it used to accept.

## How to tell

```bash
python -m pytest
```

`tests/test_contract.py` compares the live package against two committed
snapshots: `tests/hashes.json` (the canonical form of a fixture corpus) and
`tests/surface.json` (exports, field order, types, defaults). A failure names
the tier.

If the break is intended, regenerate and commit the snapshots in the same
change as the code:

```bash
python -m tests.corpus  > tests/hashes.json    # Tier 1
python -m tests.surface > tests/surface.json   # Tier 2
```

Regenerating a snapshot without the matching CHANGELOG entry defeats the point
of having it.

## Documentation-only releases are allowed

PyPI renders the README of a specific release, so the published page cannot be
fixed without publishing a version. A docs fix is a **patch** bump. Say so in
the entry and state that the contract is unchanged.

The README should not describe engine behaviour. That belongs on
docs.validance.io, which deploys on its own, and keeping it there is what stops
this package's version number from implying things about the engine.

## Steps

1. Decide the tier, bump `__contract_version__` in `validance/__init__.py`
2. Add the CHANGELOG entry: contract surface, behavioural guarantees, engine
   compatibility, migration notes
3. `python -m pytest` green, snapshots regenerated if the break is intended
4. Build and inspect the artifact before it is public:
   ```bash
   python -m build && python -m zipfile -l dist/*.whl
   ```
   Grep the built files, not the repo. The two are not the same thing.
5. Commit, push `main`, confirm the Tests workflow is green
6. Tag `vX.Y.Z` and push the tag. That triggers the publish.

## Rules that exist because they were broken once

- **Never move a release tag.** A bad release gets a new version. A moved tag
  leaves a published artifact that corresponds to no commit, and nothing
  detects it.
- **Keep PyPI attestations on.** They bind an artifact to the commit that
  built it, which is the check that catches the above.
- **Inspect the built artifact, not the working tree.** A clean repo can
  still build a dirty wheel.
- **A yank does not unpublish.** Yanked files stay downloadable. Removing a
  release means deleting it, and the version string is then burned forever.
- **The engine imports this package** to compute `definition_hash`. A Tier 1
  change has to ship on both sides together.
