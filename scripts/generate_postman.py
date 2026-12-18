"""Genera la colección y el entorno de Postman en postman/. Uso: python scripts/generate_postman.py"""
import json, uuid

def tests(*lines):
    return [{"listen": "test", "script": {"type": "text/javascript", "exec": list(lines)}}]

ERR_SHAPE = [
    "pm.test('Error con formato estándar', () => {",
    "  const b = pm.response.json();",
    "  pm.expect(b).to.have.property('error');",
    "  pm.expect(b.error).to.have.all.keys('code', 'message');",
    "});",
]

def status(code):
    return [f"pm.test('Código {code}', () => pm.response.to.have.status({code}));"]

def code_is(c):
    return [f"pm.test('code = {c}', () => pm.expect(pm.response.json().error.code).to.eql('{c}'));"]

def req(name, method, path, query=None, auth=True, body=None, test=None, desc="", headers=None, formdata=None):
    url_raw = "{{baseUrl}}" + path
    q = [{"key": k, "value": v} for k, v in (query or [])]
    if q:
        url_raw += "?" + "&".join(f"{x['key']}={x['value']}" for x in q)
    h = []
    if auth:
        h.append({"key": "X-API-Key", "value": "{{apiKey}}"})
    h += headers or []
    r = {"method": method, "header": h, "url": {"raw": url_raw, "host": ["{{baseUrl}}"],
         "path": [p for p in path.strip("/").split("/")], "query": q}, "description": desc}
    if body is not None:
        r["header"].append({"key": "Content-Type", "value": "application/json"})
        r["body"] = {"mode": "raw", "raw": json.dumps(body, ensure_ascii=False, indent=2),
                     "options": {"raw": {"language": "json"}}}
    if formdata is not None:
        r["body"] = {"mode": "formdata", "formdata": formdata}
    return {"name": name, "event": tests(*(test or [])), "request": r}

RL = [
    "pm.test('Trae X-Request-ID', () => pm.response.to.have.header('X-Request-ID'));",
    "pm.test('Trae encabezados de límite', () => pm.response.to.have.header('X-RateLimit-Remaining'));",
]
PAGE = [
    "pm.test('Respuesta paginada', () => {",
    "  const b = pm.response.json();",
    "  pm.expect(b).to.include.keys('page', 'limit', 'total', 'results');",
    "  pm.expect(b.results).to.be.an('array');",
    "  pm.expect(b.results.length).to.be.at.most(b.limit);",
    "});",
]

