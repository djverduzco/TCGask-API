from tcgask_common.settings import BaseServiceSettings


class Settings(BaseServiceSettings):
    auth_url: str = "http://localhost:8241"
    catalog_url: str = "http://localhost:8242"
    prices_url: str = "http://localhost:8243"
    ocr_url: str = "http://localhost:8244"

    # Tiempos límite por servicio (Tabla 9 de la Etapa 3).
    auth_timeout: float = 2.0
    catalog_timeout: float = 8.0
    prices_timeout: float = 8.0
    ocr_timeout: float = 15.0
    health_timeout: float = 2.0

    validation_cache_ttl: int = 60  # s
    rate_limit_per_minute: int = 60
    registrations_per_hour: int = 10  # POST /clients por IP
    # Encabezado con la IP real del cliente cuando hay un proxy delante (p. ej.
    # "CF-Connecting-IP" con Cloudflare Tunnel). Vacío = IP de la conexión.
    # Solo se activa si el gateway NO está expuesto directamente: el encabezado se puede falsificar.
    client_ip_header: str = ""
    breaker_failures: int = 5
    breaker_window: int = 30  # s
    breaker_reset: int = 30  # s
