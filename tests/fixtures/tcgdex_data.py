"""Respuestas de ejemplo con la forma de TCGdex API v2 (valores ilustrativos)."""

CARD_BASE1_4 = {
    "category": "Pokemon",
    "id": "base1-4",
    "illustrator": "Mitsuhiro Arita",
    "image": "https://assets.tcgdex.net/en/base/base1/4",
    "localId": "4",
    "name": "Charizard",
    "rarity": "Rare",
    "set": {"cardCount": {"official": 102, "total": 102}, "id": "base1", "name": "Base Set"},
    "hp": 120,
    "types": ["Fire"],
    "attacks": [
        {
            "cost": ["Fire", "Fire", "Fire", "Fire"],
            "name": "Fire Spin",
            "effect": "Discard 2 Energy cards attached to Charizard.",
            "damage": 100,
        }
    ],
    "weaknesses": [{"type": "Water", "value": "×2"}],
    "resistances": [{"type": "Fighting", "value": "-30"}],
    "retreat": 3,
    "pricing": {
        "cardmarket": {
            "updated": "2026-12-14T00:00:00.000Z",
            "unit": "EUR",
            "avg": 350.5,
            "low": 200.0,
            "trend": 380.25,
            "avg1": 360.0,
            "avg7": 370.0,
            "avg30": 365.0,
            "avg-holo": 500.0,
            "trend-holo": 520.0,
        },
        "tcgplayer": {
            "updated": "2026-12-14T00:00:00.000Z",
            "unit": "USD",
            "holofoil": {
                "lowPrice": 300.0,
                "midPrice": 420.0,
                "highPrice": 900.0,
                "marketPrice": 410.5,
                "directLowPrice": None,
            },
        },
    },
}

SEARCH_CHARIZARD = [
    {"id": "base1-4", "localId": "4", "name": "Charizard", "image": "https://assets.tcgdex.net/en/base/base1/4"},
    {"id": "base4-4", "localId": "4", "name": "Charizard", "image": None},
    {"id": "sv03.5-006", "localId": "006", "name": "Charizard ex", "image": None},
]

SET_BASE1 = {
    "id": "base1",
    "name": "Base Set",
    "cardCount": {"official": 102, "total": 102},
    "serie": {"id": "base", "name": "Base"},
    "releaseDate": "1999-01-09",
    "logo": "https://assets.tcgdex.net/en/base/base1/logo",
    "cards": [
        {"id": "base1-1", "localId": "1", "name": "Alakazam"},
        {"id": "base1-2", "localId": "2", "name": "Blastoise"},
        {"id": "base1-4", "localId": "4", "name": "Charizard"},
    ],
}

SETS = [
    {"id": "base1", "name": "Base Set", "cardCount": {"total": 102, "official": 102}},
    {"id": "base2", "name": "Jungle", "cardCount": {"total": 64, "official": 64}},
    {"id": "base3", "name": "Fossil", "cardCount": {"total": 62, "official": 62}},
]
