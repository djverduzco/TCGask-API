# Modelo de datos de TCGask API

Generado con `python scripts/generate_er.py` a partir de `src/tcgask_common/models.py`.
SGBD: PostgreSQL 16 (SQLite en desarrollo). ORM: SQLAlchemy 2 (asíncrono). Migraciones: Alembic.

```mermaid
erDiagram
    clients ||--o{ api_keys : "client_id"
    cards ||--o{ prices : "card_id"
    cards {
        varchar_50 id PK
        varchar_150 name
        varchar_150 set_name "nullable"
        varchar_20 number "nullable"
        int hp "nullable"
        varchar_60 rarity "nullable"
        json attacks_json "nullable"
        json weakness_json "nullable"
        json resistance_json "nullable"
        int retreat_cost "nullable"
        datetime updated_at
    }
    clients {
        varchar_32 id PK
        varchar_100 name
        varchar_254 email "nullable"
        datetime created_at
    }
    api_keys {
        varchar_32 id PK
        varchar_32 client_id FK
        varchar_100 name "nullable"
        varchar_64 key_hash UK
        varchar_12 prefix
        datetime created_at
        datetime expires_at
        datetime revoked_at "nullable"
        datetime last_used_at "nullable"
    }
    prices {
        int id PK
        varchar_50 card_id FK
        varchar_40 condition
        numeric_12_2 price
        varchar_3 currency
        varchar_20 source
        datetime fetched_at
    }
```

## Tablas

### cards

Cartas consultadas en TCGdex (copia local, se actualiza en cada consulta).

| Columna | Tipo | Restricciones |
|---|---|---|
| id | VARCHAR(50) | PK, NOT NULL |
| name | VARCHAR(150) | índice, NOT NULL |
| set_name | VARCHAR(150) | NULL |
| number | VARCHAR(20) | NULL |
| hp | INTEGER | NULL |
| rarity | VARCHAR(60) | NULL |
| attacks_json | JSON | NULL |
| weakness_json | JSON | NULL |
| resistance_json | JSON | NULL |
| retreat_cost | INTEGER | NULL |
| updated_at | DATETIME | NOT NULL |

### clients

Clientes registrados que consumen la API.

| Columna | Tipo | Restricciones |
|---|---|---|
| id | VARCHAR(32) | PK, NOT NULL |
| name | VARCHAR(100) | NOT NULL |
| email | VARCHAR(254) | NULL |
| created_at | DATETIME | NOT NULL |

### api_keys

Llaves de acceso. Solo se guarda el hash SHA-256 y un prefijo para identificarlas.

| Columna | Tipo | Restricciones |
|---|---|---|
| id | VARCHAR(32) | PK, NOT NULL |
| client_id | VARCHAR(32) | FK → clients.id (ON DELETE CASCADE), índice, NOT NULL |
| name | VARCHAR(100) | NULL |
| key_hash | VARCHAR(64) | único, NOT NULL |
| prefix | VARCHAR(12) | NOT NULL |
| created_at | DATETIME | NOT NULL |
| expires_at | DATETIME | NOT NULL |
| revoked_at | DATETIME | NULL |
| last_used_at | DATETIME | NULL |

### prices

Historial de precios por carta, mercado y variante.

| Columna | Tipo | Restricciones |
|---|---|---|
| id | INTEGER | PK, NOT NULL |
| card_id | VARCHAR(50) | FK → cards.id (ON DELETE CASCADE), NOT NULL |
| condition | VARCHAR(40) | NOT NULL |
| price | NUMERIC(12, 2) | NOT NULL |
| currency | VARCHAR(3) | NOT NULL |
| source | VARCHAR(20) | NOT NULL |
| fetched_at | DATETIME | NOT NULL |

Índice compuesto `ix_prices_card_fetched`: (card_id, fetched_at).

## Relaciones

- `clients` 1:N `api_keys`: un cliente puede tener varias llaves (máximo 5 activas).
- `cards` 1:N `prices`: cada consulta de precios guarda una fila por mercado y variante.
