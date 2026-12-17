"""Corrección del nombre leído con la lista de especies Pokémon.

El OCR suele leer el nombre casi bien ('lllumise', 'Lycanro', 'Torterra(s'). Si la
lectura se parece lo suficiente a una especie real, se corrige a esa especie. Esto
también descarta basura ('BA Sico', 'LEE') que no se parece a ningún Pokémon.

Las cartas de Entrenador y Energía no tienen especie: para ellas se conserva la
lectura original.
"""

import difflib
import unicodedata
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data" / "pokemon_names.txt"

MIN_RATIO = 0.80  # parecido mínimo (0..1) para corregir una lectura a una especie
SHORT_RATIO = 0.86  # palabras de menos de 7 letras

# Palabras comunes en el texto de las cartas que se parecen a una especie
# ('durante' ~ Durant, 'Marcha' ~ Machamp). Nunca son el nombre de la carta.
COMMON_WORDS = {
    "durante", "marcha", "martillo", "uno", "una", "lugar", "primer", "vapor", "combate",
    "hora", "non", "poner", "selva", "cuando", "para", "pas", "pila", "manera", "cada", "dano", "danos", "puntos", "carta", "cartas",
    "energia", "banca", "rival", "turno", "puede", "puedes", "moneda", "monedas", "cara",
    "este", "esta", "todas", "todos", "hasta", "baraja", "mano", "premio", "activo",
    "evoluciona", "evolves", "basico", "basic", "fase", "stage", "pokemon", "ilus", "illus",
    "resistencia", "debilidad", "retirada", "weakness", "resistance", "retreat", "damage",
    "during", "your", "turn", "attack", "opponent", "active", "bench", "energy", "card",
}


def normalize(text: str) -> str:
    """Minúsculas, sin acentos ni signos: 'Flabébé' -> 'flabebe'."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in decomposed if c.isalnum())


@lru_cache(maxsize=1)
def _index() -> dict[str, str]:
    lines = DATA.read_text(encoding="utf-8").splitlines()
    return {normalize(n): n for n in lines if n and not n.startswith("#")}


def snap(word: str) -> tuple[str | None, float]:
    """Especie más parecida a la palabra leída y su parecido (0..1)."""
    key = normalize(word)
    if len(key) < 3 or key in COMMON_WORDS:
        return None, 0.0
    index = _index()
    if key in index:
        return index[key], 1.0
    # Ruido pegado al final ('Torterra(s', 'Volcanion<'): se prueba también sin la cola.
    # Las palabras cortas se parecen fácilmente a alguna especie ('nicky' ~ Nickit):
    # se les pide más parecido.
    cutoff = MIN_RATIO if len(key) >= 7 else SHORT_RATIO
    tails = (key, key[:-1], key[:-2]) if len(key) >= 7 else (key,)
    best: tuple[str | None, float] = (None, 0.0)
    for candidate in tails:
        for match in difflib.get_close_matches(candidate, index.keys(), n=1, cutoff=cutoff):
            ratio = difflib.SequenceMatcher(None, candidate, match).ratio()
            if ratio > best[1]:
                best = (index[match], ratio)
    return best


def snap_name(name: str) -> tuple[str | None, float]:
    """Corrige un nombre de una o más palabras ('Mr. Mime', 'Torterra ex').

    Se prueba la primera palabra y las dos primeras juntas; si alguna es una especie
    se devuelve la especie (más 'ex' si la carta lo trae).
    """
    words = name.split()
    if not words:
        return None, 0.0
    options = [snap(words[0])]
    if len(words) > 1:
        two_words, ratio = snap(f"{words[0]} {words[1]}")
        if two_words and " " in two_words:
            options.append((two_words, ratio))
    species, ratio = max(options, key=lambda option: option[1])
    if species is None:
        return None, 0.0
    if any(normalize(w) == "ex" for w in words[1:3]):
        species = f"{species} ex"
    return species, ratio
