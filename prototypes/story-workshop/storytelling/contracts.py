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
    reasoning_summary: str = Field(min_length=1, max_length=450, description="One short sentence explaining the passage.")
    identified_conflicts: list[str] = Field(
        default_factory=list, max_length=8,
        description="Unresolved contradictions in the returned passage. Empty when none remain.",
    )


class Review(BaseModel):
    approved: bool = Field(description="True when there is no blocking issue and the story may advance.")
    score: float = Field(ge=0, le=1)
    issues: list[str] = Field(
        max_length=8, description="Blocking issues only. Use an empty list for approval.",
    )
    suggested_revision: str = Field(
        max_length=600, description="Required changes for rejection. Use an empty string for approval.",
    )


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
