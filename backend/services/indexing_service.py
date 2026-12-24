"""Convert actual normalized GitHub records into deterministic Chroma documents."""

import base64
from dataclasses import dataclass

from services.knowledge_runtime import get_chroma_service, get_embedding_service
from knowledge.source_identity import SourceIdentity, projection_id, storage_id, issue_identity


@dataclass
class KnowledgeDocument:
    id: str
    text: str
    metadata: dict


def chunk_text(text: str, size: int = 2000, overlap: int = 200) -> list[str]:
    """About 500 tokens per chunk, with a modest overlap and no tokenizer dependency."""
    if not 0 <= overlap < size:
        raise ValueError("Chunk overlap must be smaller than chunk size")
    text = text.strip()
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            boundary = text.rfind(" ", start + size * 3 // 4, end)
            if boundary != -1:
                end = boundary
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end == len(text):
            break
        start = end - overlap
    return chunks


def github_documents(data: dict, organization_id: str, connector_id: str, connector_name: str = "GitHub") -> list[KnowledgeDocument]:
    repository = data["repository"]
    repo = repository["full_name"]
    repo_url = f"https://github.com/{repo}"
    identity = SourceIdentity.from_repository(organization_id, connector_id, repository)
    projection = projection_id(identity, data, connector_name)
    common = {**identity.properties(), "connector": connector_name, "projection_id": projection}
    documents = []

    def add(entity_type: str, entity_id: str, title: str, text: str, url: str, **facts):
        chunks = chunk_text(text)
        key = identity.resource(entity_type, None if entity_type == "repository" else
                                "root" if entity_type == "readme" else entity_id)
        base_id = storage_id(projection, key)
        for index, chunk in enumerate(chunks):
            document_id = f"{base_id}:chunk:{index}" if len(chunks) > 1 else base_id
            metadata = {**common, "resource_key": key, "entity_type": entity_type, "entity_id": entity_id, "title": title,
                        "url": url, "chunk_index": index}
            metadata.update({name: value for name, value in facts.items() if value is not None})
            documents.append(KnowledgeDocument(document_id, chunk, metadata))

    branches = ", ".join(branch["name"] for branch in data.get("branches", []))
    repository_text = f"Repository: {repo}\nDefault branch: {repository['default_branch']}"
    if repository.get("description"):
        repository_text += f"\nDescription: {repository['description']}"
    if branches:
        repository_text += f"\nRepository branches: {branches}"
    add("repository", repo, repo, repository_text, repo_url)

    readme = data.get("readme")
    if readme and readme.get("content"):
        content = readme["content"]
        if readme.get("encoding") == "base64":
            content = base64.b64decode(content).decode("utf-8", errors="replace")
        elif readme.get("encoding") not in {"utf-8", "utf8", "text"}:
            raise ValueError("Unsupported README encoding")
        add("readme", readme["path"], readme["name"], content,
            f"{repo_url}/blob/{repository['default_branch']}/{readme['path']}")

    for commit in data.get("commits", []):
        message = (commit.get("message") or "").strip()
        if message:
            add("commit", commit["sha"], message.splitlines()[0][:200], message,
                f"{repo_url}/commit/{commit['sha']}",
                author=commit.get("author"), committer=commit.get("committer"),
                author_id=commit.get("author_id"), committer_id=commit.get("committer_id"),
                authored_at=commit.get("authored_at"), committed_at=commit.get("committed_at"))

    for issue in data.get("issues", []):
        kind = "pull_request" if issue.get("is_pull_request") else "issue"
        text = f"{issue['title']}\n{issue.get('body') or ''}".strip()
        add(kind, issue_identity(issue), f"#{issue['number']} {issue['title']}", text,
            f"{repo_url}/{'pull' if kind == 'pull_request' else 'issues'}/{issue['number']}",
            number=issue['number'], state=issue.get('state'), creator=issue.get('creator'),
            created_at=issue.get('created_at'), updated_at=issue.get('updated_at'),
            closed_at=issue.get('closed_at'), merged_at=issue.get('merged_at'))
    for document in data.get("docs", []):
        content = document.get("content") or ""
        if content:
            add("document", document["path"], document["name"], content,
                f"{repo_url}/blob/{repository['default_branch']}/{document['path']}")
    if len({document.id for document in documents}) != len(documents):
        raise ValueError("Duplicate vector projection identity")
    return documents


def index_github_data(data: dict, organization_id: str, connector_id: str, connector_name: str = "GitHub", *, chroma=None, embeddings=None) -> dict:
    documents = github_documents(data, organization_id, connector_id, connector_name)
    chroma = chroma if chroma is not None else get_chroma_service()
    embeddings = embeddings if embeddings is not None else get_embedding_service()
    # Small batches keep long repositories from holding all embeddings in memory.
    for start in range(0, len(documents), 32):
        batch = documents[start:start + 32]
        vectors = embeddings.embed_many([document.text for document in batch])
        if len(vectors) != len(batch):
            raise ValueError("Embedding count did not match document count")
        for document, vector in zip(batch, vectors):
            chroma.add_document(document.id, document.text, vector, document.metadata)

    # Immutable content-versioned projections remain available for offline inventory.
    # Only a successfully published manifest may make one readable.
    identity = SourceIdentity.from_repository(organization_id, connector_id, data["repository"])
    projection = projection_id(identity, data, connector_name)
    count = chroma.count({"projection_id": projection})
    if count != len(documents):
        raise ValueError("Incomplete vector projection")
    return {"status": "indexed", "documents_indexed": len(documents),
            "chroma_total": count, "error": None}
