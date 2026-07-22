"""
Nivel 3 — Clasificación automática con modelos DistilBERT reales (gratis, pero
pesa RAM/CPU porque corre localmente en este servicio).

Dos modelos:
1. Toxicidad: martin-ha/toxic-comment-model (DistilBERT, entrenado en inglés
   sobre comentarios tóxicos de Jigsaw/Kaggle).
2. "Tarea resuelta": typeform/distilbert-base-uncased-mnli (DistilBERT
   entrenado para NLI), usado en modo zero-shot con candidate_labels en
   inglés.

⚠️ Limitación conocida: ambos modelos son en inglés. Para contenido en
español, el Nivel 1 (palabras clave en español) sigue siendo la defensa
principal; estos modelos dan una señal adicional, no perfecta. Una mejora
futura natural es reemplazarlos por versiones multilingües o fine-tuneadas
con datos propios en español.

Los modelos se cargan UNA sola vez al iniciar el proceso (no en cada
request), porque cargar un modelo de ~250MB en cada llamada sería
carísimo en tiempo y memoria.

CAMBIO 22-JUL: Agregada optimización de memoria con torch.no_grad() y
model.eval() para reducir consumo durante inferencia. El Nivel 4 (Groq)
también reduce carga al ser gratis.
"""
import logging

import torch
from transformers import pipeline

from app.schemas import VeredictoNivel

logger = logging.getLogger("moderacion.nivel3_clasificacion")

_clasificador_toxicidad = None
_clasificador_zero_shot = None

ETIQUETAS_TAREA_RESUELTA = [
    "completed homework or exam answers",
    "useful educational study material",
    "general question or discussion",
]

UMBRAL_ALTO = 0.75
UMBRAL_BAJO = 0.25


def cargar_modelos() -> None:
    """Se llama una vez al arrancar la app (ver app/main.py -> evento startup)."""
    global _clasificador_toxicidad, _clasificador_zero_shot

    logger.info("Cargando modelo de toxicidad (martin-ha/toxic-comment-model)...")
    _clasificador_toxicidad = pipeline(
        "text-classification",
        model="martin-ha/toxic-comment-model",
        tokenizer="martin-ha/toxic-comment-model",
    )
    # Optimizar memoria: eval mode + no_grad por defecto
    _clasificador_toxicidad.model.eval()

    logger.info("Cargando modelo zero-shot (typeform/distilbert-base-uncased-mnli)...")
    _clasificador_zero_shot = pipeline(
        "zero-shot-classification",
        model="typeform/distilbert-base-uncased-mnli",
    )
    _clasificador_zero_shot.model.eval()

    logger.info("Modelos de Nivel 3 cargados correctamente.")


def _puntaje_toxicidad(texto: str) -> float:
    with torch.no_grad():
        resultado = _clasificador_toxicidad(texto[:512])[0]  # trunca: DistilBERT tiene límite de tokens
    # El modelo devuelve label "toxic" o "non-toxic" con un score de confianza
    if resultado["label"].lower().startswith("toxic"):
        return float(resultado["score"])
    return 1.0 - float(resultado["score"])


def _puntaje_tarea_resuelta(texto: str) -> float:
    with torch.no_grad():
        resultado = _clasificador_zero_shot(texto[:512], candidate_labels=ETIQUETAS_TAREA_RESUELTA)
    # Tomamos la probabilidad asignada específicamente a la etiqueta de "tarea resuelta"
    indice = resultado["labels"].index(ETIQUETAS_TAREA_RESUELTA[0])
    return float(resultado["scores"][indice])


def ejecutar(texto: str) -> VeredictoNivel:
    if _clasificador_toxicidad is None or _clasificador_zero_shot is None:
        # Fail-safe: si los modelos no cargaron (ej. memoria insuficiente en el
        # hosting), no tumbamos el pipeline — pasamos a revisión humana.
        logger.error("Nivel 3: modelos no están cargados, saltando a revisión manual.")
        return VeredictoNivel(
            nivel="nivel3_clasificacion",
            veredicto="revisar",
            puntaje_riesgo=50,
            detalles={"error": "modelos_no_disponibles"},
        )

    if not texto or not texto.strip():
        return VeredictoNivel(nivel="nivel3_clasificacion", veredicto="continuar", puntaje_riesgo=0, detalles={})

    toxicidad = _puntaje_toxicidad(texto)
    tarea_resuelta = _puntaje_tarea_resuelta(texto)
    puntaje_final = round(max(toxicidad, tarea_resuelta) * 100)

    detalles = {"toxicidad": round(toxicidad, 3), "tarea_resuelta": round(tarea_resuelta, 3)}

    if toxicidad >= UMBRAL_ALTO or tarea_resuelta >= UMBRAL_ALTO:
        return VeredictoNivel(nivel="nivel3_clasificacion", veredicto="rechazar", puntaje_riesgo=puntaje_final, detalles=detalles)

    if toxicidad <= UMBRAL_BAJO and tarea_resuelta <= UMBRAL_BAJO:
        return VeredictoNivel(nivel="nivel3_clasificacion", veredicto="aprobar", puntaje_riesgo=puntaje_final, detalles=detalles)

    # Zona gris: ni claramente seguro ni claramente malo -> Nivel 4
    return VeredictoNivel(nivel="nivel3_clasificacion", veredicto="ambiguo", puntaje_riesgo=puntaje_final, detalles=detalles)

