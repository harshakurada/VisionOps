"""User accounts. New accounts are made in Supabase; an admin gives them a role here, or turns them off."""
from uuid import UUID

from fastapi import APIRouter, Request

from .auth import Admin
from .routes import db
from .schemas import UserChanges

router = APIRouter()


@router.get("/users")
def users(request: Request, user: Admin):
    rows = db(request).select("profiles", select="id:user_id,name,role,is_active,created_at", order="created_at,name",
                              limit=500)
    return {"items": rows}


@router.patch("/users/{user_id}")
def change_user(request: Request, user_id: UUID, body: UserChanges, user: Admin):
    db(request).call("update_user", p_actor=user.id, p_id=str(user_id), p_changes=body.model_dump(exclude_unset=True),
                     p_request_id=request.state.request_id)
    return {"id": str(user_id)}
