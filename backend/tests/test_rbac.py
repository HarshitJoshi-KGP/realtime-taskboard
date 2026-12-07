"""Unit tests for require_role logic (no DB required)."""
import pytest
from unittest.mock import MagicMock
from fastapi import HTTPException
from app.models.board import MemberRole, BoardMember
from app.core.deps import require_role


def _make_member(role: MemberRole) -> BoardMember:
    m = MagicMock(spec=BoardMember)
    m.role = role
    return m


@pytest.mark.asyncio
async def test_owner_allowed_when_in_roles():
    checker = require_role(MemberRole.ADMIN, MemberRole.OWNER)
    # Simulate the dependency receiving the member
    member = _make_member(MemberRole.OWNER)
    # The inner checker expects a BoardMember via Depends; call it directly
    result = await checker(member=member)
    assert result is member


@pytest.mark.asyncio
async def test_viewer_denied_for_member_actions():
    checker = require_role(MemberRole.MEMBER, MemberRole.ADMIN, MemberRole.OWNER)
    member = _make_member(MemberRole.VIEWER)
    with pytest.raises(HTTPException) as exc:
        await checker(member=member)
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_member_denied_for_admin_actions():
    checker = require_role(MemberRole.ADMIN, MemberRole.OWNER)
    member = _make_member(MemberRole.MEMBER)
    with pytest.raises(HTTPException) as exc:
        await checker(member=member)
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_admin_allowed_for_admin_actions():
    checker = require_role(MemberRole.ADMIN, MemberRole.OWNER)
    member = _make_member(MemberRole.ADMIN)
    result = await checker(member=member)
    assert result is member