folders = [
 ("1. Estado", [
   req("Health", "GET", "/health", auth=False,
       desc="Estado del gateway y de cada microservicio. No requiere llave.",
       test=status(200) + [
         "pm.test('Incluye servicios', () => pm.expect(pm.response.json().services).to.include.keys('auth','catalog','prices','ocr'));",
         "pm.test('Gateway responde en menos de 500 ms', () => pm.expect(pm.response.responseTime).to.be.below(500));"]),
 ]),
 ("2. Clientes y llaves", [
   req("Registrar cliente", "POST", "/clients", auth=False, body={"name": "Cliente Postman", "email": "postman@ejemplo.com"},
       desc="Registra un cliente y guarda la llave devuelta en la variable apiKey (se muestra una sola vez).",
       test=status(201) + [
         "const b = pm.response.json();",
         "pm.test('Devuelve llave tcg_', () => pm.expect(b.api_key).to.match(/^tcg_/));",
         "pm.collectionVariables.set('apiKey', b.api_key);",
         "pm.collectionVariables.set('clientId', b.client_id);"]),
   req("Crear llave adicional", "POST", "/api-keys", body={"name": "llave-postman", "expires_in_days": 30},
       test=status(201) + RL + [
         "const b = pm.response.json();",
         "pm.collectionVariables.set('extraKey', b.api_key);",
         "pm.collectionVariables.set('keyId', b.key_id);"]),
   req("Listar llaves", "GET", "/api-keys",
       test=status(200) + [
         "pm.test('Nunca muestra el valor de la llave', () => pm.response.json().results.forEach(k => pm.expect(k).to.not.have.property('api_key')));"]),
   req("Revocar llave", "DELETE", "/api-keys/{{keyId}}", test=status(204)),
   req("Usar llave revocada (401)", "GET", "/sets", auth=False,
       headers=[{"key": "X-API-Key", "value": "{{extraKey}}"}],
       desc="La revocación invalida la caché del gateway, así que la llave deja de servir de inmediato.",
       test=status(401) + ERR_SHAPE + code_is("unauthorized")),
 ]),
 ("3. Cartas", [
   req("Buscar por nombre", "GET", "/cards", query=[("name", "charizard"), ("lang", "en"), ("page", "1"), ("limit", "5")],
       test=status(200) + PAGE + RL),
   req("Buscar por nombre y número", "GET", "/cards", query=[("name", "charizard"), ("number", "4/102"), ("lang", "en")],
       test=status(200) + PAGE),
   req("Buscar por nombre y PS", "GET", "/cards", query=[("name", "charizard"), ("hp", "120"), ("lang", "en")],
       desc="Filtra por puntos de vida exactos. El escaneo lo usa para elegir la versión cuando no lee el número.",
       test=status(200) + PAGE),
   req("Buscar dentro de una expansión", "GET", "/cards", query=[("set", "{{setId}}"), ("name", "char"), ("lang", "en")],
       test=status(200) + PAGE),
   req("Detalle de carta", "GET", "/cards/{{cardId}}", query=[("lang", "en")],
       test=status(200) + [
         "const b = pm.response.json();",
         "pm.test('Campos del modelo', () => pm.expect(b).to.include.keys('id','name','set','number','hp','rarity','attacks','weakness','resistance','retreat_cost','stale'));",
         "pm.test('Id correcto', () => pm.expect(b.id).to.eql(pm.collectionVariables.get('cardId')));"]),
 ]),
 ("4. Expansiones", [
   req("Listar expansiones", "GET", "/sets", query=[("lang", "en"), ("limit", "10")], test=status(200) + PAGE),
   req("Detalle de expansión", "GET", "/sets/{{setId}}", query=[("lang", "en")],
       test=status(200) + ["pm.test('Tiene nombre y serie', () => pm.expect(pm.response.json()).to.include.keys('name','serie','card_count'));"]),
   req("Cartas de una expansión", "GET", "/sets/{{setId}}/cards", query=[("lang", "en"), ("limit", "20")], test=status(200) + PAGE),
 ]),
 ("5. Precios", [
   req("Precios de carta", "GET", "/cards/{{cardId}}/prices",
       test=status(200) + [
         "const b = pm.response.json();",
         "pm.test('Fuente y frescura', () => { pm.expect(b.source).to.eql('TCGdex'); pm.expect(b.stale).to.be.a('boolean'); });",
         "pm.test('Monedas ISO 4217', () => b.markets.forEach(m => pm.expect(['USD','EUR']).to.include(m.currency)));"]),
   req("Precios solo de Cardmarket", "GET", "/cards/{{cardId}}/prices", query=[("market", "cardmarket")],
       test=status(200) + ["pm.test('Solo cardmarket', () => pm.response.json().markets.forEach(m => pm.expect(m.market).to.eql('cardmarket')));"]),
 ]),
 ("6. Escaneo (OCR)", [
   req("Escanear carta", "POST", "/cards/scan",
       desc="Prueba de regresión con una foto fija. En Body > form-data, en el campo image elija siempre la misma foto "
            "(JPEG, PNG o WebP, máx. 5 MB) y ponga en la variable scanExpectedId el id de esa carta.",
       formdata=[{"key": "image", "type": "file", "src": []}, {"key": "lang", "value": "es", "type": "text"}],
       test=status(200) + [
         "const b = pm.response.json();",
         "const card = b.card || {};",
         "const rec = b.recognition || {};",
         "pm.test('Trae carta con id y nombre', () => { pm.expect(card.id).to.be.a('string').and.not.empty; pm.expect(card.name).to.be.a('string').and.not.empty; });",
         "pm.test('Trae precios con al menos un mercado', () => { pm.expect(b.prices, b.notice).to.be.an('object'); pm.expect(b.prices.markets).to.be.an('array').that.is.not.empty; });",
         "pm.test('Se detectó el contorno de la carta', () => pm.expect(rec.card_detected).to.be.true);",
         "pm.test('El nombre leído coincide con la carta', () => pm.expect(rec.name_exact).to.be.true);",
         "pm.test('Identifica la carta esperada (regresión)', () => pm.expect(card.id).to.eql(pm.collectionVariables.get('scanExpectedId')));",
         "pm.test('Cada ataque tiene nombre', () => (card.attacks || []).forEach((a, i) => pm.expect(a.name, `ataque ${i}`).to.be.a('string').and.not.empty));",
         "pm.test('Confianza >= 0.80', () => pm.expect(rec.confidence).to.be.at.least(0.8));",
         "if (rec.number_verified === false) { console.warn(`Número no verificado: leído ${rec.detected_number}, carta ${card.number}`); }",
         "if (rec.detected_hp) { pm.test('Los PS leídos coinciden con la carta', () => pm.expect(rec.hp_verified, `leído ${rec.detected_hp}, carta ${card.hp}`).to.be.true); }",
         "const ms = pm.response.responseTime;",
         "if (b.timings) { console.log('Tiempos por etapa (ms):', JSON.stringify(b.timings), 'total:', ms); }",
         "if (ms > 5000) { console.warn(`Escaneo lento: ${ms} ms`); }",
         "pm.test('Responde en menos de 30 s', () => pm.expect(ms).to.be.below(30000));",
         "pm.test('Estructura de cada mercado', () => ((b.prices || {}).markets || []).forEach(m => pm.expect(m).to.include.keys('market', 'currency', 'variant')));",
       ]),
 ]),
 ("7. Errores esperados", [
   req("Sin llave (401)", "GET", "/cards", query=[("name", "pikachu")], auth=False,
       test=status(401) + ERR_SHAPE + code_is("unauthorized")),
   req("Llave inválida (401)", "GET", "/cards", query=[("name", "pikachu")], auth=False,
       headers=[{"key": "X-API-Key", "value": "tcg_llave_falsa"}], test=status(401) + ERR_SHAPE),
   req("Límite fuera de rango (400)", "GET", "/cards", query=[("name", "pikachu"), ("limit", "500")],
       test=status(400) + ERR_SHAPE + code_is("invalid_request")),
   req("Búsqueda sin filtros (400)", "GET", "/cards", test=status(400) + ERR_SHAPE + code_is("invalid_request")),
   req("Carta inexistente (404)", "GET", "/cards/noexiste-999", query=[("lang", "en")],
       test=status(404) + ERR_SHAPE + code_is("card_not_found")),
   req("Mercado inválido (400)", "GET", "/cards/{{cardId}}/prices", query=[("market", "ebay")],
       test=status(400) + ERR_SHAPE),
   req("Escaneo sin imagen (400)", "POST", "/cards/scan",
       formdata=[{"key": "lang", "value": "es", "type": "text"}], test=status(400) + ERR_SHAPE),
 ]),
]

