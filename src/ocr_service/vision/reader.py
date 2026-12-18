"""Lectura de texto con Tesseract (español + inglés).

La confianza del OCR se calcula solo con las palabras que forman el nombre y el
número leídos, no con todo el texto de la región (que incluye 'Básico', 'PS',
ilustrador, etc.).
"""

import logging
import glob
import os
import re
import shutil
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from typing import Protocol

import numpy as np
import pytesseract
from PIL import Image

try:  # Tesseract en memoria (Linux/Docker). En Windows se usa el ejecutable con pytesseract.
    import tesserocr
except ImportError:  # pragma: no cover
    tesserocr = None

from tcgask_common.errors import ApiError

import cv2

from .detector import card_candidates, hp_region, name_regions, number_regions, preprocess_variants
from .species import snap, snap_name

logger = logging.getLogger("ocr")

# Cada llamada a Tesseract es un proceso aparte: se ejecutan varias en paralelo.
# Con OpenMP activo, varios Tesseract simultáneos compiten por los núcleos y se vuelven lentos.
os.environ.setdefault("OMP_THREAD_LIMIT", "1")
_POOL = ThreadPoolExecutor(max_workers=max(2, min(8, (os.cpu_count() or 2))))

NUMBER_RE = re.compile(r"\b([A-Z]{0,4}\d{1,3})\s*/\s*([A-Z]{0,4}\d{1,3})\b")
NOT_NAME = {"BASIC", "BÁSICO", "BASICO", "STAGE", "FASE", "ETAPA", "PS", "HP", "EVOLUCIONA", "EVOLVES", "FROM"}
NAME_TOKEN = re.compile(r"^[A-Za-zÁÉÍÓÚÜÑáéíóúüñ'.\-]{2,}$")
_STRIP = " .,:;|=_-—~*‘’“”'\"«»()[]{}!¡?¿"
MIN_WORD_CONF = 0.30  # Tesseract da confianzas bajas en fotos borrosas aunque lea bien
MIN_HP_VOTES = 2  # un renglón junto al nombre (2 votos) o dos lecturas de la esquina
PAGE_HIT_CONF = 0.6  # confianza mínima de una especie encontrada en la foto completa
NEXT_WORD_CONF = 0.6  # palabras después de la primera ('ex', 'V', 'Mime') necesitan más confianza


@dataclass
class Recognition:
    name: str | None
    number: str | None
    confidence: float  # 0..1, confianza del OCR en el nombre
    card_detected: bool
    number_confidence: float = 0.0
    hp: int | None = None  # puntos de vida (PS) leídos en la esquina superior derecha
    hp_confidence: float = 0.0


class CardReader(Protocol):
    def read(self, image: np.ndarray) -> Recognition: ...


def _tessdata_path() -> str | None:
    """Carpeta tessdata del sistema (la de los paquetes tesseract-ocr-spa/eng)."""
    if os.environ.get("TESSDATA_PREFIX"):
        return os.environ["TESSDATA_PREFIX"]
    for folder in glob.glob("/usr/share/tesseract-ocr/*/tessdata") + ["/usr/share/tessdata"]:
        if os.path.isfile(os.path.join(folder, "eng.traineddata")):
            return folder
    return None


_TESSDATA = _tessdata_path() if tesserocr is not None else None
_IN_MEMORY = _TESSDATA is not None  # sin tessdata del sistema se usa el ejecutable
_LOCAL = threading.local()


def _api(lang: str):
    """Motor de Tesseract en memoria, uno por hilo e idioma (tesserocr no es seguro entre
    hilos). Se crea una vez y se reutiliza: evita lanzar un proceso y cargar el modelo
    del idioma en cada lectura, que era ~80 % del tiempo del escaneo."""
    engines = getattr(_LOCAL, "engines", None)
    if engines is None:
        engines = _LOCAL.engines = {}
    if lang not in engines:
        engines[lang] = tesserocr.PyTessBaseAPI(path=_TESSDATA, lang=lang)
    return engines[lang]


