from datetime import timedelta
from fastapi import APIRouter, HTTPException, Request, status, Depends
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from app.core.database import get_db
from app.core.security import get_password_hash, verify_password, create_access_token
from app.core.config import settings
from app.models.user import User
from app.schemas.user import UserCreate, UserOut, Token
from app.services.demo import is_demo_email
from app.services.rate_limit import client_ip, count_of, over_limit, reset
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/auth", tags=["auth"])

MAX_WRONG_PASSWORDS = 10  # for one account in 15 minutes
MAX_SIGNUPS = 20  # from one address in an hour


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def register(data: UserCreate, request: Request, db: AsyncSession = Depends(get_db)):
    if is_demo_email(data.email):  # these accounts are deleted after a day
        raise HTTPException(status_code=400, detail="Please use another email address")
    if await over_limit(f"signup:{client_ip(request)}", MAX_SIGNUPS, 3600):
        raise HTTPException(status_code=429, detail="Too many new accounts. Please try again later.")
    result = await db.execute(
        select(User).where((User.email == data.email) | (User.username == data.username))
    )
    # The email and the username can belong to two different people, so there may be two rows.
    if result.scalars().first():
        raise HTTPException(status_code=400, detail="Email or username already registered")

    user = User(
        email=data.email,
        username=data.username,
        hashed_password=get_password_hash(data.password),
        full_name=data.full_name,
    )
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:  # someone took the name between the check and the insert
        await db.rollback()
        raise HTTPException(status_code=400, detail="Email or username already registered")
    await db.refresh(user)
    return user


@router.post("/login", response_model=Token)
async def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: AsyncSession = Depends(get_db),
):
    email = form_data.username.strip().lower()
    failures = f"login:{email}"
    if await count_of(failures) >= MAX_WRONG_PASSWORDS:
        raise HTTPException(status_code=429, detail="Too many wrong passwords. Try again in 15 minutes.")
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()
    if not user or not verify_password(form_data.password, user.hashed_password):
        await over_limit(failures, MAX_WRONG_PASSWORDS, 15 * 60)
        raise HTTPException(status_code=401, detail="Incorrect email or password")
    await reset(failures)
    if not user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")

    access_token = create_access_token(
        subject=user.id,
        expires_delta=timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
    )
    return Token(access_token=access_token, user=UserOut.model_validate(user))
