"""Persistencia de cartas consultadas (best-effort, no bloquea la respuesta)."""

from tcgask_common.card_repository import save_card_best_effort

__all__ = ["save_card_best_effort"]
