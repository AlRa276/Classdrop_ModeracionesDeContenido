"""
Nivel 2 — Análisis de contenido visual (gratis, local).

Corre en 2 casos:
1. Imágenes (.png/.jpg): OCR directo con Tesseract.
2. PDFs: primero intenta extraer el texto real (si es un PDF de texto normal).
   Si el PDF no tiene texto extraíble (o casi nada, lo típico de una foto de
   examen guardada como PDF), se convierte cada página a imagen y se le
   corre OCR igual que a una foto. Así no importa si alguien "esconde" una
   foto de examen contestado dentro de un PDF para evitar la detección.

El texto que sea (extraído directo o por OCR) se vuelve a pasar por las
reglas del Nivel 1 — así detectamos tareas/exámenes fotografiados o
escritos directamente en el PDF, no solo en imágenes sueltas.
"""
import io
import logging

import fitz  # PyMuPDF
import httpx
import pytesseract
from PIL import Image

from app.niveles import nivel1_reglas
from app.schemas import VeredictoNivel

logger = logging.getLogger("moderacion.nivel2_ocr")

EXTENSIONES_IMAGEN = {"png", "jpg", "jpeg", "webp"}
MAXIMO_PAGINAS_PDF_A_REVISAR = 5  # control de costo/tiempo: no procesamos PDFs de 100 páginas completos
MINIMO_CARACTERES_POR_PAGINA = 20  # debajo de esto, asumimos que el PDF es una foto escaneada


def es_imagen(tipo_mime: str | None, nombre_archivo: str) -> bool:
    if tipo_mime and tipo_mime.startswith("image/"):
        return True
    extension = nombre_archivo.rsplit(".", 1)[-1].lower() if "." in nombre_archivo else ""
    return extension in EXTENSIONES_IMAGEN


def es_pdf(tipo_mime: str | None, nombre_archivo: str) -> bool:
    if tipo_mime == "application/pdf":
        return True
    return nombre_archivo.lower().endswith(".pdf")


def requiere_analisis_visual(tipo_mime: str | None, nombre_archivo: str) -> bool:
    """Nivel 2 corre para imágenes Y para PDFs (ver docstring del módulo)."""
    return es_imagen(tipo_mime, nombre_archivo) or es_pdf(tipo_mime, nombre_archivo)


async def _descargar(url: str) -> bytes:
    async with httpx.AsyncClient(timeout=20.0) as client:
        respuesta = await client.get(url)
        respuesta.raise_for_status()
        return respuesta.content


def _ocr_sobre_imagen(imagen_bytes: bytes) -> str:
    imagen = Image.open(io.BytesIO(imagen_bytes))
    return pytesseract.image_to_string(imagen, lang="spa+eng").strip()


def _procesar_pdf(pdf_bytes: bytes) -> str:
    """Extrae texto real del PDF; si viene prácticamente vacío (PDF escaneado),
    convierte las páginas a imagen y les corre OCR."""
    documento = fitz.open(stream=pdf_bytes, filetype="pdf")
    paginas_a_revisar = min(len(documento), MAXIMO_PAGINAS_PDF_A_REVISAR)

    texto_extraido = []
    for i in range(paginas_a_revisar):
        texto_extraido.append(documento[i].get_text())

    texto_completo = "\n".join(texto_extraido).strip()
    promedio_por_pagina = len(texto_completo) / max(paginas_a_revisar, 1)

    if promedio_por_pagina >= MINIMO_CARACTERES_POR_PAGINA:
        # Es un PDF de texto normal (resumen, guía, etc.) — no hace falta OCR.
        documento.close()
        return texto_completo

    # Muy poco o ningún texto extraíble -> probablemente son páginas escaneadas
    # (fotos de examen guardadas como PDF). Renderizamos cada página como
    # imagen y le corremos OCR, igual que a una foto normal.
    logger.info("PDF con poco texto extraíble (%.1f car/pág) — se procesa como escaneado, corriendo OCR", promedio_por_pagina)
    textos_ocr = []
    for i in range(paginas_a_revisar):
        pagina = documento[i]
        pixmap = pagina.get_pixmap(dpi=200)
        imagen_bytes = pixmap.tobytes("png")
        textos_ocr.append(_ocr_sobre_imagen(imagen_bytes))
    documento.close()

    return "\n".join(textos_ocr).strip()


async def extraer_texto(url_archivo: str, tipo_mime: str | None, nombre_archivo: str) -> str:
    """Descarga el archivo y extrae su texto (OCR o texto real, según el caso).
    Si algo falla, devuelve cadena vacía (nunca tumba el pipeline completo)."""
    try:
        contenido = await _descargar(url_archivo)

        if es_pdf(tipo_mime, nombre_archivo):
            return _procesar_pdf(contenido)
        return _ocr_sobre_imagen(contenido)
    except Exception as exc:  # noqa: BLE001 — a propósito: esto nunca debe tumbar el pipeline
        logger.warning("Nivel 2 falló para %s: %s", url_archivo, exc)
        return ""


async def ejecutar(url_archivo: str, tipo_mime: str | None, nombre_archivo: str) -> VeredictoNivel:
    texto_extraido = await extraer_texto(url_archivo, tipo_mime, nombre_archivo)

    if not texto_extraido:
        return VeredictoNivel(
            nivel="nivel2_ocr",
            veredicto="continuar",
            puntaje_riesgo=0,
            detalles={"texto_extraido": ""},
        )

    rechazo_fuerte, coincidencias, puntaje = nivel1_reglas.evaluar_texto(texto_extraido)

    return VeredictoNivel(
        nivel="nivel2_ocr",
        veredicto="rechazar" if rechazo_fuerte else "continuar",
        puntaje_riesgo=100 if rechazo_fuerte else puntaje,
        detalles={
            "texto_extraido": texto_extraido[:500],  # recortado, solo para auditoría
            "coincidencias": coincidencias,
        },
    )