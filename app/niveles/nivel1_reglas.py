"""
Nivel 1 — Validaciones rápidas (gratis, instantáneo).

Detecta con reglas simples (sin IA) los casos más obvios:
- Palabras clave de tareas/exámenes resueltos.
- Patrones de pregunta-respuesta típicos de un examen contestado.
- Formatos de archivo peligrosos.

Esto corre PRIMERO y siempre, porque es gratis. Si detecta un caso
claramente malo, el resto de niveles ni se ejecuta (ahorra costo/tiempo).
"""
import re
from app.schemas import VeredictoNivel

# Frases que casi siempre indican tarea/examen ya resuelto compartido tal cual
FRASES_RECHAZO_FUERTE = [
    r"aqu[ií]\s+est[aá]n?\s+las?\s+respuestas?",
    r"examen\s+(contestado|resuelto)",
    r"tarea\s+(contestada|resuelta|completa)\s+(del|de)\b",
    r"respuestas?\s+del\s+examen",
    r"soluci[oó]n\s+completa\s+del?\s+examen",
    r"copien?\s+(esto|las respuestas)",
]

# Palabras clave sueltas: no rechazan solas, pero elevan sospecha para
# que Nivel 3 (clasificación) les preste más atención.
PALABRAS_SOSPECHOSAS = [
    "respuesta", "respuestas", "solución", "solucion", "resuelto", "resuelta",
    "examen", "contestado", "contestada", "copia", "copiar",
]

# Un examen/cuestionario contestado suele tener muchas líneas con este patrón
PATRON_PREGUNTA_RESPUESTA = re.compile(
    r"(pregunta|p\.?\s*\d+)[:\-].{0,80}(respuesta|r\.?\s*\d*)[:\-]",
    re.IGNORECASE,
)

EXTENSIONES_PROHIBIDAS = {"exe", "zip", "rar", "7z", "bat", "sh", "apk", "msi", "jar"}
TAMANO_MAXIMO_MB = 25


def evaluar_texto(texto: str) -> tuple[bool, list[str], int]:
    """
    Analiza un texto (título + descripción, o texto extraído por OCR).
    Devuelve: (rechazar_fuerte, coincidencias, puntaje_sospecha 0-100)
    """
    if not texto:
        return False, [], 0

    texto_normalizado = texto.lower().strip()
    coincidencias: list[str] = []

    for patron in FRASES_RECHAZO_FUERTE:
        if re.search(patron, texto_normalizado, re.IGNORECASE):
            coincidencias.append(f"frase_fuerte:{patron}")

    if coincidencias:
        return True, coincidencias, 100

    ocurrencias_pregunta_respuesta = len(PATRON_PREGUNTA_RESPUESTA.findall(texto_normalizado))
    if ocurrencias_pregunta_respuesta >= 3:
        coincidencias.append(f"patron_pregunta_respuesta:{ocurrencias_pregunta_respuesta}")
        return True, coincidencias, 100

    palabras_encontradas = [p for p in PALABRAS_SOSPECHOSAS if p in texto_normalizado]
    if palabras_encontradas:
        coincidencias.extend(f"palabra:{p}" for p in palabras_encontradas)

    # Puntaje de sospecha proporcional a cuántas palabras clave aparecen,
    # tope en 60 (nunca rechaza solo, pero sí escala prioridad para Nivel 3).
    puntaje = min(len(palabras_encontradas) * 15, 60)
    return False, coincidencias, puntaje


def validar_formato(nombre_archivo: str, tamano_bytes: int) -> tuple[bool, str | None]:
    """Valida extensión y tamaño. Devuelve (es_valido, motivo_si_invalido)."""
    extension = nombre_archivo.rsplit(".", 1)[-1].lower() if "." in nombre_archivo else ""

    if extension in EXTENSIONES_PROHIBIDAS:
        return False, f"Formato de archivo no permitido: .{extension}"

    tamano_mb = tamano_bytes / (1024 * 1024)
    if tamano_mb > TAMANO_MAXIMO_MB:
        return False, f"El archivo excede el tamaño máximo permitido ({TAMANO_MAXIMO_MB} MB)"

    return True, None


def ejecutar(titulo: str, descripcion: str, nombre_archivo: str, tamano_bytes: int) -> VeredictoNivel:
    formato_valido, motivo_formato = validar_formato(nombre_archivo, tamano_bytes)
    if not formato_valido:
        return VeredictoNivel(
            nivel="nivel1_reglas",
            veredicto="rechazar",
            puntaje_riesgo=100,
            detalles={"motivo": motivo_formato},
        )

    texto_completo = f"{titulo} {descripcion or ''}"
    rechazo_fuerte, coincidencias, puntaje = evaluar_texto(texto_completo)

    if rechazo_fuerte:
        return VeredictoNivel(
            nivel="nivel1_reglas",
            veredicto="rechazar",
            puntaje_riesgo=100,
            detalles={"coincidencias": coincidencias},
        )

    return VeredictoNivel(
        nivel="nivel1_reglas",
        veredicto="continuar",
        puntaje_riesgo=puntaje,
        detalles={"coincidencias": coincidencias} if coincidencias else {},
    )