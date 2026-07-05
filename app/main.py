import logging

from fastapi import FastAPI, Header, HTTPException

from app.config import settings
from app.niveles import nivel3_clasificacion
from app.orquestador import moderar
from app.schemas import RespuestaModeracion, SolicitudModeracion

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("moderacion.main")

app = FastAPI(title="ClassDrop - Microservicio de Moderación", version="1.0.0")


@app.on_event("startup")
async def cargar_modelos_al_iniciar() -> None:
    """Carga los modelos de DistilBERT UNA sola vez cuando arranca el servicio,
    no en cada request (evita recargar ~250MB de modelo por cada archivo)."""
    logger.info("Iniciando carga de modelos de IA...")
    nivel3_clasificacion.cargar_modelos()
    logger.info("Microservicio listo para recibir solicitudes.")


@app.get("/salud")
async def salud():
    """Endpoint simple para que Railway/Render confirmen que el servicio sigue vivo."""
    return {"estado": "ok"}


def _validar_api_key(x_api_key: str | None) -> None:
    """Protege el endpoint para que solo tu backend de Node pueda llamarlo
    (no cualquiera que descubra la URL pública del microservicio)."""
    if settings.api_key_interna and x_api_key != settings.api_key_interna:
        raise HTTPException(status_code=401, detail="API key inválida o ausente")


@app.post("/moderar", response_model=RespuestaModeracion)
async def moderar_archivo(
    solicitud: SolicitudModeracion,
    x_api_key: str | None = Header(default=None),
):
    _validar_api_key(x_api_key)
    try:
        return await moderar(solicitud)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Error inesperado moderando archivo %s", solicitud.archivo_id)
        # Fail-safe: si algo truena, el archivo se manda a revisión humana,
        # NUNCA se bloquea la subida por un error del microservicio.
        return RespuestaModeracion(
            archivo_id=solicitud.archivo_id,
            veredicto_final="revisar",
            puntaje_riesgo=50,
            motivo=f"Error interno en moderación: {exc}",
            niveles_ejecutados=[],
        )