def _tsv(image: np.ndarray, lang: str, psm: int) -> dict[str, list]:
    """Lo mismo que pytesseract.image_to_data(..., output_type=DICT)."""
    if not _IN_MEMORY:
        return pytesseract.image_to_data(
            image, lang=lang, config=f"--psm {psm}", output_type=pytesseract.Output.DICT
        )
    api = _api(lang)
    api.SetPageSegMode(psm)
    api.SetImage(Image.fromarray(image if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_BGR2RGB)))
    api.SetSourceResolution(70)  # igual que la línea de comandos con imágenes sin DPI
    rows = [line.split("\t") for line in api.GetTSVText(0).splitlines()]
    api.Clear()
    keys = ["level", "page_num", "block_num", "par_num", "line_num", "word_num", "left", "top", "width", "height", "conf", "text"]
    data: dict[str, list] = {key: [] for key in keys}
    for row in rows:
        if len(row) < len(keys):
            row = row + [""] * (len(keys) - len(row))
        for key, value in zip(keys, row):
            data[key].append(value)
    return data


def _words(image: np.ndarray, lang: str, psm: int) -> list[tuple[str, float]]:
    data = _tsv(image, lang, psm)
    return [
        (t.strip(), float(c) / 100)
        for t, c in zip(data["text"], data["conf"])
        if t.strip() and float(c) >= 0
    ]


def _boxes(image: np.ndarray, lang: str, psm: int) -> list[tuple[str, float, int, int, int, int]]:
    """Como _words, pero con la caja de cada palabra: (texto, confianza, alto, x, y, ancho).
    El nombre es el texto más grande y los PS están en su mismo renglón."""
    try:
        data = _tsv(image, lang, psm)
    except (pytesseract.TesseractError, RuntimeError) as exc:
        logger.warning("Tesseract falló en la lectura de página: %s", exc)
        return []
    return [
        (t.strip(), float(c) / 100, int(h), int(x), int(y), int(w))
        for t, c, h, x, y, w in zip(
            data["text"], data["conf"], data["height"], data["left"], data["top"], data["width"]
        )
        if t.strip() and float(c) >= 0
    ]


def page_hits(words: list[tuple]) -> list[tuple[str, float, float]]:
    """Especies encontradas en el texto de toda la foto: (especie, confianza, puntaje).

    El nombre de la carta es el texto más grande que corresponde a una especie, así que
    el puntaje es la altura de la palabra por su parecido con la especie. Se ignoran las
    especies mucho más pequeñas que la mayor (p. ej. 'Evoluciona de Rockruff').
    """
    hits: dict[str, tuple[float, float]] = {}
    for text, conf, height, *_ in words:
        species, ratio = snap(text.strip(_STRIP))
        if species is None:
            continue
        score = height * ratio**3  # un parecido exacto pesa mucho más que uno aproximado
        # Tesseract da poca confianza a letras grandes con reflejos aunque las lea bien;
        # el parecido con una especie real es evidencia por sí mismo.
        confidence = max(conf, PAGE_HIT_CONF * ratio)
        if species not in hits:
            hits[species] = (confidence, score)
        else:  # la misma especie leída en varias páginas suma
            hits[species] = (max(confidence, hits[species][0]), hits[species][1] + score)
    if not hits:
        return []
    top = max(score for _, score in hits.values())
    found = [(name, round(conf, 2), score) for name, (conf, score) in hits.items() if score >= 0.6 * top]
    return sorted(found, key=lambda hit: hit[2], reverse=True)


def pick_name(words: list[tuple[str, float]]) -> tuple[str | None, float]:
    """Toma las palabras que forman el nombre y su confianza promedio.

    El nombre empieza con mayúscula ('Pikachu', 'Mr. Mime', 'Charizard ex') y es una
    secuencia continua; se ignoran el ruido de los bordes y textos como 'Básico' o 'PS'.
    """
    kept: list[tuple[str, float]] = []
    for text, conf in words:
        token = text.strip(_STRIP)
        valid = (
            NAME_TOKEN.match(token)
            and token.upper() not in NOT_NAME
            and conf >= (MIN_WORD_CONF if not kept else NEXT_WORD_CONF)
            and (kept or token[0].isupper())
        )
        if not valid:
            if kept:
                break
            continue
        kept.append((token, conf))
    name = " ".join(t for t, _ in kept)
    if len(name) < 3:  # el nombre más corto es de 3 letras (Mew)
        return None, 0.0
    return name, sum(c for _, c in kept) / len(kept)


