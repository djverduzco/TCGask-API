import pytest

from tests.fixtures.tcgdex_data import CARD_BASE1_4, SET_BASE1, SETS, SEARCH_CHARIZARD  # noqa: F401

TCGDEX = "https://tcgdex.test/v2"


@pytest.fixture
def tcgdex_url() -> str:
    return TCGDEX
