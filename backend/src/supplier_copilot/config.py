"""Налаштування застосунку.

Значення беруться зі змінних оточення або з файлу backend/.env.
Секрети зберігаються як SecretStr: під час друку показуються зірочки, а не ключ.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
DATA_ROOT = BACKEND_DIR.parent / "data"  # набори даних клієнтів і мовні пакети


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,  # порожнє значення в .env = «не задано»
        extra="ignore",
    )

    # Загальні
    app_name: str = "Supplier Intelligence Copilot"
    environment: str = "local"  # local | demo
    allow_uploads: bool = True  # у публічній версії вимкнено
    dataset: str = "ua"  # набір за замовчуванням: data/<dataset>/ (профіль компанії, довідники)
    datasets: list[str] = ["ua"]  # набори, між якими можна перемикатися в інтерфейсі (JSON: ["ua","en"])
    # Кожен набір — окрема база в тому самому проєкті Neon (JSON: {"en":"copilot_en"}).
    # Набору немає в списку — база з рядка підключення як є.
    dataset_databases: dict[str, str] = {}
    max_upload_mb: int = 10
    contact_url: str | None = None  # кнопка «Хочу так на моїх документах»: mailto:, сайт; порожньо — прихована
    agent_requests_per_hour: int = 30  # запитань агентові з однієї адреси на годину
    rate_limit_salt: str = "supplier-copilot"  # «сіль» для хешу IP; на сервері задати своє значення

    # Модель (провайдер і назви задаються тут, а не в коді)
    llm_provider: str = "google"
    llm_model: str = (
        "gemini-3.5-flash-lite"  # агент і оцінка договорів; 3.6-flash на безкоштовному ключі — 20 запитів на ДЕНЬ
    )
    llm_extract_model: str = "gemini-3.5-flash-lite"  # розпізнавання фото/сканів (Google радить для витягування)
    embedding_model: str = "gemini-embedding-2"
    llm_timeout_s: float = 60  # без обмеження запит на безкоштовному тарифі може чекати хвилинами
    llm_max_retries: int = 2  # 1 = без повторів (0 у Google означає «5 повторів за замовчуванням»)
    # Запитів на хвилину (безкоштовний ключ: gemini-3.6-flash — 5/хв, перевірено 2026-12-09). Платний ключ — підняти.
    llm_rpm: int = 10
    llm_extract_rpm: int = 10
    google_api_key: SecretStr | None = None

    # База даних (Neon). Два рядки підключення — див. docs/design/02-database.md
    database_url: SecretStr | None = None  # pooled: застосунок (локально й на Vercel)
    database_url_direct: SecretStr | None = None  # пряма: міграції та адміністрування, лише локально
    database_url_app: SecretStr | None = None  # роль застосунку (pooled)
    database_url_agent: SecretStr | None = None  # роль агента: лише читання вітрин (pooled)
    database_url_limits: SecretStr | None = None  # роль лічильників лімітів (pooled)

    # Спостереження за агентом (необов'язково)
    langsmith_api_key: SecretStr | None = None


@lru_cache
def get_settings() -> Settings:
    """Повертає налаштування; читаються один раз і потім беруться з пам'яті."""
    return Settings()
