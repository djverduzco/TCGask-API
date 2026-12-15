from tcgask_common.settings import BaseServiceSettings


class Settings(BaseServiceSettings):
    catalog_url: str = "http://localhost:8242"
    prices_url: str = "http://localhost:8243"
    internal_timeout: float = 6.0
    max_image_bytes: int = 5 * 1024 * 1024  # 5 MB (RNF-E3-09)
    # Confianza final mínima (OCR del nombre + verificación con el catálogo).
    # Era 0.80 en la Etapa 3; se bajó a 0.70 tras probar con fotos reales.
    confidence_threshold: float = 0.70
    # Por debajo de esto ni siquiera se consulta el catálogo.
    min_ocr_confidence: float = 0.35
    tesseract_cmd: str | None = None  # En Windows: C:\Program Files\Tesseract-OCR\tesseract.exe
    tesseract_lang: str = "spa+eng"
