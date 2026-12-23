from fastapi import APIRouter, HTTPException, status, Depends, Query
from sqlalchemy import select, func, update
from sqlalchemy.orm import selectinload
from app.core.deps import CurrentUser, DbSession, get_board_member, require_role
from app.models.board import Board, BoardMember, List, Card, Activity, MemberRole
from app.models.user import User
from app.schemas.board import (
    BoardCreate, BoardUpdate, BoardOut, BoardDetail,
    ListCreate, ListUpdate, ListOut,
    CardCreate, CardUpdate, CardOut, CardMove,
    MemberAdd, MemberOut, ActivityOut,
)
from app.services.redis_service import (
    publish_event, invalidate_board_cache, cache_board, get_cached_board
)

router = APIRouter(prefix="/boards", tags=["boards"])


@router.post("", response_model=BoardOut, status_code=status.HTTP_201_CREATED)
async def create_board(data: BoardCreate, db: DbSession, current_user: CurrentUser):
    board = Board(title=data.title, description=data.description, owner_id=current_user.id)
    db.add(board)
    await db.flush()

    member = BoardMember(board_id=board.id, user_id=current_user.id, role=MemberRole.OWNER)
    db.add(member)

    for i, title in enumerate(["To Do", "In Progress", "Done"]):
        db.add(List(board_id=board.id, title=title, position=float(i + 1)))

    db.add(Activity(
        board_id=board.id,
        actor_id=current_user.id,
        action="board.created",
        entity_type="board",
        entity_id=board.id,
        meta={"title": board.title},
    ))
    await db.commit()
    await db.refresh(board)
    return board


@router.get("", response_model=list[BoardOut])
async def list_my_boards(db: DbSession, current_user: CurrentUser):
    result = await db.execute(
        select(Board)
        .join(BoardMember)
        .where(BoardMember.user_id == current_user.id)
        .order_by(Board.updated_at.desc())
    )
    return result.scalars().all()


@router.get("/{board_id}", response_model=BoardDetail)
async def get_board(board_id: int, db: DbSession, current_user: CurrentUser):
    await get_board_member(board_id, db, current_user)

    cached = await get_cached_board(board_id)
    if cached:
        return cached

    result = await db.execute(
        select(Board)
        .where(Board.id == board_id)
        .options(
            selectinload(Board.lists).selectinload(List.cards).selectinload(Card.assignee),
            selectinload(Board.members).selectinload(BoardMember.user),
        )
    )
    board = result.scalar_one_or_none()
    if not board:
        raise HTTPException(status_code=404, detail="Board not found")

    payload = BoardDetail.model_validate(board).model_dump(mode="json")
    await cache_board(board_id, payload, ttl=20)
    return board


@router.patch("/{board_id}", response_model=BoardOut)
async def update_board(
    board_id: int,
    data: BoardUpdate,
    db: DbSession,
    current_user: CurrentUser,
    member: BoardMember = Depends(require_role(MemberRole.ADMIN, MemberRole.OWNER)),
):
    result = await db.execute(select(Board).where(Board.id == board_id))
    board = result.scalar_one_or_none()
    if not board:
        raise HTTPException(status_code=404, detail="Board not found")

    if data.title is not None:
        board.title = data.title
    if data.description is not None:
        board.description = data.description

    db.add(Activity(
        board_id=board_id,
        actor_id=current_user.id,
        action="board.updated",
        entity_type="board",
        entity_id=board_id,
        meta=data.model_dump(exclude_unset=True, mode="json"),
    ))
    await db.commit()
    await db.refresh(board)
    await invalidate_board_cache(board_id)
    await publish_event(board_id, {
        "type": "board.updated",
        "board_id": board_id,
        "data": BoardOut.model_validate(board).model_dump(mode="json"),
    })
    return board


@router.post("/{board_id}/lists", response_model=ListOut, status_code=status.HTTP_201_CREATED)
async def create_list(
    board_id: int,
    data: ListCreate,
    db: DbSession,
    current_user: CurrentUser,
    member: BoardMember = Depends(require_role(MemberRole.MEMBER, MemberRole.ADMIN, MemberRole.OWNER)),
):
    result = await db.execute(select(func.max(List.position)).where(List.board_id == board_id))
    max_pos = result.scalar() or 0.0
    position = data.position if data.position is not None else max_pos + 1.0

    lst = List(board_id=board_id, title=data.title, position=position)
    db.add(lst)
    await db.flush()

    db.add(Activity(
        board_id=board_id,
        actor_id=current_user.id,
        action="list.created",
        entity_type="list",
        entity_id=lst.id,
        meta={"title": lst.title},
    ))
    await db.commit()
    await db.refresh(lst)
    await invalidate_board_cache(board_id)
    await publish_event(board_id, {
        "type": "list.created",
        "board_id": board_id,
        "data": ListOut.model_validate(lst).model_dump(mode="json"),
    })
    return lst


