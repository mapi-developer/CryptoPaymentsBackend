from fastapi import APIRouter, Depends, Request, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from app.database import get_db
from app.models import User, Payment
from app.config import settings
import httpx
import hmac
import hashlib
import json
from datetime import datetime, timedelta, timezone

router = APIRouter()

# PLANS CONFIGURATION (Months)
PLANS = {
    "1_week": {"price": 2.5, "days": 7},
    "1_month": {"price": 10.0, "days": 30},
    "3_months": {"price": 25.0, "days": 90},
}

@router.post("/create")
async def create_payment(plan_id: str, user_id: int, db: AsyncSession = Depends(get_db)):
    if plan_id not in PLANS:
        raise HTTPException(400, "Invalid Plan")
    
    plan = PLANS[plan_id]
    
    # Call NOWPayments API
    url = "https://api.nowpayments.io/v1/invoice"
    headers = {"x-api-key": settings.NOWPAYMENTS_API_KEY}
    payload = {
        "price_amount": plan['price'],
        "price_currency": "usd",
        "order_id": f"{user_id}::{plan['days']}", # Embed UserID AND Duration in Order ID
        "ipn_callback_url": "https://your-app.run.app/payments/webhook"
    }

    async with httpx.AsyncClient() as client:
        resp = await client.post(url, json=payload, headers=headers)
        data = resp.json()

    # Save initial payment record
    new_payment = Payment(
        payment_id=str(data['id']),
        user_id=user_id,
        status="waiting",
        price_amount=plan['price']
    )
    db.add(new_payment)
    await db.commit()
    
    return {"invoice_url": data['invoice_url']}

@router.post("/webhook")
async def webhook(request: Request, db: AsyncSession = Depends(get_db)):
    # 1. Verify Signature
    sig = request.headers.get('x-nowpayments-sig')
    data = await request.json()
    sorted_data = json.dumps(data, separators=(',', ':'), sort_keys=True)
    calc_sig = hmac.new(settings.NOWPAYMENTS_IPN_SECRET.encode(), sorted_data.encode(), hashlib.sha512).hexdigest()
    
    if sig != calc_sig:
        raise HTTPException(403, "Invalid Signature")

    if data.get('payment_status') == 'finished':
        payment_id = str(data.get('payment_id'))
        order_str = data.get('order_id') # "123::30"
        user_id, days_to_add = map(int, order_str.split("::"))

        # Update Payment Status
        result = await db.execute(select(Payment).where(Payment.payment_id == payment_id))
        payment = result.scalars().first()
        if payment:
            payment.status = "finished"

        # Update User Subscription (Stacking Logic)
        u_result = await db.execute(select(User).where(User.user_id == user_id))
        user = u_result.scalars().first()
        
        current_expiry = user.subscribed_until
        now = datetime.now(timezone.utc)

        # LOGIC: If subscription is active, add to END. If expired, add to NOW.
        if current_expiry and current_expiry > now:
            user.subscribed_until = current_expiry + timedelta(days=days_to_add)
        else:
            user.subscribed_until = now + timedelta(days=days_to_add)

        await db.commit()

    return {"status": "ok"}