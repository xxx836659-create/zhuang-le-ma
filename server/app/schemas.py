from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


Platform = Literal["windows", "macos", "linux"]


class ParseRequest(BaseModel):
    query: str = Field(min_length=1, max_length=200)


class PlanRequest(BaseModel):
    query: str = Field(min_length=1, max_length=200)
    software: str = Field(min_length=1, max_length=100)
    version: str = Field(min_length=1, max_length=50)
    platform: Platform
    architecture: str = Field(default="x64", max_length=20)
    client_id: str = Field(min_length=8, max_length=80)
    app_version: str = Field(default="1.0.0", max_length=30)
    force_refresh: bool = False


class FeedbackRequest(BaseModel):
    plan_id: str
    client_id: str = Field(min_length=8, max_length=80)
    rating: Literal["effective", "ineffective"]
    comment: str = Field(default="", max_length=1000)


class StatusRequest(BaseModel):
    status: Literal["active", "hidden", "archived", "new", "reviewed", "resolved"]

