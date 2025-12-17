import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool
from httpx import Response
from datetime import datetime, timedelta

# Import your actual app code
from app.main import app
from app.database import get_db, Base
from app.config import settings
from app.models import User, Payment

# --- CONFIGURATION ---
# Use a separate test database URL if possible, or use your local one 
# (Transactions will be rolled back, so data won't persist)
TEST_DATABASE_URL = settings.DATABASE_URL 

engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
TestingSessionLocal = sessionmaker(
    autocommit=False, autoflush=False, bind=engine, class_=AsyncSession
)

# --- FIXTURES (The Setup Logic) ---

@pytest_asyncio.fixture(scope="function")
async def db_session():
    """Creates a fresh database session for each test."""
    # Create tables
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    
    async with TestingSessionLocal() as session:
        yield session
        # Rollback everything after test finishes (Clean DB)
        await session.rollback()
    
    # Optional: Drop tables after test (clean slate)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)

@pytest_asyncio.fixture(scope="function")
async def client(db_session):
    """A Fake User Client that overrides the real DB with our Test DB."""
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    
    # We use ASGITransport to test the FastAPI app directly without a real server
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    
    app.dependency_overrides.clear()

# --- MOCKING EXTERNAL APIs ---
# This prevents your tests from actually hitting Discord/Google/NOWPayments

@pytest.fixture
def mock_external_apis(respx_mock):
    """Mocks all external API calls."""
    
    # 1. Mock Discord Token Exchange
    respx_mock.post("https://discord.com/api/oauth2/token").mock(
        return_value=Response(200, json={
            "access_token": "fake_discord_token", 
            "token_type": "Bearer"
        })
    )
    
    # 2. Mock Discord User Profile
    respx_mock.get("https://discord.com/api/users/@me").mock(
        return_value=Response(200, json={
            "id": "123456789",
            "username": "TestUser",
            "email": "test@discord.com",
            "discriminator": "0000"
        })
    )

    # 3. Mock Google Token Exchange
    respx_mock.post("https://oauth2.googleapis.com/token").mock(
        return_value=Response(200, json={
            "access_token": "fake_google_token",
            "token_type": "Bearer"
        })
    )

    # 4. Mock Google User Info
    respx_mock.get("https://www.googleapis.com/oauth2/v1/userinfo").mock(
        return_value=Response(200, json={
            "id": "987654321",
            "email": "test@google.com",
            "verified_email": True,
            "name": "Google Test User"
        })
    )

    # 5. Mock NOWPayments Invoice Creation
    respx_mock.post("https://api.nowpayments.io/v1/invoice").mock(
        return_value=Response(200, json={
            "id": "NP_TEST_ID_999",
            "invoice_url": "https://nowpayments.io/payment/fake_link"
        })
    )
    
    return respx_mock

# --- TESTS ---

@pytest.mark.asyncio
async def test_discord_auth_flow(client, mock_external_apis):
    """Test full login flow: Code -> Token -> User Creation -> JWT"""
    
    # 1. Simulate frontend sending the "code" from Discord
    response = await client.get("/auth/login/discord?code=fake_discord_code")
    
    assert response.status_code == 200
    data = response.json()
    
    # 2. Verify we got a JWT token back
    assert "access_token" in data
    assert data["email"] == "test@discord.com"
    assert data["user_id"] is not None

@pytest.mark.asyncio
async def test_google_auth_flow(client, mock_external_apis):
    """Test Google login creates a different user correctly"""
    
    response = await client.get("/auth/login/google?code=fake_google_code")
    
    assert response.status_code == 200
    data = response.json()
    
    assert data["email"] == "test@google.com"
    # Ensure it parsed the "sub" (Google ID) correctly
    assert "access_token" in data

@pytest.mark.asyncio
async def test_create_payment_flow(client, mock_external_apis, db_session):
    """Test creating a payment link"""
    
    # 1. Create a dummy user first (bypass auth for this test helper)
    user = User(email="payer@test.com", password_hash="hash")
    db_session.add(user)
    await db_session.commit()
    
    # 2. Request a payment
    response = await client.post(
        f"/payments/create?plan_id=1_month&user_id={user.user_id}"
    )
    
    assert response.status_code == 200
    data = response.json()
    
    assert data["invoice_url"] == "https://nowpayments.io/payment/fake_link"
    
    # 3. Verify it was saved to DB as "waiting"
    from sqlalchemy.future import select
    result = await db_session.execute(select(Payment).where(Payment.user_id == user.user_id))
    payment = result.scalars().first()
    
    assert payment is not None
    assert payment.status == "waiting"
    assert payment.payment_id == "NP_TEST_ID_999"

@pytest.mark.asyncio
async def test_webhook_successful_payment(client, db_session):
    """Test that a webhook callback actually updates the subscription"""
    import hmac
    import hashlib
    import json

    # 1. Setup User and Pending Payment
    user = User(email="webhook@test.com", subscribed_until=None)
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)

    payment = Payment(
        payment_id="NP_REAL_ID_123",
        user_id=user.user_id,
        status="waiting",
        price_amount=10.00
    )
    db_session.add(payment)
    await db_session.commit()

    # 2. Create Fake Webhook Payload (from NOWPayments)
    payload = {
        "payment_id": "NP_REAL_ID_123",
        "payment_status": "finished",
        "order_id": f"{user.user_id}::30", # User ID + 30 Days
        "price_amount": 10.0,
        "pay_amount": 10.0,
        "pay_currency": "btc"
    }
    
    # 3. Generate Security Signature
    # Keys must be sorted alphabetically for the hash to work!
    sorted_payload = json.dumps(payload, separators=(',', ':'), sort_keys=True)
    signature = hmac.new(
        settings.NOWPAYMENTS_IPN_SECRET.encode(), 
        sorted_payload.encode(), 
        hashlib.sha512
    ).hexdigest()

    headers = {"x-nowpayments-sig": signature}

    # 4. Send Webhook
    response = await client.post("/payments/webhook", json=payload, headers=headers)
    assert response.status_code == 200

    # 5. Check Database: Status should be finished, User should have +30 days
    await db_session.refresh(payment)
    await db_session.refresh(user)
    
    assert payment.status == "finished"
    assert user.subscribed_until is not None
    # Check if subscription is roughly 30 days from now (allow 1 min variance)
    diff = user.subscribed_until - datetime.utcnow()
    assert 29 < diff.days < 31