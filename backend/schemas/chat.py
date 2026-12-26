from typing import Literal

from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)

    review_entity: str | None = Field(default=None, max_length=128)
    previous_message: str | None = Field(default=None, max_length=2000)
    detail: Literal["concise", "standard", "detailed"] = "standard"

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Message must not be empty.")
        return value


class ChatSource(BaseModel):
    title: str | None = None
    source: str | None = None
    connector: str | None = None
    entity_type: str | None = None
    url: str | None = None
    repository: str | None = None
    snippet: str
    locator: str | None = None
    author: str | None = None
    authored_at: str | None = None
    committed_at: str | None = None
    state: str | None = None


class GraphRelationship(BaseModel):
    source: str
    relationship: str
    target: str


class ChatResponse(BaseModel):
    answer: str
    cited_evidence: bool | None = None
    sources: list[ChatSource] = Field(default_factory=list)
    graph_context: list[GraphRelationship] = Field(default_factory=list)
