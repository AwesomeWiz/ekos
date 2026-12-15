import pytest

from tide_oracle.errors import OracleInputError
from tide_oracle.identity import EntityToken, Principal, require_identifier


@pytest.mark.parametrize("token", [
    "jira:demo:project:100",
    "jira:demo:issue:30042",
    "github:demo:repository:41",
    "github:demo:issue:7",
    "github:demo:pull_request:123",
    "github:demo:commit:41:aaaa",
    "github:demo:account:601",
])
def test_tokens_round_trip_exactly(token):
    assert EntityToken.parse(token, "t").token == token


def test_commit_carries_repository_qualifier():
    commit = EntityToken.parse("github:demo:commit:41:aaaa", "t")
    assert (commit.repository, commit.native, commit.source_instance) == ("41", "aaaa", ("github", "demo"))


@pytest.mark.parametrize("token,match", [
    ("jira:demo:project", "expected system"),
    ("gitlab:demo:issue:1", "source system"),
    ("jira:demo:widget:1", "entity kind"),
    ("github:demo:project:1", "requires a jira"),
    ("jira:demo:repository:1", "requires a github"),
    ("jira:demo:commit:1:a", "requires a github"),
    ("github:demo:commit:aaaa", "repository and native"),
    ("github:demo:issue:1:2", "only commit tokens"),
    ("jira::issue:1", "empty component"),
    ("jira:demo:issue:", "empty component"),
    ("jira:de mo:issue:1", "whitespace"),
])
def test_invalid_tokens_are_rejected(token, match):
    with pytest.raises(OracleInputError, match=match):
        EntityToken.parse(token, "t")


def test_same_native_id_in_different_instances_or_kinds_is_distinct():
    a = EntityToken.parse("jira:demo:issue:1", "t")
    b = EntityToken.parse("jira:other:issue:1", "t")
    c = EntityToken.parse("github:demo:issue:1", "t")
    assert len({a, b, c}) == 3


def test_require_kind():
    token = EntityToken.parse("jira:demo:project:100", "t")
    assert token.require_kind("t", "project", "repository") is token
    with pytest.raises(OracleInputError, match="kind"):
        token.require_kind("t", "issue")


@pytest.mark.parametrize("value", ["", " a", "a ", "a\nb", "a\x7f", 5, None, True])
def test_opaque_identifier_rules(value):
    with pytest.raises(OracleInputError):
        require_identifier(value, "id")


def test_identifiers_preserve_case_and_spelling():
    assert require_identifier("Synthetic:Reader", "id") == "Synthetic:Reader"
    assert Principal("t", "Reader") != Principal("t", "reader")
    assert Principal("t1", "p") != Principal("t2", "p")
