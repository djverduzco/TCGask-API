import io

import cv2
import httpx
import numpy as np
import pytest
import respx
from fastapi.testclient import TestClient

from ocr_service.config import Settings
from ocr_service.main import create_app
from ocr_service.vision.detector import CARD_H, CARD_W, extract_card
from ocr_service.vision.image_io import detect_format
from ocr_service.services.scan import final_confidence, local_number
from ocr_service.vision.reader import Recognition, choose_name, clean_name, parse_number, pick_name

CAT = "http://catalog.test"
PRI = "http://prices.test"


class FakeReader:
    def __init__(self, rec: Recognition) -> None:
        self.rec = rec

    def read(self, image):
        return self.rec


def png_bytes(w=300, h=420) -> bytes:
    img = np.full((h, w, 3), 255, dtype=np.uint8)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def make_client(rec: Recognition):
    settings = Settings(catalog_url=CAT, prices_url=PRI)
    return TestClient(create_app(settings, reader=FakeReader(rec)))


GOOD = Recognition(name="Charizard", number="4/102", confidence=0.93, card_detected=True)


def post(client, data: bytes, filename="carta.png"):
    return client.post(
        "/api/v1/cards/scan",
        files={"image": (filename, io.BytesIO(data), "image/png")},
        headers={"X-Cliente-ID": "cli_test"},
    )