@router.patch("/{board_id}/lists/{list_id}", response_model=ListOut)
async def update_list(
    board_id: int,
    list_id: int,
    data: ListUpdate,
    db: DbSession,
    current_user: CurrentUser,
    member: BoardMember = Depends(require_role(MemberRole.MEMBER, MemberRole.ADMIN, MemberRole.OWNER)),
):
    values = {"version": List.version + 1}
    if data.title is not None:
        values["title"] = data.title
    if data.position is not None:
        values["position"] = data.position

    result = await db.execute(
        update(List)
        .where(List.id == list_id, List.board_id == board_id, List.version == data.version)
        .values(**values)
        .returning(List.id)
    )
    if result.fetchone() is None:
        existing = await db.execute(select(List).where(List.id == list_id, List.board_id == board_id))
        lst = existing.scalar_one_or_none()
        if not lst:
            raise HTTPException(status_code=404, detail="List not found")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Version conflict – list was modified by someone else",
                "current": ListOut.model_validate(lst).model_dump(mode="json"),
            },
        )

    result = await db.execute(select(List).where(List.id == list_id))
    lst = result.scalar_one()

    db.add(Activity(
        board_id=board_id,
        actor_id=current_user.id,
        action="list.updated",
        entity_type="list",
        entity_id=list_id,
        meta=data.model_dump(exclude_unset=True, mode="json"),
    ))
    await db.commit()
    await invalidate_board_cache(board_id)
    await publish_event(board_id, {
        "type": "list.updated",
        "board_id": board_id,
        "data": ListOut.model_validate(lst).model_dump(mode="json"),
    })
    return lst


@router.delete("/{board_id}/lists/{list_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_list(
    board_id: int,
    list_id: int,
    db: DbSession,
    current_user: CurrentUser,
    member: BoardMember = Depends(require_role(MemberRole.ADMIN, MemberRole.OWNER)),
):
    result = await db.execute(select(List).where(List.id == list_id, List.board_id == board_id))
    lst = result.scalar_one_or_none()
    if not lst:
        raise HTTPException(status_code=404, detail="List not found")

    title = lst.title
    await db.delete(lst)
    db.add(Activity(
        board_id=board_id,
        actor_id=current_user.id,
        action="list.deleted",
        entity_type="list",
        entity_id=list_id,
        meta={"title": title},
    ))
    await db.commit()
    await invalidate_board_cache(board_id)
    await publish_event(board_id, {"type": "list.deleted", "board_id": board_id, "list_id": list_id})


@router.post("/{board_id}/lists/{list_id}/cards", response_model=CardOut, status_code=status.HTTP_201_CREATED)
async def create_card(
    board_id: int,
    list_id: int,
    data: CardCreate,
    db: DbSession,
    current_user: CurrentUser,
    member: BoardMember = Depends(require_role(MemberRole.MEMBER, MemberRole.ADMIN, MemberRole.OWNER)),
):
    result = await db.execute(select(List).where(List.id == list_id, List.board_id == board_id))
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="List not found")

    if data.assignee_id is not None:
        m = await db.execute(
            select(BoardMember).where(
                BoardMember.board_id == board_id,
                BoardMember.user_id == data.assignee_id,
            )
        )
        if not m.scalar_one_or_none():
            raise HTTPException(status_code=400, detail="Assignee is not a member of this board")

    result = await db.execute(select(func.max(Card.position)).where(Card.list_id == list_id))
    max_pos = result.scalar() or 0.0
    position = data.position if data.position is not None else max_pos + 1.0

    card = Card(
        list_id=list_id,
        title=data.title,
        description=data.description,
        position=position,
        assignee_id=data.assignee_id,
        due_date=data.due_date,
    )
    db.add(card)
    await db.flush()

    db.add(Activity(
        board_id=board_id,
        actor_id=current_user.id,
        action="card.created",
        entity_type="card",
        entity_id=card.id,
        meta={"title": card.title, "list_id": list_id},
    ))
    await db.commit()

    result = await db.execute(
        select(Card).where(Card.id == card.id).options(selectinload(Card.assignee))
    )
    card = result.scalar_one()
    await invalidate_board_cache(board_id)
    await publish_event(board_id, {
        "type": "card.created",
        "board_id": board_id,
        "data": CardOut.model_validate(card).model_dump(mode="json"),
    })
    return card


