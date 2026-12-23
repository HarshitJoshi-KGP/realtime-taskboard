from fastapi import APIRouter
from app.api.v1 import auth, boards, demo, ws

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(boards.router)
api_router.include_router(demo.router)
api_router.include_router(ws.router)
