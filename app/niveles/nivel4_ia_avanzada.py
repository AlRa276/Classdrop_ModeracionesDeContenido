"""
Nivel 4 — IA avanzada externa (tiene costo, por eso SOLO se llama cuando
el Nivel 3 devuelve un veredicto "ambiguo"). Esto es control de costos real:
la mayoría del contenido nunca llega hasta aquí.

Soporta dos proveedores intercambiables mediante la variable de entorno
PROVEEDOR_IA_NIVEL4 (ver app/config.py):
  - "groq"   -> gratis, sin tarjeta, usa la librería openai apuntando a Groq.
  - "openai" -> el proveedor original (gpt-4o-mini), de paga.
"""
import json
import logging

from openai import AsyncOpenAI

from app.config import settings
from app.schemas import VeredictoNivel

logger = logging.getLogger("moderacion.nivel4_ia_avanzada")

_cliente: AsyncOpenAI | None = None

# Modelo por proveedor. openai/gpt-oss-20b es el modelo gratuito recomendado
# actualmente en Groq (llama-3.3-70b-versatile está en proceso de descontinuarse).
_MODELOS = {
    "groq": "openai/gpt-oss-20b",
    "openai": "gpt-4o-mini",
}

PROMPT_SISTEMA = """Eres un moderador de contenido para una app donde estudiantes universitarios \
comparten recursos académicos (resúmenes, guías, apuntes). Tu trabajo es detectar SOLO 2 cosas:
1. Contenido ofensivo, discriminatorio o spam.
2. Tareas o exámenes ya resueltos compartidos para copiar (esto no está permitido; \
resúmenes, guías de estudio y material de apoyo SÍ están permitidos).

Responde ÚNICAMENTE con un JSON con este formato exacto, sin texto adicional:
{"veredicto": "aprobar" | "rechazar" | "revisar", "razon": "explicación breve en español"}

Usa "revisar" solo si genuinamente no puedes decidir con la información dada."""


def _api_key_configurada() -> str:
    """Devuelve la API key correspondiente al proveedor activo."""
    if settings.proveedor_ia_nivel4 == "groq":
        return settings.groq_api_key
    return settings.openai_api_key


def _obtener_cliente() -> AsyncOpenAI:
    global _cliente
    if _cliente is None:
        if settings.proveedor_ia_nivel4 == "groq":
            # Groq expone un endpoint compatible con la librería de OpenAI;
            # solo cambia la URL base y la API key.
            _cliente = AsyncOpenAI(
                api_key=settings.groq_api_key,
                base_url="https://api.groq.com/openai/v1",
            )
        else:
            _cliente = AsyncOpenAI(api_key=settings.openai_api_key)
    return _cliente


async def ejecutar(titulo: str, descripcion: str, texto_ocr: str) -> VeredictoNivel:
    if not _api_key_configurada():
        logger.warning(
            "Nivel 4: no hay API key configurada para el proveedor '%s', mandando a revisión manual.",
            settings.proveedor_ia_nivel4,
        )
        return VeredictoNivel(
            nivel="nivel4_ia_avanzada",
            veredicto="revisar",
            puntaje_riesgo=50,
            detalles={"error": "sin_api_key"},
        )

    contenido_usuario = (
        f"Título: {titulo}\n"
        f"Descripción: {descripcion or '(sin descripción)'}\n"
        f"Texto extraído de la imagen (si aplica): {texto_ocr or '(no aplica)'}"
    )

    modelo = _MODELOS.get(settings.proveedor_ia_nivel4, _MODELOS["groq"])

    try:
        cliente = _obtener_cliente()
        respuesta = await cliente.chat.completions.create(
            model=modelo,
            messages=[
                {"role": "system", "content": PROMPT_SISTEMA},
                {"role": "user", "content": contenido_usuario},
            ],
            temperature=0,
            response_format={"type": "json_object"},
        )
        crudo = respuesta.choices[0].message.content
        datos = json.loads(crudo)

        veredicto = datos.get("veredicto", "revisar")
        if veredicto not in ("aprobar", "rechazar", "revisar"):
            veredicto = "revisar"

        puntaje = {"aprobar": 10, "revisar": 50, "rechazar": 90}[veredicto]

        return VeredictoNivel(
            nivel="nivel4_ia_avanzada",
            veredicto=veredicto,
            puntaje_riesgo=puntaje,
            detalles={"razon": datos.get("razon", ""), "proveedor": settings.proveedor_ia_nivel4, "modelo": modelo},
        )
    except Exception as exc:  # noqa: BLE001 — si el proveedor falla, nunca tumbamos el pipeline
        logger.error("Nivel 4 (%s) falló: %s", settings.proveedor_ia_nivel4, exc)
        return VeredictoNivel(
            nivel="nivel4_ia_avanzada",
            veredicto="revisar",
            puntaje_riesgo=50,
            detalles={"error": str(exc)},
        )