@router.patch("/{board_id}/cards/{card_id}", response_model=CardOut)
async def update_card(
    board_id: int,
    card_id: int,
    data: CardUpdate,
    db: DbSession,
    current_user: CurrentUser,
    member: BoardMember = Depends(require_role(MemberRole.MEMBER, MemberRole.ADMIN, MemberRole.OWNER)),
):
    values: dict = {"version": Card.version + 1}
    dump = data.model_dump(exclude_unset=True)
    for field in ("title", "description", "position", "assignee_id", "due_date"):
        if field in dump:
            if field == "title" and dump[field] is None:
                raise HTTPException(status_code=422, detail="title cannot be null")
            values[field] = dump[field]

    if "assignee_id" in values and values["assignee_id"] is not None:
        m = await db.execute(
            select(BoardMember).where(
                BoardMember.board_id == board_id,
                BoardMember.user_id == values["assignee_id"],
            )
        )
        if not m.scalar_one_or_none():
            raise HTTPException(status_code=400, detail="Assignee is not a member of this board")

    result = await db.execute(
        update(Card)
        .where(
            Card.id == card_id,
            Card.version == data.version,
            Card.list_id.in_(select(List.id).where(List.board_id == board_id)),
        )
        .values(**values)
        .returning(Card.id)
    )
    if result.fetchone() is None:
        existing = await db.execute(
            select(Card)
            .join(List)
            .where(Card.id == card_id, List.board_id == board_id)
            .options(selectinload(Card.assignee))
        )
        card = existing.scalar_one_or_none()
        if not card:
            raise HTTPException(status_code=404, detail="Card not found")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Version conflict – card was modified by someone else",
                "current": CardOut.model_validate(card).model_dump(mode="json"),
            },
        )

    result = await db.execute(
        select(Card).where(Card.id == card_id).options(selectinload(Card.assignee))
    )
    card = result.scalar_one()

    db.add(Activity(
        board_id=board_id,
        actor_id=current_user.id,
        action="card.updated",
        entity_type="card",
        entity_id=card_id,
        meta=data.model_dump(exclude_unset=True, mode="json"),  # dates must be JSON-safe
    ))
    await db.commit()
    await invalidate_board_cache(board_id)
    await publish_event(board_id, {
        "type": "card.updated",
        "board_id": board_id,
        "data": CardOut.model_validate(card).model_dump(mode="json"),
    })
    return card


@router.post("/{board_id}/cards/{card_id}/move", response_model=CardOut)
async def move_card(
    board_id: int,
    card_id: int,
    data: CardMove,
    db: DbSession,
    current_user: CurrentUser,
    member: BoardMember = Depends(require_role(MemberRole.MEMBER, MemberRole.ADMIN, MemberRole.OWNER)),
):
    result = await db.execute(select(List).where(List.id == data.list_id, List.board_id == board_id))
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Target list not found")

    # Capture current list_id for activity log
    cur = await db.execute(
        select(Card.list_id).where(
            Card.id == card_id,
            Card.list_id.in_(select(List.id).where(List.board_id == board_id)),
        )
    )
    old_list_row = cur.fetchone()
    if not old_list_row:
        raise HTTPException(status_code=404, detail="Card not found")
    from_list_id = old_list_row[0]

    result = await db.execute(
        update(Card)
        .where(
            Card.id == card_id,
            Card.version == data.version,
            Card.list_id.in_(select(List.id).where(List.board_id == board_id)),
        )
        .values(list_id=data.list_id, position=data.position, version=Card.version + 1)
        .returning(Card.id)
    )
    if result.fetchone() is None:
        existing = await db.execute(
            select(Card)
            .join(List)
            .where(Card.id == card_id, List.board_id == board_id)
            .options(selectinload(Card.assignee))
        )
        card = existing.scalar_one_or_none()
        if not card:
            raise HTTPException(status_code=404, detail="Card not found")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Version conflict – card was modified by someone else",
                "current": CardOut.model_validate(card).model_dump(mode="json"),
            },
        )

    result = await db.execute(
        select(Card).where(Card.id == card_id).options(selectinload(Card.assignee))
    )
    card = result.scalar_one()

    db.add(Activity(
        board_id=board_id,
        actor_id=current_user.id,
        action="card.moved",
        entity_type="card",
        entity_id=card_id,
        meta={"from_list_id": from_list_id, "to_list_id": data.list_id, "position": data.position},
    ))
    await db.commit()
    await invalidate_board_cache(board_id)
    await publish_event(board_id, {
        "type": "card.moved",
        "board_id": board_id,
        "data": CardOut.model_validate(card).model_dump(mode="json"),
    })
    return card


