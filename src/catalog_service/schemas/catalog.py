from typing import Literal

from pydantic import BaseModel, ConfigDict

Lang = Literal["es", "en"]


class CardSummary(BaseModel):
    id: str
    name: str | None
    set_id: str
    set: str | None = None
    number: str | None
    image: str | None = None


class Attack(BaseModel):
    name: str | None
    cost: list[str] = []
    damage: str | None = None
    effect: str | None = None


class TypeValue(BaseModel):
    type: str | None
    value: str | None


class CardDetail(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "id": "base1-4",
                    "name": "Charizard",
                    "set_id": "base1",
                    "set": "Base Set",
                    "number": "4/102",
                    "category": "Pokemon",
                    "hp": 120,
                    "types": ["Fire"],
                    "rarity": "Rare",
                    "retreat_cost": 3,
                    "attacks": [{"name": "Fire Spin", "cost": ["Fire", "Fire", "Fire", "Fire"], "damage": "100", "effect": "Discard 2 Energy cards attached to Charizard."}],
                    "weakness": {"type": "Water", "value": "×2"},
                    "resistance": {"type": "Fighting", "value": "-30"},
                    "illustrator": "Mitsuhiro Arita",
                    "image": "https://assets.tcgdex.net/en/base/base1/4",
                    "stale": False,
                }
            ]
        }
    )

    id: str
    name: str | None
    set_id: str
    set: str | None
    number: str | None
    category: str | None = None
    hp: int | None = None
    types: list[str] = []
    rarity: str | None = None
    retreat_cost: int | None = None
    attacks: list[Attack] = []
    weakness: TypeValue | None = None
    resistance: TypeValue | None = None
    illustrator: str | None = None
    image: str | None = None
    stale: bool = False


class SetSummary(BaseModel):
    id: str
    name: str
    card_count: int | None = None
    official_count: int | None = None
    logo: str | None = None
    symbol: str | None = None


class SetDetail(SetSummary):
    serie: str | None = None
    release_date: str | None = None
    stale: bool = False
