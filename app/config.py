import os


class Settings:
    # --- Nivel 4: proveedor de IA avanzada ---
    # "groq" (gratis, recomendado para pruebas) u "openai" (de paga)
    proveedor_ia_nivel4: str = os.getenv("PROVEEDOR_IA_NIVEL4", "groq")

    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")

    api_key_interna: str = os.getenv("MODERATION_API_KEY", "")  # protege el endpoint (ver main.py)
    puerto: int = int(os.getenv("PORT", "8000"))


settings = Settings()