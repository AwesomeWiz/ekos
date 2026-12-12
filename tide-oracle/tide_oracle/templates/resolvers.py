"""`issue_resolvers` v1: distinct (commit, primary author) pairs that resolved an issue.

Semantics (M1.3-06, M1.3-07, M1.3-08; m1-semantic-decisions "Issue resolvers"):

    Issue(issue_id)
      JOIN Resolves(issue_id, commit_id)          ON canonical issue_id
      JOIN CommitWithAuthor(commit_id, author_id)  ON canonical commit_id
      JOIN Author(author_id)                      ON canonical author_id
    DISTINCT (commit_id, author_id), with all complete witnesses

* Every atom must be visible (tenant, bitemporal point, every required resource).
  A denied or out-of-time atom removes only the witnesses that use it; the pair
  survives if another complete witness remains.
* The issue anchor has its own ACL. If no anchor is visible, no derivation exists
  and the certified answer is exact and empty. Hidden and absent issues are
  indistinguishable.
* Relevance (P-15): an atom is relevant only if it can join the visible atoms of
  the preceding relations: links of the queried issue, commits named by visible
  links, authors named by visible commits. Integrity failures in irrelevant atoms
  cannot affect the answer and are ignored.
* A visible relevant commit with no author identity may add an unknown pair, so
  the answer is `insufficient_data` (M1.3-07 "anonymous or unresolved authors
  block coverage").
* A complete derivation containing an observed-time atom has no effective-time
  support at `t`, so the answer is `insufficient_data`.
* One logical fact id serving two different relations is an identity integrity
  failure and gives `unavailable` (P-16).

Rows are ordered by (commit token, author token). Witnesses are four-atom vectors
in join order, de-duplicated, ordered by their tuple of fact version identities.
"""

from collections import defaultdict
from itertools import product

from ..acl import PinnedPolicy
from ..canonical import fact_reference
from ..judgment import Exact, Outcome, RowSupport, insufficient, unavailable
from ..schema import AuthorFields, CommitAuthorFields, FactRecord, IssueFields, Packet, ResolvesFields
from ..visibility import VisibilityUnavailable, visible_facts


def evaluate(packet: Packet, facts: tuple[FactRecord, ...], policy: PinnedPolicy) -> tuple[Outcome, tuple]:
    issue = packet.query.entity

    def visible(candidates):
        return visible_facts(candidates, packet.point, packet.committed_epoch, packet.principal, policy)

    anchors = visible([f for f in facts if isinstance(f.fields, IssueFields) and f.fields.issue == issue])
    if isinstance(anchors, VisibilityUnavailable):
        return unavailable(anchors.reason), ()
    tiers = [anchors]
    if anchors.facts:
        links = visible([f for f in facts if isinstance(f.fields, ResolvesFields) and f.fields.issue == issue])
        if isinstance(links, VisibilityUnavailable):
            return unavailable(links.reason), ()
        linked = {link.fields.commit for link in links.facts}
        commits = visible([f for f in facts if isinstance(f.fields, CommitAuthorFields) and f.fields.commit in linked])
        if isinstance(commits, VisibilityUnavailable):
            return unavailable(commits.reason), ()
        named = {commit.fields.author for commit in commits.facts if commit.fields.author is not None}
        authors = visible([f for f in facts if isinstance(f.fields, AuthorFields) and f.fields.author in named])
        if isinstance(authors, VisibilityUnavailable):
            return unavailable(authors.reason), ()
        tiers += [links, commits, authors]

    relations_by_fact: dict[tuple[str, str], set[str]] = defaultdict(set)
    for tier in tiers:
        for fact in tier.facts:
            relations_by_fact[fact.tenant, fact.fact_id].add(fact.relation)
    if any(len(relations) > 1 for relations in relations_by_fact.values()):
        return unavailable("fact_id_spans_relations"), ()

    trace = (("hidden_candidates", sum(len(tier.hidden) for tier in tiers)),)
    if not packet.complete:
        return insufficient("coverage_not_certified"), trace
    if len(tiers) == 1:
        return Exact({"rows": []}), trace + (("no_visible_anchor", True),)

    _, links, commits, authors = tiers
    if any(commit.fields.author is None for commit in commits.facts):
        return insufficient("commit_author_unresolved"), trace

    derivations = set()
    for anchor, link, commit, author in product(anchors.facts, links.facts, commits.facts, authors.facts):
        if link.fields.commit == commit.fields.commit and commit.fields.author == author.fields.author:
            derivations.add((anchor, link, commit, author))
    if any(not atom.effective for path in derivations for atom in path):
        return insufficient("observed_atom_in_derivation"), trace

    grouped: dict[tuple[str, str], list[tuple[FactRecord, ...]]] = defaultdict(list)
    for path in derivations:
        grouped[path[2].fields.commit.token, path[3].fields.author.token].append(path)
    support = tuple(
        RowSupport(pair, tuple(sorted(paths, key=lambda p: tuple(atom.version_key for atom in p))))
        for pair, paths in sorted(grouped.items())
    )
    rows = [{"commit_id": item.row[0], "author_id": item.row[1],
             "witnesses": [[fact_reference(atom) for atom in path] for path in item.witnesses]}
            for item in support]
    return Exact({"rows": rows}, support), trace