@router.delete("/{board_id}/cards/{card_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_card(
    board_id: int,
    card_id: int,
    db: DbSession,
    current_user: CurrentUser,
    member: BoardMember = Depends(require_role(MemberRole.MEMBER, MemberRole.ADMIN, MemberRole.OWNER)),
):
    result = await db.execute(
        select(Card).join(List).where(Card.id == card_id, List.board_id == board_id)
    )
    card = result.scalar_one_or_none()
    if not card:
        raise HTTPException(status_code=404, detail="Card not found")

    title = card.title
    await db.delete(card)
    db.add(Activity(
        board_id=board_id,
        actor_id=current_user.id,
        action="card.deleted",
        entity_type="card",
        entity_id=card_id,
        meta={"title": title},
    ))
    await db.commit()
    await invalidate_board_cache(board_id)
    await publish_event(board_id, {"type": "card.deleted", "board_id": board_id, "card_id": card_id})


@router.post("/{board_id}/members", response_model=MemberOut, status_code=status.HTTP_201_CREATED)
async def add_member(
    board_id: int,
    data: MemberAdd,
    db: DbSession,
    current_user: CurrentUser,
    member: BoardMember = Depends(require_role(MemberRole.ADMIN, MemberRole.OWNER)),
):
    if data.role == MemberRole.OWNER:
        raise HTTPException(status_code=400, detail="The owner role cannot be assigned")
    if member.role != MemberRole.OWNER and data.role == MemberRole.ADMIN:
        raise HTTPException(status_code=403, detail="Only the owner can add admins")

    if data.user_id is not None:
        query = select(User).where(User.id == data.user_id)
    else:
        query = select(User).where(User.email == str(data.email).strip().lower())
    target = (await db.execute(query)).scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")

    result = await db.execute(
        select(BoardMember).where(BoardMember.board_id == board_id, BoardMember.user_id == target.id)
    )
    if result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="User is already a member")

    new_member = BoardMember(board_id=board_id, user_id=target.id, role=data.role)
    db.add(new_member)
    await db.flush()

    db.add(Activity(
        board_id=board_id,
        actor_id=current_user.id,
        action="member.added",
        entity_type="member",
        entity_id=new_member.id,
        meta={"user_id": target.id, "role": data.role.value},
    ))
    await db.commit()
    await invalidate_board_cache(board_id)

    result = await db.execute(
        select(BoardMember).where(BoardMember.id == new_member.id).options(selectinload(BoardMember.user))
    )
    new_member = result.scalar_one()
    await publish_event(board_id, {
        "type": "member.added",
        "board_id": board_id,
        "data": MemberOut.model_validate(new_member).model_dump(mode="json"),
    })
    return new_member


@router.delete("/{board_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(
    board_id: int,
    user_id: int,
    db: DbSession,
    current_user: CurrentUser,
    member: BoardMember = Depends(require_role(MemberRole.ADMIN, MemberRole.OWNER)),
):
    result = await db.execute(
        select(BoardMember).where(BoardMember.board_id == board_id, BoardMember.user_id == user_id)
    )
    target = result.scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=404, detail="Member not found")
    if target.role == MemberRole.OWNER:
        raise HTTPException(status_code=400, detail="The board owner cannot be removed")
    if target.role == MemberRole.ADMIN and member.role != MemberRole.OWNER:
        raise HTTPException(status_code=403, detail="Only the owner can remove admins")

    # Cards assigned to the removed user would point at someone with no access.
    await db.execute(
        update(Card)
        .where(Card.assignee_id == user_id, Card.list_id.in_(select(List.id).where(List.board_id == board_id)))
        .values(assignee_id=None)
    )
    await db.delete(target)
    db.add(Activity(
        board_id=board_id,
        actor_id=current_user.id,
        action="member.removed",
        entity_type="member",
        entity_id=target.id,
        meta={"user_id": user_id},
    ))
    await db.commit()
    await invalidate_board_cache(board_id)
    await publish_event(board_id, {"type": "member.removed", "board_id": board_id, "user_id": user_id})


@router.get("/{board_id}/activities", response_model=list[ActivityOut])
async def get_activities(
    board_id: int,
    db: DbSession,
    current_user: CurrentUser,
    cursor: int | None = Query(None, description="Activity ID to start after (older)"),
    limit: int = Query(30, ge=1, le=100),
):
    await get_board_member(board_id, db, current_user)

    query = (
        select(Activity)
        .where(Activity.board_id == board_id)
        .options(selectinload(Activity.actor))
        .order_by(Activity.id.desc())
        .limit(limit)
    )
    if cursor:
        query = query.where(Activity.id < cursor)

    result = await db.execute(query)
    return result.scalars().all()
