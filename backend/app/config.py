"""Uygulama ayarları.

Tüm ayarlar ortam değişkenleriyle (SA_ önekiyle) veya backend/.env dosyasıyla
değiştirilebilir. Örnek: SA_LLM_MODEL=qwen2.5:7b
Hiçbir ayar belirli bir derse özgü değildir.
"""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="SA_", extra="ignore")

    # --- Yerel model altyapısı (Ollama) ---
    ollama_url: str = "http://localhost:11434"
    llm_model: str = "qwen2.5:3b"
    judge_model: str | None = None  # Boşsa llm_model kullanılır
    embed_model: str = "bge-m3"
    llm_temperature: float = 0.3
    llm_num_ctx: int = 4096
    llm_max_tokens: int = 512
    request_timeout_s: float = 180.0

    # --- Depolama ---
    data_dir: str = "data"
    database_url: str = "sqlite:///data/app.db"  # Üretimde: postgresql+psycopg://...

    # --- RAG ---
    chunk_size: int = 900
    chunk_overlap: int = 150
    top_k: int = 4
    min_relevance: float = 0.40  # Kosinüs benzerliği alt sınırı (yetersiz kaynak eşiği)

    # --- Sokratik / Guardrail ---
    max_regenerations: int = 2
    history_turns: int = 6
    new_problem_similarity: float = 0.55
    protected_similarity: float = 0.80
    use_llm_classifier: bool = True

    # --- Güvenlik ---
    jwt_secret: str = ""  # Boşsa ilk çalıştırmada rastgele üretilip data/.jwt_secret dosyasında saklanır
    jwt_expire_minutes: int = 480
    max_upload_mb: int = 25
    # Öğretim elemanı hesabı açmak için gereken davet kodu (herkes hoca olarak kaydolamasın)
    instructor_code: str = "HOCA-2026"
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    @property
    def chroma_dir(self) -> str:
        return f"{self.data_dir}/chroma"

    @property
    def upload_dir(self) -> str:
        return f"{self.data_dir}/uploads"


@lru_cache
def get_settings() -> Settings:
    return Settings()