def choose_name(reads: list[tuple[str, float]]) -> tuple[str | None, float]:
    """Elige el nombre por votación entre todas las lecturas.

    Una lectura cortada ('Dial') cuenta como apoyo de la completa ('Dialga'). La
    confianza parte de la mejor lectura exacta y sube 0.1 de lo que le falta para
    1.0 por cada lectura adicional que la confirma.
    """
    if not reads:
        return None, 0.0
    best_name, best_score, best_conf = None, -1.0, 0.0
    for candidate in {n for n, _ in reads}:
        key = candidate.lower()
        support = [c for n, c in reads if key.startswith(n.lower())]
        score = sum(support)
        if score > best_score or (score == best_score and len(candidate) > len(best_name or "")):
            exact = max(c for n, c in reads if n.lower() == key)
            conf = exact + (1 - exact) * min(0.5, 0.1 * (len(support) - 1))
            best_name, best_score, best_conf = candidate, score, conf
    return best_name, round(min(best_conf, 0.99), 2)


def pick_number(words: list[tuple[str, float]]) -> tuple[str | None, float]:
    for i, (text, conf) in enumerate(words):
        # El número puede venir en una palabra ("025/165") o separado ("025", "/165").
        joined = text if i + 1 >= len(words) else f"{text}{words[i + 1][0]}"
        for candidate in (text, joined):
            match = NUMBER_RE.search(candidate.upper())
            if match:
                return f"{_clean_prefix(match.group(1))}/{_clean_prefix(match.group(2))}", conf
    return None, 0.0


# Prefijos reales de numeración (Trainer Gallery, Galarian Gallery, promos...). Otras
# letras pegadas al número son texto vecino: 'TEF ES 090/162' se lee 'ES090/162'.
NUMBER_PREFIXES = ("SWSH", "HGSS", "TG", "GG", "SV", "RC", "SM", "XY", "BW", "DP", "SH")


def _clean_prefix(part: str) -> str:
    letters = part.rstrip("0123456789")
    digits = part[len(letters) :]
    if not letters or not digits:
        return part
    known = next((p for p in NUMBER_PREFIXES if letters.endswith(p)), None)
    return f"{known}{digits}" if known else digits


# Letras que el OCR confunde con dígitos dentro de un número ('3A0' -> '340').
_DIGIT_FIX = str.maketrans({"A": "4", "O": "0", "o": "0", "D": "0", "l": "1", "I": "1", "|": "1"})


def _valid_hp(digits: str) -> bool:
    return not digits.startswith("0") and digits.endswith("0") and 30 <= int(digits) <= 400


def hp_values(text: str) -> list[int]:
    """PS posibles en un texto: múltiplos de 10 entre 30 y 400, del más al menos probable.

    El símbolo de tipo pegado al número se lee como un dígito más ('1409', '3402',
    '4220') y a veces el número se parte ('1 30'). Se prueba, en orden: los primeros
    3 dígitos, cualquier grupo de 3 dígitos y, al final, grupos de 2 dígitos.
    """
    tokens = [t.translate(_DIGIT_FIX) if any(c.isdigit() for c in t) else t for t in text.split()]
    runs: list[str] = []
    for token in tokens:
        digits = "".join(re.findall(r"\d+", token))
        if not digits:
            continue
        if runs and len(runs[-1]) == 1 and len(digits) <= 2:  # '1' '30' -> '130'
            runs[-1] += digits
        else:
            runs.append(digits)
    values: list[int] = []
    for digits in runs:
        if digits.startswith("0"):  # '060/165' es un número de colección, no PS
            continue
        options = [digits[:3]] + [digits[i : i + 3] for i in range(1, len(digits) - 2)]
        options += [digits[i : i + 2] for i in range(len(digits) - 1)]
        found = next((int(o) for o in options if len(o) >= 2 and _valid_hp(o)), None)
        if found:
            values.append(found)
    return values


def hp_rows(pages: list[list[tuple]], species: str) -> list[str]:
    """Texto a la derecha del nombre, en el mismo renglón ('Lycanroc  PS 120 (tipo)').

    Los PS van en el mismo renglón que el nombre y con letra de tamaño parecido, así
    que se ubican por posición aunque el contorno de la carta no se haya detectado.
    """
    rows = []
    for words in pages:
        names = [w for w in words if snap(w[0].strip(_STRIP))[0] == species]
        for _, _, height, left, top, width in names:
            center = top + height / 2
            right = [
                w for w in words
                if left + width < w[3] < left + width + 12 * height and abs(w[4] + w[2] / 2 - center) < 0.9 * height
            ]
            rows.append(" ".join(w[0] for w in sorted(right, key=lambda w: w[3])))
    return rows


