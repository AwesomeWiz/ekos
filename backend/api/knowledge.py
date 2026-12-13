"""Retired global retrieval router retained for compatibility with older imports."""

from fastapi import APIRouter

router = APIRouter(prefix="/knowledge", tags=["knowledge"])
