from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.security import create_access_token
from app.schemas.user import DemoOut, DemoStatus, Token, UserOut
from app.services.demo import DEMO_LIFETIME, create_demo, delete_old_demos
from app.services.rate_limit import client_ip, over_limit

router = APIRouter(prefix="/demo", tags=["demo"])


@router.get("", response_model=DemoStatus)
async def demo_status():
    return DemoStatus(enabled=settings.DEMO_MODE)


@router.post("", response_model=DemoOut, status_code=status.HTTP_201_CREATED)
async def start_demo(request: Request, db: AsyncSession = Depends(get_db)):
    if not settings.DEMO_MODE:
        raise HTTPException(status_code=404, detail="The demo is turned off")
    # The second limit covers everyone together, in case one caller hides behind many addresses.
    if await over_limit(f"demo:{client_ip(request)}", 10, 3600) or await over_limit("demo:all", 200, 3600):
        raise HTTPException(status_code=429, detail="Too many demos started. Please try again later.")

    await delete_old_demos(db)
    asha, ben, board = await create_demo(db)
    await db.commit()

    def session(user) -> Token:
        return Token(access_token=create_access_token(user.id, DEMO_LIFETIME), user=UserOut.model_validate(user))

    return DemoOut(board_id=board.id, you=session(asha), partner=session(ben))
