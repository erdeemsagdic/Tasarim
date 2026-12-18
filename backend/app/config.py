"""Uygulama ayarları.

Tüm ayarlar ortam değişkenleriyle (SA_ önekiyle) veya backend/.env dosyasıyla
değiştirilebilir. Örnek: SA_LLM_MODEL=qwen2.5:7b
Hiçbir ayar belirli bir derse özgü değildir.
"""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    # .env her zaman backend klasöründen okunur (betik hangi klasörden çalıştırılırsa çalıştırılsın)
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8",
                                      env_prefix="SA_", extra="ignore")

    # --- Dil modeli sağlayıcısı: "gemini" (bulut, hızlı) veya "ollama" (yerel, gizli) ---
    llm_provider: str = "ollama"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    # Model yoğunsa (503) sırayla denenecek yedekler; hepsi başarısızsa yerel Ollama modeli kullanılır
    gemini_fallback_models: list[str] = ["gemini-3.1-flash-lite", "gemini-flash-latest"]
    # Bulut başarısızsa yerel modelle yanıt ver. Kapalı: 4 GB GPU'da yerel model dakikalar sürebiliyor;
    # öğrenci 4 dakika beklemek yerine kısa sürede "tekrar dene" mesajı alır.
    local_fallback: bool = False
    # --- Web desteği (yalnızca kavram sorularında, dersin politikasında açıksa) ---
    web_search: bool = True          # Gemini + Google arama (anahtar varsa), olmazsa Vikipedi
    wikipedia_lang: str = "tr"

    # --- Yerel model altyapısı (Ollama) ---
    ollama_url: str = "http://127.0.0.1:11434"
    llm_model: str = "qwen2.5:3b"
    judge_model: str | None = None  # Boşsa llm_model kullanılır
    embed_model: str = "bge-m3"
    # Embedding modelini CPU'da çalıştır: 4 GB gibi küçük ekran kartlarında belleği dil modeline bırakır
    embed_on_cpu: bool = True  # Gemini kullanılırken GPU boş olduğundan yok sayılır
    llm_temperature: float = 0.3
    llm_num_ctx: int = 4096
    llm_max_tokens: int = 512
    request_timeout_s: float = 180.0

    # --- Depolama ---
    data_dir: str = str(BACKEND_DIR / "data")
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'app.db').as_posix()}"  # veya postgresql+psycopg://...

    # --- RAG ---
    chunk_size: int = 900
    chunk_overlap: int = 150
    top_k: int = 4
    min_relevance: float = 0.40  # Kosinüs benzerliği alt sınırı (yetersiz kaynak eşiği)

    # --- Sokratik / Guardrail ---
    max_regenerations: int = 2
    history_turns: int = 3  # küçük modeller uzun geçmişi kopyalama eğiliminde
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
    # Kaba kuvvet denemelerine karşı sınırlar (sızma testi bulgusu): pencere içinde bu kadar hatalı
    # denemeden sonra 429 döner
    login_max_failures: int = 5      # aynı IP + e-posta için
    join_max_failures: int = 10      # aynı kullanıcı için hatalı katılım kodu
    attempt_window_s: int = 900      # 15 dakika

    @property
    def chroma_dir(self) -> str:
        return f"{self.data_dir}/chroma"

    @property
    def upload_dir(self) -> str:
        return f"{self.data_dir}/uploads"


@lru_cache
def get_settings() -> Settings:
    return Settings()