def pick_hp(window_reads: list[list[tuple[str, float]]], rows: list[str] | None = None) -> tuple[int | None, float]:
    """PS por votación: cada renglón junto al nombre vale 2 votos y cada lectura de la
    esquina superior derecha, 1. Se necesitan 2 votos; si dos valores empatan,
    gana el de 3 dígitos. La confianza es min(1, votos / 3)."""
    votes: Counter[int] = Counter()
    for text in rows or []:
        found = hp_values(text)
        if found:
            votes[found[0]] += 2
    for words in window_reads:
        found = hp_values(" ".join(text for text, _ in words))
        if found:
            votes[found[0]] += 1
    if not votes:
        return None, 0.0
    hp, count = max(votes.items(), key=lambda item: (item[1], item[0] >= 100))
    if count < MIN_HP_VOTES:  # una sola lectura de la esquina no basta (p. ej. 190 por 110)
        return None, 0.0
    return hp, round(min(1.0, count / 3), 2)


def clean_name(raw: str) -> str | None:
    name, _ = pick_name([(w, 1.0) for w in raw.split()])
    return name


def parse_number(raw: str) -> str | None:
    match = NUMBER_RE.search(raw.upper())
    return f"{match.group(1)}/{match.group(2)}" if match else None


class TesseractReader:
    def __init__(self, lang: str = "spa+eng", tesseract_cmd: str | None = None) -> None:
        if tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
        self.lang = lang

    @staticmethod
    def available() -> bool:
        return _IN_MEMORY or bool(shutil.which(pytesseract.pytesseract.tesseract_cmd))

    def _name_jobs(self, card: np.ndarray, windows: int | None = None, variants: int = 2) -> list:
        regions = name_regions(card)[:windows]
        return [
            _POOL.submit(_words, v, self.lang, 7) for region in regions for v in preprocess_variants(region)[:variants]
        ]

    def _number_jobs(self, card: np.ndarray) -> list:
        # Zona inferior completa y la esquina inferior izquierda ampliada (donde va el
        # número en las cartas recientes: 'TEF ES 090/162').
        return [
            _POOL.submit(_words, v, "eng", psm)
            for region in number_regions(card)
            for v in preprocess_variants(region)[:2]
            for psm in (11, 6)
        ]

    def _hp_jobs(self, card: np.ndarray) -> list:
        region = hp_region(card)
        return [_POOL.submit(_words, v, "eng", psm) for v in preprocess_variants(region) for psm in (7, 6)]

    def _page_jobs(self, image: np.ndarray, card: np.ndarray) -> list:
        """Lectura de toda la foto (y de la carta enderezada) sin ventanas fijas.

        Sirve cuando el contorno de la carta no se detecta bien (mano, reflejos, fondo
        con bordes): el nombre se busca en todo el texto y se corrige con la lista de
        especies.
        """
        portrait = image if image.shape[0] >= image.shape[1] else cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        gray = cv2.cvtColor(portrait, cv2.COLOR_BGR2GRAY)
        # Gris normal y con contraste local (CLAHE): cada uno rescata fotos distintas.
        pages = [gray, clahe.apply(gray), cv2.cvtColor(card, cv2.COLOR_BGR2GRAY)]
        return [_POOL.submit(_boxes, page, self.lang, 11) for page in pages]

    def _best_name(self, jobs: list) -> tuple[str | None, float]:
        reads = []
        for job in jobs:
            words = job.result()
            name, conf = pick_name(words)
            logger.info("OCR nombre: palabras=%s -> %s (%.2f)", [(w, round(c, 2)) for w, c in words], name, conf)
            if name:
                reads.append((name, conf))
        return choose_name(reads)

    def _best_number(self, jobs: list) -> tuple[str | None, float]:
        best: tuple[str | None, float] = (None, 0.0)
        for job in jobs:
            number, conf = pick_number(job.result())
            if number and conf > best[1]:
                best = (number, conf)
        return best

    def read_candidates(self, image: np.ndarray) -> list[Recognition]:
        """Lecturas posibles ordenadas por confianza (puede haber más de una)."""
        if not self.available():
            raise ApiError(503, "service_unavailable", "El motor OCR (Tesseract) no está instalado.")
        start = time.perf_counter()
        candidates = card_candidates(image)
        # 1) Se elige la orientación cuyo nombre se lee mejor (la carta puede venir al revés,
        #    de lado o en la mano). Todas las lecturas rápidas se lanzan en paralelo.
        jobs = [(card, detected, self._name_jobs(card, windows=2, variants=1)) for card, detected in candidates]
        scored = []
        for i, (card, detected, card_jobs) in enumerate(jobs):
            score = max((pick_name(j.result())[1] for j in card_jobs), default=0.0)
            logger.info("OCR orientación %d (contorno=%s): %.2f", i, detected, score)
            scored.append((score, card, detected))
        scored.sort(key=lambda item: item[0], reverse=True)

        # 2) Lectura completa (nombre y número en paralelo) de las dos mejores, y lectura
        #    de toda la foto. Se devuelven las lecturas distintas: el catálogo decide.
        deep = [
            (detected, self._name_jobs(card), self._number_jobs(card), self._hp_jobs(card))
            for _, card, detected in scored[:2]
        ]
        page_jobs = self._page_jobs(image, scored[0][1])
        results: list[Recognition] = []
        window_hp_reads = [job.result() for _, _, _, hp_jobs in deep for job in hp_jobs]
        for detected, name_jobs, number_jobs, _ in deep:
            name, name_conf = self._best_name(name_jobs)
            if not name or any(r.name.lower() == name.lower() for r in results):
                continue
            number, number_conf = self._best_number(number_jobs)
            # El nombre identifica la carta; el número y los PS solo la desambiguan y se
            # verifican después contra el catálogo, por eso no entran en esta confianza.
            results.append(Recognition(name, number, round(name_conf, 2), detected, round(number_conf, 2)))

        pages = [job.result() for job in page_jobs]
        page_words = [word for page in pages for word in page]
        page_number, page_number_conf = pick_number([(w[0], w[1]) for w in page_words])
        results = with_species(results, page_hits(page_words), page_number, page_number_conf)
        # Los PS son de la foto: se leen una vez y valen para cualquier lectura del nombre.
        rows = hp_rows(pages, results[0].name.split()[0]) if results else []
        hp, hp_conf = pick_hp(window_hp_reads, rows)
        logger.info("OCR PS: renglón=%s -> %s (%.2f)", rows, hp, hp_conf)
        if hp:
            results = [replace(r, hp=hp, hp_confidence=hp_conf) for r in results]
        logger.info("OCR candidatos: %s (%.1f s)", results, time.perf_counter() - start)
        return results

    def read(self, image: np.ndarray) -> Recognition:
        candidates = self.read_candidates(image)
        return candidates[0] if candidates else Recognition(None, None, 0.0, False)


def with_species(
    results: list[Recognition], hits: list[tuple[str, float, float]], number: str | None, number_conf: float
) -> list[Recognition]:
    """Corrige los nombres con la lista de especies y agrega las encontradas en la foto.

    Si alguna lectura corresponde a un Pokémon, se descartan las que no (basura como
    'BA Sico'). Si ninguna corresponde (Entrenador, Energía), se dejan como estaban.
    """
    snapped: list[Recognition] = []
    for rec in results:
        species, ratio = snap_name(rec.name)
        if species:
            snapped.append(replace(rec, name=species, confidence=round(rec.confidence * ratio, 2)))
    for species, conf, _ in hits[:2]:
        if not any(r.name.split()[0].lower() == species.lower() for r in snapped):
            snapped.append(Recognition(species, None, conf, False))
    chosen = snapped or results
    unique: dict[str, Recognition] = {}
    for rec in chosen:
        if rec.number is None and number:  # número leído en la foto completa
            rec = replace(rec, number=number, number_confidence=round(number_conf, 2))
        key = rec.name.lower()
        if key not in unique or rec.confidence > unique[key].confidence:
            unique[key] = rec
    return sorted(unique.values(), key=lambda r: r.confidence, reverse=True)
