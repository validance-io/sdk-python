"""Contract regression tests.

These do not test that the SDK works; they test that it has not *changed*.
A failure here is not necessarily a bug, it is a signal about which kind of
release the change requires. See ``RELEASING.md``.
"""

from __future__ import annotations

import json
import pathlib

import pytest

from validance import Task, Workflow
from tests import corpus, surface

HERE = pathlib.Path(__file__).parent


def _load(name: str):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Canonicalization: the highest-stakes surface
# ---------------------------------------------------------------------------

class TestCanonicalForm:
    """Pin the bytes that ``definition_hash`` is computed over.

    A change here invalidates every ``definition_hash`` already registered
    against an engine, so it forces a re-registration campaign regardless of
    whether any public name changed.
    """

    @pytest.mark.parametrize("key", sorted(corpus.FIXTURES))
    def test_hash_is_unchanged(self, key):
        expected = _load("hashes.json")[key]
        assert corpus.FIXTURES[key]().definition_hash == expected["hash"], (
            f"definition_hash changed for fixture {key!r}. Canonicalization "
            f"moved, so every registered definition's identity breaks. This "
            f"is not a patch release."
        )

    @pytest.mark.parametrize("key", sorted(corpus.FIXTURES))
    def test_canonical_json_is_unchanged(self, key):
        expected = _load("hashes.json")[key]
        assert corpus.FIXTURES[key]().to_json() == expected["json"]

    def test_defaults_are_elided(self):
        """Writing a default explicitly must not change the hash.

        This is what lets a new field be added without invalidating existing
        definitions, so it is the property that makes additive change cheap.
        """
        implicit = Workflow("x")
        implicit.add_task(Task(name="a", command="run"))
        explicit = Workflow("x")
        explicit.add_task(Task(
            name="a", command="run", timeout=3600, gate="auto-approve",
            gate_timeout=300, parallel=False, persistent=False,
            trigger_inputs=False,
        ))
        assert implicit.definition_hash == explicit.definition_hash

    def test_insertion_order_does_not_change_the_hash(self):
        """Task declaration order must not be part of the identity."""
        a = Task(name="a", command="run a")
        b = Task(name="b", command="run b")
        first, second = Workflow("x"), Workflow("x")
        first.add_task(a); first.add_task(b)
        second.add_task(b); second.add_task(a)
        assert first.definition_hash == second.definition_hash

    def test_a_real_change_does_change_the_hash(self):
        """The guard against a canonicalizer that elides too much."""
        base = Workflow("x"); base.add_task(Task(name="a", command="run"))
        changed = Workflow("x")
        changed.add_task(Task(name="a", command="run", timeout=7200))
        assert base.definition_hash != changed.definition_hash

    def test_cycles_fall_back_to_name_order(self):
        """Serialization stays total on a graph with no topological order."""
        wf = Workflow("cyclic")
        wf.add_task(Task(name="b", command="run b", depends_on=["a"]))
        wf.add_task(Task(name="a", command="run a", depends_on=["b"]))
        assert wf.validate(), "a cycle must still be rejected by validate()"
        names = [t["name"] for t in json.loads(wf.to_json())["tasks"]]
        assert names == ["a", "b"]

    def test_json_is_compact_and_sorted(self):
        text = corpus.linear_chain().to_json()
        assert ", " not in text and '": ' not in text, "separators changed"
        top = json.loads(text)
        assert list(top) == sorted(top), "keys are no longer sorted"


# ---------------------------------------------------------------------------
# Public API surface
# ---------------------------------------------------------------------------

class TestPublicSurface:
    """Pin exports, field names, declaration order, types and defaults."""

    def test_surface_is_unchanged(self):
        expected = _load("surface.json")
        actual = json.loads(json.dumps(surface.describe(), default=str))
        assert actual == expected, (
            "the public surface changed. An addition is a minor bump; a "
            "removal, rename or changed default is breaking."
        )

    def test_a_new_field_goes_last_so_positional_calls_keep_meaning(self):
        """Task is constructible positionally, so field order is contract.

        Inserting a field in the middle does not fail loudly: an existing
        call's fifth positional argument silently stops meaning `outputs` and
        starts meaning the new field. `implementation` was added in 0.3.0 and
        belongs next to `inputs` by meaning, which is exactly the placement
        that would have done this.
        """
        names = list(Task.__dataclass_fields__)
        assert names[4] == "outputs", (
            "the fifth positional argument changed meaning; a new field must "
            "be appended, not inserted")
        assert names[-1] == "implementation"

    def test_a_positional_call_still_builds_what_it_did_before(self):
        t = Task("n", "cmd", "img", {"a": "b"}, {"out": "f.txt"})
        assert t.outputs == {"out": "f.txt"}
        assert t.implementation == {}

    def test_task_is_frozen(self):
        t = Task(name="a", command="run")
        with pytest.raises(Exception):
            t.name = "b"  # type: ignore[misc]

    def test_tasks_accessor_returns_a_copy(self):
        wf = Workflow("x")
        wf.add_task(Task(name="a", command="run"))
        wf.tasks.clear()
        assert "a" in wf.tasks
