"""Настройки приложения.

Значения берутся из переменных окружения или из файла backend/.env.
Секреты хранятся как SecretStr: при печати показываются звёздочки, а не ключ.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,  # пустое значение в .env = «не задано»
        extra="ignore",
    )

    # Общие
    app_name: str = "Supplier Intelligence Copilot"
    environment: str = "local"  # local | demo
    allow_uploads: bool = True  # в публичном демо выключено
    dataset: str = "ua"  # набор данных клиента: data/<dataset>/ (профиль компании, справочники)
    max_upload_mb: int = 10
    agent_requests_per_hour: int = 30  # вопросов агенту с одного адреса в час
    rate_limit_salt: str = "supplier-copilot"  # «соль» для хеша IP; на сервере задать своё значение

    # Модель (провайдер и названия задаются здесь, а не в коде)
    llm_provider: str = "google"
    llm_model: str = (
        "gemini-3.5-flash-lite"  # агент и оценка договоров; 3.6-flash на бесплатном ключе — 20 запросов в ДЕНЬ
    )
    llm_extract_model: str = "gemini-3.5-flash-lite"  # распознавание фото/сканов (Google советует для извлечения)
    embedding_model: str = "gemini-embedding-2"
    llm_timeout_s: float = 60  # без ограничения запрос на бесплатном тарифе может ждать минутами
    llm_max_retries: int = 2  # 1 = без повторов (0 у Google значит «5 повторов по умолчанию»)
    # Запросов в минуту (бесплатный ключ: gemini-3.6-flash — 5/мин, проверено 2026-12-09). Платный ключ — поднять.
    llm_rpm: int = 10
    llm_extract_rpm: int = 10
    google_api_key: SecretStr | None = None

    # База данных (Neon). Две строки подключения — см. docs/design/02-baza.md
    database_url: SecretStr | None = None  # pooled: приложение (локально и на Vercel)
    database_url_direct: SecretStr | None = None  # прямая: миграции и администрирование, только локально
    database_url_app: SecretStr | None = None  # роль приложения (pooled)
    database_url_agent: SecretStr | None = None  # роль агента: только чтение витрин (pooled)
    database_url_limits: SecretStr | None = None  # роль счётчиков лимитов (pooled)

    # Наблюдение за агентом (необязательно)
    langsmith_api_key: SecretStr | None = None


@lru_cache
def get_settings() -> Settings:
    """Возвращает настройки; читаются один раз и потом берутся из памяти."""
    return Settings()
