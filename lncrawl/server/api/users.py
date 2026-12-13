from fastapi import APIRouter, Path

from ...context import ctx
from ...dao import User

# The root router
router = APIRouter()


@router.get("/{user_id}", summary="Get the user")
def get_user(
    user_id: str = Path(),
) -> User:
    return ctx.users.get(user_id)
