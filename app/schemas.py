from pydantic import BaseModel, EmailStr
from typing import Optional
from datetime import datetime

# --- TOKEN (For Login Responses) ---
class Token(BaseModel):
    access_token: str
    token_type: str

class TokenData(BaseModel):
    user_id: Optional[str] = None

# --- USER (For Reading Profile Data) ---
class UserBase(BaseModel):
    email: Optional[str] = None

class UserCreate(UserBase):
    password: str

class UserRead(UserBase):
    user_id: int
    discord_id: Optional[str] = None
    google_id: Optional[str] = None
    joined_at: Optional[datetime] = None
    subscribed_until: Optional[datetime] = None
    is_active: bool

    class Config:
        # This tells Pydantic to read data even if it's a SQLAlchemy object
        from_attributes = True 

# --- PAYMENTS (For Creating/Reading Payments) ---
class PaymentRequest(BaseModel):
    user_id: int
    plan_id: str # e.g., "1_month"

class PaymentResponse(BaseModel):
    payment_id: str
    status: str
    invoice_url: Optional[str] = None
    price_amount: float
    created_at: datetime

    class Config:
        from_attributes = True