collection = {
  "info": {
    "_postman_id": str(uuid.uuid5(uuid.NAMESPACE_URL, "tcgask-api")),
    "name": "TCGask API",
    "description": "Pruebas de TCGask API v1. Ejecute primero '2. Clientes y llaves > Registrar cliente': guarda la llave en {{apiKey}} para el resto de la colección. Para el escaneo elija una imagen en el campo image.",
    "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
  },
  "item": [{"name": n, "item": items} for n, items in folders],
  "variable": [
    {"key": "baseUrl", "value": "http://localhost:8240/api/v1"},
    {"key": "apiKey", "value": ""},
    {"key": "clientId", "value": ""},
    {"key": "extraKey", "value": ""},
    {"key": "keyId", "value": ""},
    {"key": "cardId", "value": "base1-4"},
    {"key": "setId", "value": "base1"},
    {"key": "scanExpectedId", "value": "dp1-1"},
  ],
}
json.dump(collection, open("postman/TCGask_API.postman_collection.json", "w"), ensure_ascii=False, indent=2)
env = {"id": str(uuid.uuid5(uuid.NAMESPACE_URL, "tcgask-local")), "name": "TCGask local",
       "values": [{"key": "baseUrl", "value": "http://localhost:8240/api/v1", "enabled": True}],
       "_postman_variable_scope": "environment"}
json.dump(env, open("postman/TCGask_local.postman_environment.json", "w"), ensure_ascii=False, indent=2)
print(sum(len(i) for _, i in folders), "requests")
