from tcgask_common.settings import BaseServiceSettings


class Settings(BaseServiceSettings):
    tcgdex_base_url: str = "https://api.tcgdex.net/v2"
    tcgdex_timeout: float = 5.0
    tcgdex_retries: int = 1
    # Vacío = no guarda en BD (el servicio funciona solo con TCGdex + caché).
    database_url: str = ""
    catalog_ttl: int = 24 * 3600  # 24 h
    backup_ttl: int = 7 * 24 * 3600  # 7 días
