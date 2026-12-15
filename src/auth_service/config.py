from tcgask_common.settings import BaseServiceSettings


class Settings(BaseServiceSettings):
    database_url: str = "sqlite+aiosqlite:///./tcgask.db"
    # Crea las tablas al arrancar (desarrollo). En Docker se usa Alembic.
    db_create_all: bool = False
    key_default_days: int = 90
    max_active_keys_per_client: int = 5
