"""Application projection publication and controlled-demo authorization records."""

from sqlalchemy import Column, String, Text, BigInteger, Boolean
from models.base import Base


class GitHubProjection(Base):
    __tablename__ = "github_source_projections"

    connector_id = Column(String(36), primary_key=True)
    organization_id = Column(String(36), nullable=False)
    publication_id = Column(String(36), nullable=False)
    repository_id = Column(String(100), nullable=True)
    alias = Column(String(500), nullable=True)
    configured_alias = Column(String(500), nullable=False)
    projection_id = Column(String(64), nullable=True)
    resource_keys = Column(Text, nullable=True)
    ready = Column(Boolean, nullable=False, default=False)


class GitHubProjectionGrant(Base):
    __tablename__ = "github_source_projection_grants"

    connector_id = Column(String(36), primary_key=True)
    principal_id = Column(String(36), primary_key=True)
    organization_id = Column(String(36), nullable=False)
    publication_id = Column(String(36), nullable=False)
    grant_id = Column(String(36), nullable=False)
    resource_keys = Column(Text, nullable=False)
    expires_us = Column(BigInteger, nullable=False)
