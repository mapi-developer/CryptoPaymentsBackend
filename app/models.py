from sqlalchemy import Column, Integer, String, DateTime, Boolean, DECIMAL, ForeignKey
from sqlalchemy.sql import func
from app.database import Base

class User(Base):
    __tablename__ = "users"
    user_id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True)
    password_hash = Column(String, nullable=True) # Null if using only OAuth
    discord_id = Column(String, unique=True, nullable=True)
    google_id = Column(String, unique=True, nullable=True)
    
    joined_at = Column(DateTime(timezone=True), server_default=func.now())
    subscribed_until = Column(DateTime(timezone=True), nullable=True)

class Payment(Base):
    __tablename__ = "payments"
    payment_id = Column(String, primary_key=True) # ID from NOWPayments
    user_id = Column(Integer, ForeignKey("users.user_id"))
    
    status = Column(String) # waiting, finished, failed
    price_amount = Column(DECIMAL(10, 2)) # e.g. 10.00
    pay_currency = Column(String) # e.g. btc
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())