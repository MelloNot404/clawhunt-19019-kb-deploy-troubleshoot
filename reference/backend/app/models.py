"""Pydantic v2 request/response models for the Knowledge Base API."""
from __future__ import annotations

from pydantic import BaseModel, Field


class ArticleCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    summary: str = Field(default="", max_length=500)
    content: str = Field(..., min_length=1, max_length=20000)
    category: str = Field(default="general", min_length=1, max_length=60)
    tags: list[str] = Field(default_factory=list, max_length=20)


class ArticleUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    summary: str | None = Field(default=None, max_length=500)
    content: str | None = Field(default=None, min_length=1, max_length=20000)
    category: str | None = Field(default=None, min_length=1, max_length=60)
    tags: list[str] | None = Field(default=None, max_length=20)
