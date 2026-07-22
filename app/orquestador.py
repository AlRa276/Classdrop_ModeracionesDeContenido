"""
Orquesta los 4 niveles de moderación, en orden, aplicando control de costos:
cada nivel solo corre si el anterior no dio ya un veredicto definitivo.

NOTA: Los archivos PDF nunca se aprueban de forma 100% automática. Pasan por
todos los niveles igual que cualquier otro archivo (para poder rechazarlos si
hay contenido claramente prohibido), pero si el pipeline llegaría a aprobarlos,
en su lugar se envían a revisión manual ("revisar"). Esto es porque un PDF
puede esconder contenido (texto, imágenes escaneadas) que conviene que un
humano confirme antes de publicarse.
"""
import logging

from app.niveles import nivel1_reglas, nivel2_ocr, nivel3_clasificacion, nivel4_ia_avanzada
from app.schemas import RespuestaModeracion, SolicitudModeracion, VeredictoNivel

logger = logging.getLogger("moderacion.orquestador")


async def moderar(solicitud: SolicitudModeracion) -> RespuestaModeracion:
    niveles_ejecutados: list[VeredictoNivel] = []
    texto_ocr = ""

    # Los PDF siempre pasan por revisión manual si el pipeline los aprobaría.
    es_pdf = nivel2_ocr.es_pdf(solicitud.tipo_mime, solicitud.nombre_archivo)

    # --- Nivel 1: reglas (siempre corre, es gratis) ---
    v1 = nivel1_reglas.ejecutar(
        titulo=solicitud.titulo,
        descripcion=solicitud.descripcion or "",
        nombre_archivo=solicitud.nombre_archivo,
        tamano_bytes=solicitud.tamano_bytes,
    )
    niveles_ejecutados.append(v1)

    if v1.veredicto == "rechazar":
        return _finalizar(solicitud.archivo_id, "rechazar", v1.puntaje_riesgo, niveles_ejecutados,
                           motivo="Detectado por reglas automáticas (Nivel 1)")

    # --- Nivel 2: análisis visual (imágenes directas, y PDFs: texto real u OCR si están escaneados) ---
    if nivel2_ocr.requiere_analisis_visual(solicitud.tipo_mime, solicitud.nombre_archivo):
        v2 = await nivel2_ocr.ejecutar(solicitud.url_archivo, solicitud.tipo_mime, solicitud.nombre_archivo)
        niveles_ejecutados.append(v2)
        texto_ocr = v2.detalles.get("texto_extraido", "")

        if v2.veredicto == "rechazar":
            return _finalizar(solicitud.archivo_id, "rechazar", v2.puntaje_riesgo, niveles_ejecutados,
                               motivo="Texto extraído del archivo coincide con contenido no permitido (Nivel 2)")

    # --- Nivel 3: clasificación DistilBERT ---
    texto_para_clasificar = f"{solicitud.titulo} {solicitud.descripcion or ''} {texto_ocr}".strip()
    v3 = nivel3_clasificacion.ejecutar(texto_para_clasificar)
    niveles_ejecutados.append(v3)

    if v3.veredicto == "rechazar":
        return _finalizar(solicitud.archivo_id, "rechazar", v3.puntaje_riesgo, niveles_ejecutados,
                           motivo="Clasificado como no permitido por el modelo de IA (Nivel 3)")

    if v3.veredicto == "aprobar":
        return _finalizar_aprobacion(solicitud.archivo_id, v3.puntaje_riesgo, niveles_ejecutados, es_pdf)

    # --- Nivel 4: IA avanzada, SOLO si Nivel 3 quedó ambiguo (control de costos) ---
    if v3.veredicto == "ambiguo":
        v4 = await nivel4_ia_avanzada.ejecutar(solicitud.titulo, solicitud.descripcion or "", texto_ocr)
        niveles_ejecutados.append(v4)

        if v4.veredicto == "aprobar":
            return _finalizar_aprobacion(solicitud.archivo_id, v4.puntaje_riesgo, niveles_ejecutados, es_pdf)
        if v4.veredicto == "rechazar":
            return _finalizar(solicitud.archivo_id, "rechazar", v4.puntaje_riesgo, niveles_ejecutados,
                               motivo=v4.detalles.get("razon", "Rechazado por IA avanzada (Nivel 4)"))

        return _finalizar(solicitud.archivo_id, "revisar", v4.puntaje_riesgo, niveles_ejecutados)

    # Nunca debería llegar aquí, pero por seguridad: manda a revisión humana.
    return _finalizar(solicitud.archivo_id, "revisar", v3.puntaje_riesgo, niveles_ejecutados)


def _finalizar_aprobacion(
    archivo_id: str,
    puntaje_riesgo: int,
    niveles: list[VeredictoNivel],
    es_pdf: bool,
) -> RespuestaModeracion:
    """El pipeline decidió 'aprobar'. Si es un PDF, lo convertimos en 'revisar'
    para que siempre pase por un humano antes de publicarse."""
    if es_pdf:
        return _finalizar(archivo_id, "revisar", puntaje_riesgo, niveles,
                           motivo="Los archivos PDF siempre se envían a revisión manual antes de publicarse")
    return _finalizar(archivo_id, "aprobar", puntaje_riesgo, niveles)


def _finalizar(
    archivo_id: str,
    veredicto_final: str,
    puntaje_riesgo: int,
    niveles: list[VeredictoNivel],
    motivo: str | None = None,
) -> RespuestaModeracion:
    logger.info("Archivo %s -> veredicto=%s riesgo=%s", archivo_id, veredicto_final, puntaje_riesgo)
    return RespuestaModeracion(
        archivo_id=archivo_id,
        veredicto_final=veredicto_final,
        puntaje_riesgo=puntaje_riesgo,
        motivo=motivo,
        niveles_ejecutados=niveles,
    )