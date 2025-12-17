from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    DATABASE_URL: str
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    
    # NOWPayments
    NOWPAYMENTS_API_KEY: str
    NOWPAYMENTS_IPN_SECRET: str
    
    # OAuth Credentials (Get these from Google/Discord Dev Portals)
    GOOGLE_CLIENT_ID: str
    GOOGLE_CLIENT_SECRET: str
    DISCORD_CLIENT_ID: str
    DISCORD_CLIENT_SECRET: str

    DISCORD_REDIRECT_URI: str = "http://localhost:8000/auth/login/discord"
    GOOGLE_REDIRECT_URI: str = "http://localhost:8000/auth/login/google"
    
    class Config:
        env_file = ".env"
        extra = "ignore"

settings = Settings()