def test_detect_format():
    assert detect_format(png_bytes()) == "png"
    assert detect_format(b"\xff\xd8\xff\xe0rest") == "jpeg"
    assert detect_format(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == "webp"
    assert detect_format(b"GIF89a") is None


def test_parse_helpers():
    assert parse_number("Illus. Arita 4/102 ★") == "4/102"
    assert parse_number("nada") is None
    assert clean_name("Charizard 120 PS") == "Charizard"


def test_pick_name_ignores_noise():
    assert pick_name([("ee", 0.47), ("Dialga", 0.92), ("ke", 0.35)]) == ("Dialga", 0.92)
    assert pick_name([("BÁSICO", 0.9), ("‘Pikachu", 0.8)]) == ("Pikachu", 0.8)
    name, _ = pick_name([("Charizard", 0.9), ("ex", 0.85), ("PS", 0.9)])
    assert name == "Charizard ex"


def test_confidence_formula():
    assert local_number("095/132") == "95"
    assert final_confidence(0.92, True) == 0.99
    assert final_confidence(0.44, False, name_exact=True) == 0.86  # foto borrosa, nombre exacto
    assert final_confidence(0.40, False) == 0.64  # lectura parcial y dudosa: no pasa 0.70
    assert final_confidence(0.86, False) == 0.92


def test_choose_name_votes_and_merges_truncated_reads():
    reads = [("Dialga", 0.48), ("Dialga", 0.63), ("Dial", 0.86), ("Dialga", 0.52), ("Dial", 0.62)]
    name, conf = choose_name(reads)
    assert name == "Dialga"
    assert conf > 0.63


def test_extract_card_finds_contour():
    canvas = np.zeros((1000, 800, 3), dtype=np.uint8)
    cv2.rectangle(canvas, (150, 100), (650, 800), (255, 255, 255), thickness=-1)
    card, detected = extract_card(canvas)
    assert detected is True
    assert card.shape[:2] == (CARD_H, CARD_W)


def test_rejects_non_image():
    with make_client(GOOD) as c:
        resp = post(c, b"GIF89a esto no es una imagen permitida", "x.gif")
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "invalid_image"


def test_rejects_large_image():
    big = b"\x89PNG\r\n\x1a\n" + b"0" * (5 * 1024 * 1024 + 10)
    with make_client(GOOD) as c:
        resp = post(c, big)
    assert resp.status_code == 413
    assert resp.json()["error"]["code"] == "image_too_large"


def test_low_confidence_is_422():
    low = Recognition(name="Chari", number=None, confidence=0.20, card_detected=False)
    with make_client(low) as c:
        resp = post(c, png_bytes())
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "low_confidence"


@respx.mock
def test_successful_scan_returns_card_and_prices():
    respx.get(f"{CAT}/api/v1/cards").mock(
        return_value=httpx.Response(200, json={"page": 1, "limit": 10, "total": 1, "results": [{"id": "base1-4"}]})
    )
    respx.get(f"{CAT}/api/v1/cards/base1-4").mock(
        return_value=httpx.Response(200, json={"id": "base1-4", "name": "Charizard", "number": "4/102"})
    )
    respx.get(f"{PRI}/api/v1/cards/base1-4/prices").mock(
        return_value=httpx.Response(200, json={"card_id": "base1-4", "stale": False, "markets": [{"market": "tcgplayer"}]})
    )
    with make_client(GOOD) as c:
        resp = post(c, png_bytes())
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["card"]["id"] == "base1-4"
    assert body["prices"]["markets"][0]["market"] == "tcgplayer"
    # 1 - (1 - 0.93) x (1 - 0.90): OCR y número verificado en el catálogo
    assert body["recognition"]["confidence"] == 0.99
    assert body["recognition"]["number_verified"] is True


@respx.mock
def test_scan_card_not_found():
    respx.get(f"{CAT}/api/v1/cards").mock(
        return_value=httpx.Response(200, json={"page": 1, "limit": 10, "total": 0, "results": []})
    )
    with make_client(GOOD) as c:
        resp = post(c, png_bytes())
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "card_not_found"


@respx.mock
def test_scan_without_prices_returns_null_and_notice():
    respx.get(f"{CAT}/api/v1/cards").mock(
        return_value=httpx.Response(200, json={"results": [{"id": "base1-4"}]})
    )
    respx.get(f"{CAT}/api/v1/cards/base1-4").mock(return_value=httpx.Response(200, json={"id": "base1-4"}))
    respx.get(f"{PRI}/api/v1/cards/base1-4/prices").mock(return_value=httpx.Response(503))
    with make_client(GOOD) as c:
        body = post(c, png_bytes()).json()
    assert body.get("prices") is None
    assert body["notice"]


@pytest.mark.skipif(not __import__("shutil").which("tesseract"), reason="Tesseract no está instalado")
def test_real_tesseract_runs():
    from ocr_service.vision.reader import TesseractReader

    img = np.full((880, 630, 3), 255, dtype=np.uint8)
    cv2.putText(img, "Pikachu", (40, 65), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (0, 0, 0), 3)
    rec = TesseractReader("eng").read(img)
    assert rec.name and "Pikachu" in rec.name


@respx.mock
def test_scan_catalog_failure_is_502_not_404():
    respx.get(f"{CAT}/api/v1/cards").mock(
        return_value=httpx.Response(502, json={"error": {"code": "upstream_error", "message": "x"}})
    )
    with make_client(GOOD) as c:
        resp = post(c, png_bytes())
    assert resp.status_code == 502


@respx.mock
def test_name_only_match_with_weak_ocr_is_422():
    weak = Recognition(name="Dial", number="095/132", confidence=0.40, card_detected=True)
    respx.get(f"{CAT}/api/v1/cards", params={"number": "095/132"}).mock(
        return_value=httpx.Response(200, json={"results": []})
    )
    respx.get(f"{CAT}/api/v1/cards").mock(
        return_value=httpx.Response(200, json={"results": [{"id": "x-1", "number": "7"}]})
    )
    respx.get(f"{CAT}/api/v1/cards/x-1").mock(return_value=httpx.Response(200, json={"id": "x-1"}))
    with make_client(weak) as c:
        resp = post(c, png_bytes())
    assert resp.status_code == 422  # 1 - 0.60 x 0.60 = 0.64 < 0.70 (nombre parcial, número distinto)


@pytest.mark.skipif(not __import__("shutil").which("tesseract"), reason="Tesseract no está instalado")
@pytest.mark.parametrize(
    "photo",
    [
        "dialga_foto.jpg",  # carta clara sobre fondo claro
        "dialga_brillo.jpg",  # reflejo fuerte y ligera inclinación
        "dialga_reves.jpg",  # carta al revés y en perspectiva
        "dialga_lado.jpg",  # carta de lado (horizontal) y en perspectiva
        "dialga_mano.jpg",  # carta en la mano: el dedo tapa la esquina inferior
    ],
)
def test_real_photos_dialga(photo):
    """Fotos reales tomadas con celular."""
    from pathlib import Path

    from ocr_service.vision.reader import TesseractReader

    img = cv2.imread(str(Path(__file__).parent / "fixtures" / photo))
    candidates = TesseractReader("spa+eng").read_candidates(img)
    # Puede haber varias lecturas; el servicio prueba cada una contra el catálogo.
    rec = next((r for r in candidates if r.name.startswith("Dial")), None)
    assert rec is not None, candidates
    # El nombre puede salir de la carta enderezada o de la lectura de toda la foto
    # (con Tesseract 5.5, 'dialga_lado' se lee mejor en la foto completa).
    # Aun sin verificar el número, con el nombre exacto debe pasar el umbral de 0.70.
    assert final_confidence(rec.confidence, False, name_exact=rec.name == "Dialga") >= 0.70


@pytest.mark.skipif(not __import__("shutil").which("tesseract"), reason="Tesseract no está instalado")
@pytest.mark.parametrize(
    ("photo", "species"),
    [
        ("lycanroc_mano.jpg", "Lycanroc"),  # el contorno detectado deja fuera el nombre
        ("torterra_ex_mano.jpg", "Torterra"),  # holográfica, el nombre se lee 'Torterra(s'
        ("illumise_mano.jpg", "Illumise"),  # se lee 'lllumise'
        ("abra_mano.jpg", "Abra"),  # nombre corto; la ventana fija leía 'RE El'
    ],
)
def test_real_photos_in_hand_use_species_list(photo, species):
    """Fotos reales de cartas en la mano: el nombre se corrige con la lista de especies."""
    from pathlib import Path

    from ocr_service.vision.reader import TesseractReader

    img = cv2.imread(str(Path(__file__).parent / "fixtures" / photo))
    candidates = TesseractReader("spa+eng").read_candidates(img)
    assert candidates and candidates[0].name == species, candidates
    assert candidates[0].confidence >= 0.35


def test_snap_corrects_ocr_noise_to_species():
    from ocr_service.vision.species import snap, snap_name

    assert snap("lllumise")[0] == "Illumise"
    assert snap("Torterra(s")[0] == "Torterra"
    assert snap("Lycanro")[0] == "Lycanroc"
    assert snap("BA")[0] is None
    assert snap("durante")[0] is None  # palabra común, no 'Durant'
    assert snap("nicky")[0] is None  # palabra corta: necesita más parecido
    assert snap_name("Charizard ex") == ("Charizard ex", 1.0)
    assert snap_name("Mr. Mime")[0] == "Mr. Mime"


def test_with_species_drops_garbage_and_keeps_trainers():
    from ocr_service.vision.reader import with_species

    garbage = Recognition("BA Sico", None, 0.88, True)
    page = [("Volcanion", 0.6, 100.0)]
    result = with_species([garbage], page, "031/159", 0.3)
    assert [(r.name, r.number) for r in result] == [("Volcanion", "031/159")]
    # Una carta de Entrenador no es una especie: se conserva la lectura original.
    trainer = Recognition("Profesora", None, 0.9, True)
    assert with_species([trainer], [], None, 0.0)[0].name == "Profesora"


def test_pick_number_drops_neighbour_letters_but_keeps_real_prefixes():
    from ocr_service.vision.reader import pick_number

    assert pick_number([("ES090/162", 0.8)])[0] == "090/162"
    assert pick_number([("TG05/TG30", 0.8)])[0] == "TG05/TG30"


def test_hp_values_ignore_type_symbol_read_as_digit():
    from ocr_service.vision.reader import hp_values, pick_hp

    assert hp_values("PS 1409") == [140]  # símbolo de tipo leído como '9'
    assert hp_values("“340 2") == [340]
    assert hp_values("4220") == [220]  # basura antes del número
    assert hp_values("3A0") == [340]  # 'A' confundida con '4'
    assert hp_values("Fs 1 30 Y") == [130]  # número partido
    assert hp_values(".908") == [90]
    assert hp_values("060") == []  # no empieza con cero
    # Un renglón junto al nombre vale 2 votos; una lectura de la esquina, 1.
    assert pick_hp([[("120", 0.9)]]) == (None, 0.0)  # una sola lectura de la esquina no basta
    assert pick_hp([[("120", 0.9)], [("1209", 0.6)]]) == (120, 0.67)
    assert pick_hp([[("60", 0.9)]], rows=["» 120 $8"]) == (120, 0.67)
    assert pick_hp([[("340", 0.9)], [("A340", 0.8)], [("43409", 0.5)]]) == (340, 1.0)
    assert pick_hp([], rows=[]) == (None, 0.0)


def test_hp_rows_reads_text_right_of_the_name():
    from ocr_service.vision.reader import hp_rows

    # (texto, confianza, alto, x, y, ancho)
    page = [
        ("Lycanroc", 0.9, 80, 100, 300, 400),
        ("»", 0.3, 40, 700, 320, 20),
        ("120", 0.8, 70, 760, 305, 150),
        ("Turbofilo", 0.9, 40, 300, 1100, 300),  # otro renglón
    ]
    assert hp_rows([page], "Lycanroc") == ["» 120"]


def test_set_total_from_number():
    from ocr_service.services.scan import set_total

    assert set_total("4/167") == 167
    assert set_total("090/162") == 162
    assert set_total("117") is None
    assert set_total(None) is None


@respx.mock
def test_scan_uses_set_total_when_local_number_is_unreadable():
    """'4/167' no coincide con '024', pero el total 167 identifica la expansión."""
    rec = Recognition(name="Ogerpon", number="4/167", confidence=0.9, card_detected=True)

    def search(request):
        if request.url.params.get("number"):
            return httpx.Response(200, json={"results": []})
        return httpx.Response(
            200,
            json={"results": [
                {"id": "sv06.5-013", "set_id": "sv06.5", "number": "013", "name": "Ogerpon ex"},
                {"id": "sv06-024", "set_id": "sv06", "number": "024", "name": "Ogerpon Máscara Turquesa"},
            ]},
        )

    respx.get(f"{CAT}/api/v1/cards").mock(side_effect=search)
    respx.get(f"{CAT}/api/v1/sets/sv06.5").mock(return_value=httpx.Response(200, json={"id": "sv06.5", "official_count": 64}))
    respx.get(f"{CAT}/api/v1/sets/sv06").mock(return_value=httpx.Response(200, json={"id": "sv06", "official_count": 167}))
    respx.get(f"{CAT}/api/v1/cards/sv06-024").mock(
        return_value=httpx.Response(200, json={"id": "sv06-024", "name": "Ogerpon Máscara Turquesa"})
    )
    respx.get(f"{PRI}/api/v1/cards/sv06-024/prices").mock(return_value=httpx.Response(200, json={"markets": []}))
    with make_client(rec) as c:
        body = post(c, png_bytes()).json()
    assert body["card"]["id"] == "sv06-024"


@respx.mock
def test_scan_ignores_cards_that_only_contain_the_text():
    """'era' (ruido) no debe identificar 'Gerania': la palabra leída tiene que estar completa."""
    rec = Recognition(name="era", number="2/162", confidence=0.9, card_detected=True)
    respx.get(f"{CAT}/api/v1/cards").mock(
        return_value=httpx.Response(200, json={"results": [{"id": "xy8-148", "set_id": "xy8", "number": "148", "name": "Gerania"}]})
    )
    with make_client(rec) as c:
        resp = post(c, png_bytes())
    assert resp.status_code == 404


def test_card_back_is_detected_by_color():
    from ocr_service.vision.back import looks_like_back

    back = np.full((880, 630, 3), (200, 90, 30), np.uint8)  # azul (BGR)
    cv2.rectangle(back, (100, 100), (530, 220), (0, 210, 250), -1)  # logotipo amarillo
    assert looks_like_back(back)
    front = np.full((880, 630, 3), (80, 200, 120), np.uint8)  # verde (tipo Planta)
    assert not looks_like_back(front)


def test_scan_rejects_card_back_with_clear_message():
    class BackReader:
        def read_candidates(self, image):
            return [Recognition(name="ADA", number=None, confidence=0.62, card_detected=True)]

    back = np.full((880, 630, 3), (200, 90, 30), np.uint8)
    cv2.rectangle(back, (100, 100), (530, 220), (0, 210, 250), -1)
    ok, buf = cv2.imencode(".png", back)
    settings = Settings(catalog_url=CAT, prices_url=PRI)
    with TestClient(create_app(settings, reader=BackReader())) as c:
        resp = post(c, buf.tobytes())
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "card_back"


@respx.mock
def test_scan_uses_hp_to_choose_card_version_without_number():
    """Sin número, 'Torterra' con 340 PS debe ser la Torterra ex, no otra Torterra."""
    rec = Recognition(name="Torterra", number=None, confidence=0.6, card_detected=True, hp=340, hp_confidence=1.0)

    def search(request):
        if request.url.params.get("hp") == "340":
            return httpx.Response(200, json={"results": [{"id": "sv05-012", "number": "012"}]})
        return httpx.Response(200, json={"results": [{"id": "dp1-17", "number": "17"}]})

    respx.get(f"{CAT}/api/v1/cards").mock(side_effect=search)
    respx.get(f"{CAT}/api/v1/cards/sv05-012").mock(
        return_value=httpx.Response(200, json={"id": "sv05-012", "name": "Torterra ex", "hp": 340})
    )
    respx.get(f"{PRI}/api/v1/cards/sv05-012/prices").mock(return_value=httpx.Response(200, json={"markets": []}))
    with make_client(rec) as c:
        body = post(c, png_bytes()).json()
    assert body["card"]["id"] == "sv05-012"
    assert body["recognition"]["hp_verified"] is True
    assert body["recognition"]["detected_hp"] == 340
    # Nombre parcial ('Torterra' vs 'Torterra ex') + PS: 1 - 0.4 x 0.4 = 0.84
    assert body["recognition"]["confidence"] == 0.84


@respx.mock
def test_scan_falls_back_to_name_when_hp_matches_nothing():
    rec = Recognition(name="Dialga", number=None, confidence=0.8, card_detected=True, hp=350, hp_confidence=0.67)

    def search(request):
        if request.url.params.get("hp"):
            return httpx.Response(200, json={"results": []})
        return httpx.Response(200, json={"results": [{"id": "dp1-1", "number": "1"}]})

    respx.get(f"{CAT}/api/v1/cards").mock(side_effect=search)
    respx.get(f"{CAT}/api/v1/cards/dp1-1").mock(return_value=httpx.Response(200, json={"id": "dp1-1", "name": "Dialga", "hp": 90}))
    respx.get(f"{PRI}/api/v1/cards/dp1-1/prices").mock(return_value=httpx.Response(200, json={"markets": []}))
    with make_client(rec) as c:
        body = post(c, png_bytes()).json()
    assert body["card"]["id"] == "dp1-1"
    assert body["recognition"]["hp_verified"] is False


def test_final_confidence_with_hp():
    assert final_confidence(0.6, False, name_exact=True, hp_verified=True) == 0.94
    assert final_confidence(0.6, False, name_exact=False, hp_verified=True) == 0.84
    assert final_confidence(0.6, False, name_exact=False, hp_verified=False) == 0.76


@respx.mock
def test_scan_drops_trailing_noise_word_when_searching():
    noisy = Recognition(name="Dialga Fo", number=None, confidence=0.80, card_detected=True)
    respx.get(f"{CAT}/api/v1/cards", params={"name": "Dialga Fo"}).mock(
        return_value=httpx.Response(200, json={"results": []})
    )
    respx.get(f"{CAT}/api/v1/cards", params={"name": "Dialga"}).mock(
        return_value=httpx.Response(200, json={"results": [{"id": "me01-095", "number": "095"}]})
    )
    respx.get(f"{CAT}/api/v1/cards/me01-095").mock(
        return_value=httpx.Response(200, json={"id": "me01-095", "name": "Dialga"})
    )
    respx.get(f"{PRI}/api/v1/cards/me01-095/prices").mock(return_value=httpx.Response(200, json={"markets": []}))
    with make_client(noisy) as c:
        resp = post(c, png_bytes())
    assert resp.status_code == 200, resp.text
    assert resp.json()["card"]["id"] == "me01-095"


@respx.mock
def test_number_match_in_english_beats_name_only_match_in_spanish():
    rec = Recognition(name="Dialga", number="095/132", confidence=0.8, card_detected=True)
    search = respx.get(f"{CAT}/api/v1/cards")
    search.side_effect = lambda request: httpx.Response(
        200,
        json={"results": [{"id": "me01-095", "number": "095"}]}
        if request.url.params.get("lang") == "en" and request.url.params.get("number")
        else {"results": [{"id": "dp1-1", "number": "1"}]} if not request.url.params.get("number") else {"results": []},
    )
    respx.get(f"{CAT}/api/v1/cards/me01-095").mock(return_value=httpx.Response(200, json={"id": "me01-095", "name": "Dialga"}))
    respx.get(f"{PRI}/api/v1/cards/me01-095/prices").mock(return_value=httpx.Response(200, json={"markets": []}))
    with make_client(rec) as c:
        body = post(c, png_bytes()).json()
    assert body["card"]["id"] == "me01-095"
    assert body["recognition"]["number_verified"] is True


@respx.mock
def test_scan_tries_next_reading_when_first_is_not_in_catalog():
    class TwoReadings:
        def read_candidates(self, image):
            return [
                Recognition(name="PELA", number=None, confidence=0.9, card_detected=True),
                Recognition(name="Dialga", number=None, confidence=0.6, card_detected=True),
            ]

    def search(request):
        if request.url.params["name"] == "Dialga":
            return httpx.Response(200, json={"results": [{"id": "me01-095", "number": "095"}]})
        return httpx.Response(200, json={"results": []})

    respx.get(f"{CAT}/api/v1/cards").mock(side_effect=search)
    respx.get(f"{CAT}/api/v1/cards/me01-095").mock(return_value=httpx.Response(200, json={"id": "me01-095", "name": "Dialga"}))
    respx.get(f"{PRI}/api/v1/cards/me01-095/prices").mock(return_value=httpx.Response(200, json={"markets": []}))
    settings = Settings(catalog_url=CAT, prices_url=PRI)
    with TestClient(create_app(settings, reader=TwoReadings())) as c:
        resp = post(c, png_bytes())
    assert resp.status_code == 200, resp.text
    assert resp.json()["recognition"]["detected_name"] == "Dialga"
