from fastapi import FastAPI
from app.routers import auth, payments, users
from app.database import engine, Base
import time

app = FastAPI()

# Create Tables on startup (For simplicity. In production use Alembic)
@app.on_event("startup")
async def init_tables():
    retries = 5
    while retries > 0:
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            print("✅ Database Connected & Tables Created")
            break
        except Exception as e:
            print(f"⚠️ Database not ready... retrying ({retries} left)")
            retries -= 1
            time.sleep(2)

app.include_router(auth.router, prefix="/auth", tags=["Auth"])
app.include_router(payments.router, prefix="/payments", tags=["Payments"])
app.include_router(users.router, prefix="/users", tags=["Users"])

@app.get("/")
def home():
    return {"msg": "Crypto Payment Backend Running"}