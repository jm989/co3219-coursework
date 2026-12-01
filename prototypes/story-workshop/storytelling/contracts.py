from typing import Literal

from pydantic import BaseModel, Field


Role = Literal["plot", "character", "continuity"]
Phase = Literal["propose", "review", "revise", "synthesise"]
ROLES = ("plot", "character", "continuity")


class Story(BaseModel):
    id: str
    version: int = Field(ge=0)
    content: str
    facts: list[str] = Field(default_factory=list)


class Contribution(BaseModel):
    proposal: str = Field(min_length=1, max_length=4500)
    reasoning_summary: str = Field(min_length=1, max_length=450)
    identified_conflicts: list[str] = Field(default_factory=list, max_length=8)


class Review(BaseModel):
    approved: bool
    score: float = Field(ge=0, le=1)
    issues: list[str] = Field(max_length=8)
    suggested_revision: str = Field(max_length=600)


class Task(BaseModel):
    id: str
    story: Story
    request: str
    role: Role
    phase: Phase
    proposals: dict[Role, Contribution] = Field(default_factory=dict)
    target: Role | None = None
    feedback: Review | None = None


class Result(BaseModel):
    task_id: str
    story_id: str
    base_version: int
    agent_id: Role
    phase: Phase
    output: Contribution | Review


class RoundRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=1000)
