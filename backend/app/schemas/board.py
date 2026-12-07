from datetime import datetime
from typing import Any
from pydantic import BaseModel, EmailStr, Field, ConfigDict, model_validator
from app.models.board import MemberRole


class UserBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    full_name: str | None = None


class BoardCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    description: str | None = None


class BoardUpdate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=255)
    description: str | None = None


class BoardOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    description: str | None
    owner_id: int
    created_at: datetime
    updated_at: datetime


class ListCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    position: float | None = None


class ListUpdate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=255)
    position: float | None = None
    version: int  # required for optimistic concurrency


class ListOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    board_id: int
    title: str
    position: float
    version: int
    created_at: datetime
    updated_at: datetime


class CardCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=500)
    description: str | None = None
    position: float | None = None
    assignee_id: int | None = None
    due_date: datetime | None = None


class CardUpdate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=500)
    description: str | None = None
    position: float | None = None
    assignee_id: int | None = None
    due_date: datetime | None = None
    version: int  # required for optimistic concurrency


class CardMove(BaseModel):
    list_id: int
    position: float
    version: int


class CardOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    list_id: int
    title: str
    description: str | None
    position: float
    assignee_id: int | None
    due_date: datetime | None
    version: int
    created_at: datetime
    updated_at: datetime
    assignee: UserBrief | None = None


class ListWithCards(ListOut):
    """List including nested cards — used in board detail responses."""
    cards: list[CardOut] = []


class MemberAdd(BaseModel):
    """Add a member by user id *or* by email (exactly one)."""
    user_id: int | None = None
    email: EmailStr | None = None
    role: MemberRole = MemberRole.MEMBER

    @model_validator(mode="after")
    def exactly_one_identifier(self):
        if (self.user_id is None) == (self.email is None):
            raise ValueError("Provide exactly one of user_id or email")
        return self


class MemberOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    board_id: int
    user_id: int
    role: MemberRole
    joined_at: datetime
    user: UserBrief | None = None


class ActivityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    board_id: int
    actor_id: int
    action: str
    entity_type: str
    entity_id: int | None
    meta: dict[str, Any] | None
    created_at: datetime
    actor: UserBrief | None = None


class BoardDetail(BoardOut):
    lists: list[ListWithCards] = []
    members: list[MemberOut] = []
