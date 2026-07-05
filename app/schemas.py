from typing import Literal, Optional

from pydantic import BaseModel


class SolicitudModeracion(BaseModel):
    archivo_id: str
    titulo: str
    descripcion: Optional[str] = ""
    nombre_archivo: str
    tipo_mime: Optional[str] = None
    tamano_bytes: int
    url_archivo: str


class VeredictoNivel(BaseModel):
    nivel: str
    veredicto: Literal["continuar", "aprobar", "rechazar", "ambiguo", "revisar"]
    puntaje_riesgo: int  # 0-100
    detalles: dict = {}


class RespuestaModeracion(BaseModel):
    archivo_id: str
    veredicto_final: Literal["aprobar", "rechazar", "revisar"]
    puntaje_riesgo: int  # 0-100, para priorizar la cola de moderación humana
    motivo: Optional[str] = None
    niveles_ejecutados: list[VeredictoNivel]