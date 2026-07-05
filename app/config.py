import os


class Settings:
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    api_key_interna: str = os.getenv("MODERATION_API_KEY", "")  # protege el endpoint (ver main.py)
    puerto: int = int(os.getenv("PORT", "8000"))


settings = Settings()