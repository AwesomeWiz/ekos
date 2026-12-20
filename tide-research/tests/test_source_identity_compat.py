"""TIDE temporal tokens and the published canonical source identity (Phase 2, WS2).

The vectors were produced by executing Abhishikth's published module (see their provenance block); this
file checks that TIDE translates to exactly those keys, round-trips, keeps provider-native identity, and
refuses what the schema does not determine instead of guessing.
"""

import json
from pathlib import Path
from urllib.parse import quote

import pytest

from test_connectors import GH_REV, REPO, FakeHttp, github_adapter, github_source, ledger_and_maintenance
from test_ingestion_pilot import GH_LABELS, GH_STATUS
from tide.connectors.core import SyncRunner
from tide.issue_model import Author, CommitWithAuthor, EntityId, Issue, Resolves
from tide.issue_snapshot import WorkflowMapping
from tide.source_identity import (
    COMPATIBILITY_REVISION, IDENTITY_SCHEMA, GitHubBinding, UntranslatableIdentity, canonical_key, temporal_token,
)
from tide.store_codec import decode_version

VECTORS = json.loads((Path(__file__).parent / "source_identity_vectors_github_source_v1.json").read_text("utf-8"))
T = "synthetic:tenant"


def token_for(binding, kind, native):
    base = f"github:{binding.instance_id}"
    if kind == "repository":
        return binding.repository_token
    if kind == "commit":
        return f"{base}:commit:{binding.repository_id}:{native}"
    if kind in ("issue", "pull_request"):
        return f"{base}:{kind}:{native.removeprefix('id-')}"
    return f"{base}:account:{native}"


def test_the_vectors_come_from_the_published_schema():
    assert VECTORS["identity_schema"] == IDENTITY_SCHEMA
    assert VECTORS["provenance"]["commit"] == "5db9798f76c13863cc8790417384bfebe8da1b0e"
    assert len(VECTORS["vectors"]) == 18


@pytest.mark.parametrize("vector", VECTORS["vectors"], ids=lambda v: f"{v['connector_id']}:{v['kind']}:{v['native']}")
def test_tide_translates_to_exactly_the_published_keys(vector):
    binding = GitHubBinding(vector["tenant"], vector["connector_id"], vector["repository_id"])
    assert vector["source_instance"] == vector["connector_id"]          # schema: source instance = connector
    assert binding.instance_id == quote(vector["source_instance"], safe="")
    if (vector["native"] or "").startswith("number-"):
        with pytest.raises(UntranslatableIdentity):                    # TIDE never keys issues by number
            temporal_token(binding, vector["key"])
        return
    token = token_for(binding, vector["kind"], vector["native"])
    EntityId.parse(binding.tenant, token)                              # a valid TIDE identity
    assert canonical_key(binding, token, located_in=binding.repository_token) == vector["key"]
    assert temporal_token(binding, vector["key"]) == token


def test_every_identity_an_ingestion_stores_translates_and_round_trips(tmp_path):
    ledger, m = ledger_and_maintenance(tmp_path, [WorkflowMapping(EntityId.parse(T, REPO), GH_REV, GH_STATUS,
                                                                  GH_LABELS)])
    http = FakeHttp()
    github_source(http)
    runner = SyncRunner(m, github_adapter(http), T)
    runner.sync_incremental()
    assert runner.reconcile("r1").status == "applied"
    binding = GitHubBinding(T, "demo", "41")
    assert binding.source_instance == "github:demo"                    # the adapter's ledger source instance
    conn = ledger._connect()
    try:
        facts = [decode_version(row) for row in conn.execute("SELECT * FROM fact_versions WHERE tx_to IS NULL")]
    finally:
        conn.close()
    issue_home = {f.fields.issue_id.token: f.fields.project_id.token for f in facts if isinstance(f.fields, Issue)}
    translated, refused = set(), set()
    for fact in facts:
        fields = fact.fields
        if isinstance(fields, Issue):
            pairs = [(fields.issue_id.token, fields.project_id.token)]
        elif isinstance(fields, Resolves):
            pairs = [(fields.issue_id.token, issue_home[fields.issue_id.token]), (fields.commit_id.token, None)]
            refused.add(fact.key.fact_id)                              # the relation itself: no schema edge
        elif isinstance(fields, CommitWithAuthor):
            pairs = [(fields.commit_id.token, None)] + ([(fields.author_id.token, None)] if fields.author_id else [])
        else:
            assert isinstance(fields, Author)
            pairs = [(fields.author_id.token, None)]
        for token, home in pairs:
            key = canonical_key(binding, token, located_in=home)
            assert key.startswith(binding.prefix) and temporal_token(binding, key) == token
            translated.add((token, key))
    kinds = {key.removeprefix(binding.prefix).split(":")[1] if key != binding.prefix else "repository"
             for _, key in translated}
    assert kinds == {"issue", "pull_request", "commit", "account"} and refused
    assert binding.provenance()["compatibility_revision"] == COMPATIBILITY_REVISION
    ledger.close()


def test_what_the_schema_does_not_determine_is_refused():
    binding = GitHubBinding(T, "demo", "41")
    other_repo = "github:demo:repository:42"
    refusals = [
        lambda: canonical_key(binding, "github:other:issue:1", located_in="github:other:repository:41"),
        lambda: canonical_key(binding, other_repo),
        lambda: canonical_key(binding, "github:demo:commit:42:abc"),
        lambda: canonical_key(binding, "github:demo:issue:8042"),                      # no repository given
        lambda: canonical_key(binding, "github:demo:issue:8042", located_in=other_repo),   # transferred away
        lambda: canonical_key(GitHubBinding(T, "acme", "41"), "jira:acme:issue:7"),
        lambda: temporal_token(binding, binding.prefix + ":readme:README.md"),
        lambda: temporal_token(binding, binding.prefix + ":commit:a%3Ab"),             # TIDE component rule
        lambda: temporal_token(binding, binding.prefix + ":issue:7"),
        lambda: temporal_token(binding, "github-source-v1:x:github.com:demo:repository:41"),
        lambda: GitHubBinding(T, "demo", "41", identity_schema="github-source-v2"),
        lambda: GitHubBinding(T, "demo", "41", host="ghe.example.com"),
    ]
    for refusal in refusals:
        with pytest.raises((UntranslatableIdentity, ValueError)):
            refusal()
    with pytest.raises(ValueError):
        GitHubBinding(T, "demo", "041")                                    # native ids are canonical decimals


def test_a_transfer_changes_the_canonical_key_but_never_rekeys_the_temporal_fact():
    source, destination = GitHubBinding(T, "demo", "41"), GitHubBinding(T, "demo", "42")
    token = "github:demo:issue:8042"
    before = canonical_key(source, token, located_in=source.repository_token)
    after = canonical_key(destination, token, located_in=destination.repository_token)
    assert before != after                                  # repository-qualified in the schema
    assert temporal_token(source, before) == temporal_token(destination, after) == token
    # Whether GitHub keeps the issue id on transfer is undocumented: TIDE does not infer continuity. A
    # vanished issue stays uncertified until an operator resolves it (departed@t), see test_ingestion_pilot.


def test_accounts_are_one_temporal_identity_and_one_key_per_bound_repository():
    token = "github:demo:account:601"
    keys = {canonical_key(GitHubBinding(T, "demo", repo), token) for repo in ("41", "42")}
    assert len(keys) == 2
    assert {temporal_token(GitHubBinding(T, "demo", k.split(":repository:")[1].split(":")[0]), k)
            for k in keys} == {token}
