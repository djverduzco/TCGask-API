# TCGask API

API REST para consultar cartas de **Pokémon TCG**, sus **precios** (TCGplayer en USD y Cardmarket en EUR) e
**identificar una carta por fotografía** (OCR). Fuente de datos: [TCGdex API v2](https://tcgdex.dev).

Proyecto de la materia *Técnicas de construcción de servicios WEB* (UVM Guadalajara Sur).
Equipo: Diego Verduzco y Antonio López.

| Dato | Valor |
|---|---|
| Estilo | REST, JSON, rutas versionadas `/api/v1` |
| Lenguaje | Python 3.11+ con FastAPI |
| Autenticación | Encabezado `X-API-Key` (60 solicitudes/min por llave) |
| Documentación | OpenAPI en `http://localhost:8240/docs` |
| URL base local | `http://localhost:8240/api/v1` |

## Arquitectura

Puertos locales 8240-8244: "TCG" se marca 8-2-4 en un teclado de teléfono.

Cinco microservicios, uno por responsabilidad. Solo el gateway es público.

```
             ┌──────────────┐  X-API-Key   ┌─────────┐
 Cliente ──► │ API Gateway  │─────────────►│  auth   │──► PostgreSQL (clients, api_keys)
             │  :8240       │              └─────────┘
             │ valida llave │  X-Cliente-ID ┌─────────┐
             │ rate limit   │──────────────►│ catalog │──► TCGdex (caché 24 h)
             │ timeouts     │               └─────────┘
             │ circuit brk. │──────────────►┌─────────┐
             └──────┬───────┘               │ prices  │──► TCGdex (caché 1 h) ──► PostgreSQL (cards, prices)
                    │                       └─────────┘
                    │                       ┌─────────┐
                    └──────────────────────►│   ocr   │──► OpenCV + Tesseract ──► catalog + prices
                                            └─────────┘
                       Redis: validación de llaves 60 s, límite por minuto, caché y respaldo 7 días
```

| Servicio | Carpeta | Puerto local | Responsabilidad |
|---|---|---|---|
| API Gateway | `src/gateway` | 8240 | Valida la llave (caché 60 s), límite 60 req/min, enruta, timeouts 2/8/15 s, circuit breaker (5 fallas/30 s), `X-Request-ID`, errores estandarizados. Sin lógica de negocio. |
| Autenticación | `src/auth_service` | 8241 | Registra clientes; genera, lista, expira y revoca llaves. Guarda solo el hash SHA-256. `GET /internal/validate` (solo red interna). |
| Catálogo | `src/catalog_service` | 8242 | Búsqueda de cartas, detalle, expansiones. |
| Precios | `src/prices_service` | 8243 | Precios de TCGplayer y Cardmarket; guarda historial en la tabla `prices`. |
| OCR | `src/ocr_service` | 8244 | Valida la imagen (tipo real y 5 MB), detecta la carta, lee nombre y número y los verifica con el catálogo; umbral de confianza 0.70 (configurable). |

Código compartido en `src/tcgask_common` (errores, caché, cliente de TCGdex, modelos ORM).

### Estructura del repositorio

```
TCGask-API/
├── src/                      # código fuente (un paquete por microservicio)
│   ├── tcgask_common/        # compartido: errores, caché, TCGdex, BD y modelos ORM
│   ├── gateway/              # API Gateway (puerto 8240)
│   ├── auth_service/         # autenticación y llaves (8241)
│   ├── catalog_service/      # catálogo de cartas y expansiones (8242)
│   ├── prices_service/       # precios (8243)
│   └── ocr_service/          # escaneo por foto (8244)
├── tests/                    # pruebas con pytest, una carpeta por servicio
├── migrations/               # migraciones de Alembic
├── postman/                  # colección y entorno de Postman
├── docker/Dockerfile         # imagen única para los cinco servicios
├── deploy/docker-stack.yml   # despliegue en Docker Swarm
├── scripts/                  # run_local.py, generate_postman.py
├── docker-compose.yml
├── requirements.txt
└── .env.example
```

Cada servicio sigue la misma estructura por capas:

```
src/<servicio>/
  main.py          # create_app(): arranque, dependencias y /health
  config.py        # variables de entorno (pydantic-settings)
  routers/         # endpoints HTTP
  schemas/         # modelos de entrada y salida (Pydantic)
  services/        # lógica de negocio
  repositories/    # acceso a la base de datos (SQLAlchemy)
  clients/ vision/ # clientes externos / procesamiento de imagen (OCR)
```

## Endpoints

| # | Método | Ruta | Servicio | Llave | Éxito |
|---|---|---|---|---|---|
| 1 | GET | `/api/v1/health` | Gateway | No | 200 |
| 2 | POST | `/api/v1/clients` | Auth | No | 201 |
| 3 | POST | `/api/v1/api-keys` | Auth | Sí | 201 |
| 4 | GET | `/api/v1/api-keys` | Auth | Sí | 200 |
| 5 | DELETE | `/api/v1/api-keys/{keyId}` | Auth | Sí | 204 |
| 6 | GET | `/api/v1/cards?name=&set=&number=&hp=&lang=&page=&limit=` | Catálogo | Sí | 200 |
| 7 | GET | `/api/v1/cards/{cardId}` | Catálogo | Sí | 200 |
| 8 | GET | `/api/v1/cards/{cardId}/prices?market=` | Precios | Sí | 200 |
| 9 | POST | `/api/v1/cards/scan` (multipart, campo `image`) | OCR | Sí | 200 |
| 10 | GET | `/api/v1/sets` | Catálogo | Sí | 200 |
| 11 | GET | `/api/v1/sets/{setId}` | Catálogo | Sí | 200 |
| 12 | GET | `/api/v1/sets/{setId}/cards` | Catálogo | Sí | 200 |

Todas las respuestas de error tienen la misma forma:

```json
{ "error": { "code": "low_confidence", "message": "No se pudo identificar la carta. Envíe otra fotografía." } }
```

Códigos: `invalid_request`/`invalid_image` (400), `unauthorized` (401), `not_found`/`card_not_found` (404),
`image_too_large` (413), `low_confidence` (422), `rate_limited` (429, con `Retry-After`), `upstream_error` (502),
`service_unavailable` (503), `upstream_timeout` (504).

## Arranque rápido sin Docker (Windows, macOS o Linux)

Requisitos: Python 3.11 o superior. Para el escaneo, Tesseract instalado con los idiomas español e inglés
(en Windows, el instalador de UB Mannheim).

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows (en macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env            # en macOS/Linux: cp .env.example .env
python scripts/run_local.py       # levanta los 5 servicios
```

Sin Docker se usa SQLite (`tcgask.db`) y una caché en memoria (`REDIS_URL=memory://`), así que no hace falta
instalar PostgreSQL ni Redis. En Windows, si Tesseract no está en el PATH, agregue a `.env`:
`TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe`.

Abra `http://localhost:8240/docs`.

## Arranque con Docker Compose

```bash
docker compose up --build
```

Levanta PostgreSQL 16, Redis 7 (256 MB, `allkeys-lru`), aplica las migraciones de Alembic (`migrate`) y
arranca los cinco servicios. Solo el gateway publica el puerto 8240 (dentro de los contenedores todos escuchan en 8000, en la red interna).

## Despliegue en Docker Swarm (2 réplicas por servicio)

```bash
docker swarm init
docker compose build
export POSTGRES_PASSWORD=una_clave_segura
docker stack deploy -c deploy/docker-stack.yml tcgask
docker service ls                 # cada servicio debe mostrar 2/2
```

Solo el gateway publica un puerto; los demás servicios están únicamente en la red overlay `backend`, así que
`/internal/validate` no es accesible desde fuera del clúster. Swarm reparte las solicitudes entre las réplicas y reinicia las que fallan.

## Publicar con Cloudflare Tunnel

En el servidor, con el proyecto levantado (Compose o Swarm), `cloudflared` publica solo el gateway:

```bash
# .env del servidor
POSTGRES_PASSWORD=<clave segura>
CLIENT_IP_HEADER=CF-Connecting-IP   # el límite de registros usa la IP real del cliente
GATEWAY_BIND=127.0.0.1              # (Compose) el puerto 8240 no queda abierto a internet

cloudflared tunnel login
cloudflared tunnel create tcgask
cloudflared tunnel route dns tcgask api.su-dominio.com
cloudflared tunnel run --url http://localhost:8240 tcgask
```

La URL base pública queda en `https://api.su-dominio.com/api/v1`; en Postman basta con cambiar `baseUrl`
del entorno. Sin dominio propio, `cloudflared tunnel --url http://localhost:8240` da una URL temporal
`*.trycloudflare.com`. Con Swarm el puerto se publica en todas las interfaces: ciérrelo en el firewall del
proveedor (Docker se salta las reglas de `ufw`).

## Arranque automático tras reiniciar el servidor

Si después de reiniciar el servidor Cloudflare muestra **502 Bad Gateway**, el túnel sí está en línea pero
nada responde en `localhost:8240`: los contenedores no volvieron a levantarse. Para que arranquen solos:

```bash
# 1. Docker y cloudflared deben arrancar con el sistema (Debian, systemd)
sudo systemctl enable --now docker containerd
sudo cloudflared service install      # instala el túnel como servicio (usa ~/.cloudflared/config.yml)

# 2a. Con Compose: los servicios tienen `restart: unless-stopped`; basta levantarlos una vez con
docker compose up -d --build
# 2b. Con Swarm: la política es `condition: any`; vuelva a desplegar para aplicarla
docker stack deploy -c deploy/docker-stack.yml tcgask
```

Los datos de PostgreSQL viven en el volumen `pgdata`, así que las llaves registradas se conservan tras el reinicio.
`docker compose down -v` borra ese volumen: no use `-v` en producción.

## Probar con curl

```bash
# 1. Registrar un cliente (devuelve la llave una sola vez)
curl -X POST http://localhost:8240/api/v1/clients -H "Content-Type: application/json" -d "{\"name\": \"Mi tienda\"}"

# 2. Usar la llave
curl "http://localhost:8240/api/v1/cards?name=charizard&lang=en" -H "X-API-Key: tcg_..."
curl "http://localhost:8240/api/v1/cards/base1-4/prices" -H "X-API-Key: tcg_..."
curl -X POST http://localhost:8240/api/v1/cards/scan -H "X-API-Key: tcg_..." -F "image=@carta.jpg"
```

## Pruebas con Postman

En `postman/` están la colección (23 solicitudes en 7 carpetas, con pruebas automáticas) y el entorno local.

1. En Postman: **Import** y elija `TCGask_API.postman_collection.json` y `TCGask_local.postman_environment.json`.
2. Seleccione el entorno **TCGask local** y levante la API (`python scripts/run_local.py` o `docker compose up`).
3. Ejecute **2. Clientes y llaves > Registrar cliente**: guarda la llave en `{{apiKey}}` para el resto.
4. Para correr todo: clic derecho en la colección, **Run collection**. En **6. Escaneo** elija antes una foto en el campo `image`.

Para probar el límite de 60 solicitudes por minuto, ejecute *Buscar por nombre* en el Runner con 61 iteraciones:
la última debe responder 429 con `Retry-After`.

## Pruebas automáticas (pytest)

```bash
pytest
```

Las pruebas no necesitan internet, Redis ni PostgreSQL: TCGdex y los servicios internos se simulan con
`respx`, la base de datos es SQLite temporal y la caché es en memoria. La prueba que usa Tesseract real se
omite si no está instalado.

## Base de datos y migraciones

El diagrama ER y la descripción de cada tabla están en [docs/modelo-datos.md](docs/modelo-datos.md)
(se regenera con `python scripts/generate_er.py`).

Modelo (PostgreSQL + SQLAlchemy 2 + Alembic), definido en `src/tcgask_common/models.py`:

- `clients` (id, name, email, created_at) 1:N `api_keys` (id, client_id, name, key_hash, prefix, created_at, expires_at, revoked_at, last_used_at)
- `cards` (id, name, set_name, number, hp, rarity, attacks_json, weakness_json, resistance_json, retreat_cost, updated_at) 1:N `prices` (id, card_id, condition, price, currency, source, fetched_at)

```bash
alembic upgrade head                                   # aplica migraciones (usa DATABASE_URL)
alembic revision --autogenerate -m "descripcion"       # nueva migración tras cambiar models.py
```

## Seguridad

- Llaves generadas con `secrets`, mostradas una sola vez; en la BD y en Redis solo se guarda su hash SHA-256.
- Comparación en tiempo constante (`hmac.compare_digest`), expiración (90 días por defecto) y revocación.
- `POST /api/v1/clients` es público, así que tiene un límite por IP (10 registros por hora, `REGISTRATIONS_PER_HOUR`).
- Autorización a nivel de objeto: un cliente solo ve y revoca sus propias llaves (404 si no le pertenece).
- Los servicios internos reciben `X-Cliente-ID`, nunca la llave.
- OCR acepta solo JPEG, PNG o WebP de hasta 5 MB, verificando la firma real del archivo; la imagen se procesa en memoria y se descarta.
- Secretos por variables de entorno (`.env`, nunca en el repositorio).

## Cómo se calcula la confianza del escaneo

1. OpenCV busca el contorno de la carta (con varios umbrales, para fotos de carta clara sobre fondo claro o con reflejos) y la endereza.
   Como la carta puede estar al revés o de lado, se prueban sus 4 orientaciones y se elige la que mejor se lee.
   Si el contorno se mezcla con la mano u otro objeto, la carta se reconstruye a partir de un lado y la proporción 63×88.
2. Tesseract lee el nombre en varias ventanas de la franja superior y el número en la franja inferior.
   La confianza del OCR es la de las palabras del nombre, no la de todo el texto de la zona.
3. Se busca la carta en el catálogo con nombre y número.
   El nombre se elige por votación entre varias lecturas (una lectura cortada como "Dial" apoya a "Dialga").
4. `confidence = 1 − (1 − OCR) × (1 − verificación)`, donde la verificación vale 0.90 si el número leído
   coincide con el de la carta encontrada; si no, 0.85 si coinciden el nombre exacto y los PS, 0.75 si solo el
   nombre exacto, 0.60 si coinciden los PS con un nombre parcial y 0.40 si solo coincide el nombre en parte.
   Los PS (puntos de vida) se leen en el mismo renglón que el nombre (por posición, aunque el contorno de la carta
   no se detecte) y en la esquina superior derecha, y se decide por votación; solo se omiten si son ilegibles.
   Cuando el número no se puede leer, la búsqueda se hace con nombre + PS para elegir la versión correcta
   (p. ej. Torterra de 340 PS es la Torterra ex). Si aun así hay varias versiones, se usa el total de la
   expansión leído en el número (`4/167` → la expansión de 167 cartas) aunque el número local sea ilegible.
   Así, un nombre leído con poca confianza (foto borrosa) que existe tal cual en el catálogo sí pasa.
   Si el catálogo no encuentra el nombre, se reintenta quitando palabras del final ("Dialga Fo" → "Dialga").
5. Si la foto es el **reverso** de la carta (azul con el logotipo amarillo y sin nombre legible), la respuesta es
   422 `card_back` con un mensaje para fotografiar el frente.

Si el OCR no llega a 0.35 (`MIN_OCR_CONFIDENCE`) o la confianza final no llega a 0.70 (`CONFIDENCE_THRESHOLD`),
la respuesta es 422 `low_confidence`. La respuesta incluye `ocr_confidence`, `number_verified`, `hp_verified` y `detected_hp` para depurar.
El umbral era 0.80 en la Etapa 3 (RNF-E3-10); se bajó a 0.70 tras probar con fotos reales.

**Corrección con la lista de especies.** El nombre leído se compara con los 1,025 Pokémon
(`src/ocr_service/data/pokemon_names.txt`, nombres en español e inglés): `lllumise` → Illumise, `Torterra(s` → Torterra.
Además se lee el texto de toda la foto y se toma la especie escrita con letra más grande, lo que rescata cartas cuyo
contorno no se detecta bien (en la mano, con reflejos). Si alguna lectura es una especie, se descartan las que no
lo son ('BA Sico'); las cartas de Entrenador y Energía conservan la lectura original.

## Limitaciones conocidas

- La búsqueda por nombre en TCGdex no devuelve la rareza ni el nombre de la expansión en la lista; se obtienen en el detalle.
- El OCR funciona mejor con fotos de frente, buena luz y fondo liso. Con la carta en ángulo puede leer el nombre incompleto ("Dial") o fallar el número; en ese caso se elige la primera coincidencia del catálogo, que puede ser otra versión de la misma carta (pasa con números pequeños o borrosos, como `090/162` en fotos con poca luz). El OCR tarda alrededor de 1 s: Tesseract corre en memoria con `tesserocr` (un motor por hilo, sin lanzar un proceso por lectura) y las lecturas se ejecutan en paralelo; en Windows, sin `tesserocr`, se usa el ejecutable con `pytesseract` y tarda unos 4 s; la respuesta incluye `timings` con los milisegundos de cada etapa. Si el nombre está tapado (por ejemplo, por una moneda), la carta no se identifica. Las cartas en español dependen de que TCGdex tenga esa expansión en español; si no, se reintenta en inglés.
- El circuit breaker vive en la memoria de cada réplica del gateway.
- Idiomas: el escaneo lee español e inglés automáticamente (Tesseract `spa+eng`; si la carta no aparece en el idioma
  de `lang`, se busca en el otro). Las cartas en japonés no se reconocen.

## Mejoras futuras

- Soporte de cartas en japonés (`lang=ja`): modelo `jpn` de Tesseract y datos en japonés de TCGdex. Limitante: TCGplayer
  y Cardmarket casi no tienen precios de cartas japonesas y su numeración por expansión es distinta.

## Licencia

Código bajo licencia [MIT](LICENSE). Los datos de cartas y precios provienen de [TCGdex](https://tcgdex.dev);
Pokémon y sus nombres son marcas de sus respectivos dueños. Proyecto escolar sin fines comerciales.
