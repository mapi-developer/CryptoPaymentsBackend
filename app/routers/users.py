from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from app.database import get_db
from app.models import User

router = APIRouter()

@router.get("/{user_id}")
async def get_user_profile(user_id: int, db: AsyncSession = Depends(get_db)):
    """
    Get user info (Subscription status, Join date, etc.)
    """
    result = await db.execute(select(User).where(User.user_id == user_id))
    user = result.scalars().first()
    
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
        
    return {
        "user_id": user.user_id,
        "email": user.email,
        "joined_at": user.joined_at,
        "subscribed_until": user.subscribed_until,
        "is_active": True
    }