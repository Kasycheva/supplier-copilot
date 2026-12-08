"""Единственное место, где создаётся модель. Провайдер, модель, тайм-аут и повторы — из настроек."""

from langchain_google_genai import ChatGoogleGenerativeAI

from supplier_copilot.config import Settings


def chat_model(settings: Settings, model: str | None = None) -> ChatGoogleGenerativeAI:
    if settings.google_api_key is None:
        raise RuntimeError("Не задано GOOGLE_API_KEY")
    if settings.llm_provider != "google":
        raise NotImplementedError(f"Провайдер {settings.llm_provider} ещё не подключён")
    return ChatGoogleGenerativeAI(
        model=model or settings.llm_model,
        api_key=settings.google_api_key.get_secret_value(),
        timeout=settings.llm_timeout_s,
        max_retries=settings.llm_max_retries,
    )
