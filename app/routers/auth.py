import httpx
from fastapi import APIRouter, Depends, HTTPException, status, Query # Added Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from starlette.responses import RedirectResponse

from app.database import get_db
from app.models import User
from app.utils import create_access_token
from app.config import settings
import urllib

router = APIRouter()

# --- DISCORD LOGIN ---

@router.get("/login/discord")
async def login_discord(
    code: str, 
    # Capture the 'state' parameter which contains the Flet App's local redirect URI
    state: str = Query(..., description="Local Flet App redirect URL"), 
    db: AsyncSession = Depends(get_db)
):
    async with httpx.AsyncClient() as client:
        # 1. Exchange Code for Token
        token_resp = await client.post(
            "https://discord.com/api/oauth2/token",
            data={
                "client_id": settings.DISCORD_CLIENT_ID,
                "client_secret": settings.DISCORD_CLIENT_SECRET,
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": settings.DISCORD_REDIRECT_URI,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        
        if token_resp.status_code != 200:
            print(f"❌ Discord Error: {token_resp.text}")
            # Rerun the initial request (to get a fresh code)
            raise HTTPException(status_code=400, detail="Invalid Discord Code")
            
        token_data = token_resp.json()
        access_token = token_data.get("access_token")

        # 2. Get User Profile
        user_resp = await client.get(
            "https://discord.com/api/users/@me",
            headers={"Authorization": f"Bearer {access_token}"}
        )
        discord_data = user_resp.json()

    # 3. Process Login (Creates User in DB)
    return await process_oauth_login(
        db, 
        email=discord_data.get("email"), 
        discord_id=discord_data.get("id"),
        google_id=None,
        local_redirect_url=state # Pass the destination URL
    )

# --- GOOGLE LOGIN ---

@router.get("/login/google")
async def login_google(
    code: str, 
    state: str = Query(..., description="Local Flet App redirect URL"),
    db: AsyncSession = Depends(get_db)
):
    async with httpx.AsyncClient() as client:
        token_resp = await client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": settings.GOOGLE_CLIENT_ID,
                "client_secret": settings.GOOGLE_CLIENT_SECRET,
                "redirect_uri": settings.GOOGLE_REDIRECT_URI,
                "grant_type": "authorization_code",
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        
        if token_resp.status_code != 200:
            print(f"❌ Google Error: {token_resp.text}")
            raise HTTPException(status_code=400, detail="Invalid Google Code")
            
        token_data = token_resp.json()
        access_token = token_data.get("access_token")

        user_resp = await client.get(
            "https://www.googleapis.com/oauth2/v1/userinfo",
            headers={"Authorization": f"Bearer {access_token}"}
        )
        google_data = user_resp.json()

    return await process_oauth_login(
        db, 
        email=google_data.get("email"), 
        discord_id=None,
        google_id=google_data.get("id"),
        local_redirect_url=state # Pass the destination URL
    )

# --- CORE LOGIN LOGIC (Updated to accept local_redirect_url) ---

async def process_oauth_login(
    db: AsyncSession, 
    email: str, 
    discord_id: str = None, 
    google_id: str = None, 
    local_redirect_url: str = None # NEW ARGUMENT
):
    if not email:
        raise HTTPException(status_code=400, detail="Email is required from provider")

    # [Database search and User creation logic remains the same]
    # ... (Omitted for brevity - assumes your user lookup/creation code is here) ...
    # Start of user lookup/creation:
    stmt = select(User).where(
        (User.discord_id == discord_id) if discord_id else (User.google_id == google_id)
    )
    result = await db.execute(stmt)
    user = result.scalars().first()

    if not user:
        stmt = select(User).where(User.email == email)
        result = await db.execute(stmt)
        user = result.scalars().first()
        
        if user:
            if discord_id: user.discord_id = discord_id
            if google_id: user.google_id = google_id
            await db.commit()
            await db.refresh(user)

    if not user:
        user = User(email=email, discord_id=discord_id, google_id=google_id)
        db.add(user)
        await db.commit()
        await db.refresh(user)
    # End of user lookup/creation

    access_token = create_access_token(data={"sub": str(user.user_id), "email": user.email})
    
    # --- REDIRECTION TO LOCAL FLET APP ---
    
    # 1. Prepare query parameters
    query_params = {
        "access_token": access_token, 
        "user_id": str(user.user_id),
        "token_type": "bearer"
    }

    # 2. Build the final redirect URL using the URL provided by the Flet app's state
    # Example: http://127.0.0.1:5000/oauth/callback?access_token=...&user_id=...
    
    # We must first unquote the URL the Flet app sent
    unquoted_local_url = urllib.parse.unquote(local_redirect_url)
    
    # Append the query string to the local URL
    redirect_to = f"{unquoted_local_url}?{urllib.parse.urlencode(query_params)}"

    # 3. Return the RedirectResponse
    return RedirectResponse(redirect_to, status_code=status.HTTP_303_SEE_OTHER)