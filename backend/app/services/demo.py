"""
Private demo boards.

Each visitor who presses "Try the demo" gets a new board with two throw-away people on it, so
strangers never share a board and nothing they type is shown to the next visitor. Demo people and
their boards are deleted once they are a day old, the next time someone starts a demo.
"""
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import get_password_hash
from app.models.board import Activity, Board, BoardMember, Card, List, MemberRole
from app.models.user import User

DEMO_DOMAIN = "guest.example.com"  # reserved: nobody can own a mailbox here
DEMO_LIFETIME = timedelta(hours=24)

SAMPLE = {
    "To Do": [
        ("Drag me to In Progress", "Open this board as Ben in a second window first, then watch the card move there too."),
        ("Edit one card in both windows", "The second person to save is told that the card has changed. Nothing is overwritten."),
    ],
    "In Progress": [("Fan out events with Redis pub/sub", None)],
    "Done": [("Send events only after the database commit", None)],
}


def is_demo_email(email: str) -> bool:
    return email.endswith(f"@{DEMO_DOMAIN}")


async def delete_old_demos(db: AsyncSession, now: datetime | None = None) -> None:
    cutoff = (now or datetime.now(timezone.utc)) - DEMO_LIFETIME
    people = select(User.id).where(User.email.like(f"%@{DEMO_DOMAIN}"), User.created_at < cutoff)
    ids = list((await db.execute(people)).scalars())
    if not ids:
        return
    boards = select(Board.id).where(Board.owner_id.in_(ids))
    lists = select(List.id).where(List.board_id.in_(boards))
    # Children first, so this does not depend on the database cascading.
    await db.execute(delete(Card).where(Card.list_id.in_(lists)))
    await db.execute(delete(List).where(List.board_id.in_(boards)))
    await db.execute(delete(Activity).where(Activity.board_id.in_(boards) | Activity.actor_id.in_(ids)))
    await db.execute(delete(BoardMember).where(BoardMember.board_id.in_(boards) | BoardMember.user_id.in_(ids)))
    await db.execute(update(Card).where(Card.assignee_id.in_(ids)).values(assignee_id=None))
    await db.execute(delete(Board).where(Board.owner_id.in_(ids)))
    await db.execute(delete(User).where(User.id.in_(ids)))


async def create_demo(db: AsyncSession) -> tuple[User, User, Board]:
    """Two people and a filled board. The caller commits."""
    tag = secrets.token_hex(4)
    locked = get_password_hash(secrets.token_urlsafe(32))  # never shown, so nobody can log in with it
    asha, ben = (
        User(email=f"{name.lower()}-{tag}@{DEMO_DOMAIN}", username=f"{name}-{tag}", full_name=name, hashed_password=locked)
        for name in ("Asha", "Ben")
    )
    db.add_all([asha, ben])
    await db.flush()

    board = Board(title="Demo board", description="Private to you. Deleted after a day.", owner_id=asha.id)
    db.add(board)
    await db.flush()
    db.add_all([
        BoardMember(board_id=board.id, user_id=asha.id, role=MemberRole.OWNER),
        BoardMember(board_id=board.id, user_id=ben.id, role=MemberRole.MEMBER),
        Activity(board_id=board.id, actor_id=asha.id, action="board.created", entity_type="board",
                 entity_id=board.id, meta={"title": board.title}),
    ])
    for i, (title, cards) in enumerate(SAMPLE.items(), start=1):
        lst = List(board_id=board.id, title=title, position=float(i))
        db.add(lst)
        await db.flush()
        db.add_all(
            Card(list_id=lst.id, title=t, description=d, position=float(j)) for j, (t, d) in enumerate(cards, start=1)
        )
    return asha, ben, board
