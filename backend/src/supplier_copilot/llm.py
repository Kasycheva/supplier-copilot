"""Єдине місце, де створюються модель і ембединги. Провайдер, моделі, тайм-аут, повтори — з налаштувань."""

import asyncio
import re
import threading
import time
from collections import deque

from langchain_core.rate_limiters import BaseRateLimiter
from langchain_google_genai import ChatGoogleGenerativeAI

from supplier_copilot.config import Settings

EMBEDDING_DIM = 768  # збігається з vector(768) у міграції 005
EMBED_BATCH = 40
# Безкоштовний тариф: 100 текстів на хвилину на gemini-embedding-2 (кожен текст у запиті рахується окремо).
# Тримаємо запас, щоб не впиратися в ліміт.
EMBED_PER_MINUTE = 90
_sent: deque[tuple[float, int]] = deque()  # (час надсилання, скільки текстів)


def _wait_for_quota(count: int) -> None:
    """Чекає, доки за останні 60 с надіслано менше EMBED_PER_MINUTE текстів."""
    while True:
        now = time.monotonic()
        while _sent and now - _sent[0][0] > 60:
            _sent.popleft()
        if sum(n for _, n in _sent) + count <= EMBED_PER_MINUTE:
            _sent.append((now, count))
            return
        time.sleep(max(0.5, 60 - (now - _sent[0][0])))


def chat_model(settings: Settings, model: str | None = None) -> ChatGoogleGenerativeAI:
    if settings.google_api_key is None:
        raise RuntimeError("Не задано GOOGLE_API_KEY")
    if settings.llm_provider != "google":
        raise NotImplementedError(f"Провайдер {settings.llm_provider} ще не підключено")
    name = model or settings.llm_model
    rpm = settings.llm_rpm if name == settings.llm_model else settings.llm_extract_rpm
    return ChatGoogleGenerativeAI(
        model=name,
        api_key=settings.google_api_key.get_secret_value(),
        timeout=settings.llm_timeout_s,
        max_retries=settings.llm_max_retries,
        rate_limiter=_limiter(name, rpm),
    )


class SlidingWindowLimiter(BaseRateLimiter):
    """Не більше N запитів за будь-які 60 секунд.

    Стандартний InMemoryRateLimiter стартує з порожнім «запасом» і змушує чекати навіть перед першим
    запитом (при 4 на хвилину — 15 с). Тут перші N запитів ідуть одразу, чекаємо лише коли ліміт вичерпано.
    """

    def __init__(self, per_minute: int):
        self.per_minute = per_minute
        self._times: deque[float] = deque()
        self._lock = threading.Lock()

    def acquire(self, *, blocking: bool = True) -> bool:
        while True:
            with self._lock:
                now = time.monotonic()
                while self._times and now - self._times[0] >= 60:
                    self._times.popleft()
                if len(self._times) < self.per_minute:
                    self._times.append(now)
                    return True
                wait = 60 - (now - self._times[0])
            if not blocking:
                return False
            time.sleep(max(0.2, wait))

    async def aacquire(self, *, blocking: bool = True) -> bool:
        return await asyncio.to_thread(self.acquire, blocking=blocking)


_limiters: dict[str, SlidingWindowLimiter] = {}


def _limiter(model: str, per_minute: int) -> SlidingWindowLimiter:
    """Один обмежувач на модель на весь процес: запити не частіше за ліміт безкоштовного тарифу."""
    if model not in _limiters:
        _limiters[model] = SlidingWindowLimiter(per_minute)
    return _limiters[model]


# ---------- ембединги (gemini-embedding-2) ----------
# За документацією Google: у gemini-embedding-2 немає параметра task_type — задача пишеться в тексті;
# кілька текстів в одному запиті треба загортати в окремі Content, інакше повернеться ОДИН спільний вектор.


def document_text(text: str, title: str | None = None) -> str:
    return f"title: {title or 'none'} | text: {text}"


def query_text(question: str) -> str:
    return f"task: question answering | query: {question}"


def embed(texts: list[str], settings: Settings) -> list[list[float]]:
    """Відбиток змісту для кожного тексту (768 чисел). Тексти вже оформлені document_text / query_text."""
    from google import genai
    from google.genai import errors, types

    if settings.google_api_key is None:
        raise RuntimeError("Не задано GOOGLE_API_KEY")
    client = genai.Client(api_key=settings.google_api_key.get_secret_value())
    vectors: list[list[float]] = []
    for start in range(0, len(texts), EMBED_BATCH):
        batch = texts[start : start + EMBED_BATCH]
        for attempt in range(3):
            _wait_for_quota(len(batch))
            try:
                result = client.models.embed_content(
                    model=settings.embedding_model,
                    contents=[types.Content(parts=[types.Part.from_text(text=t)]) for t in batch],
                    config=types.EmbedContentConfig(output_dimensionality=EMBEDDING_DIM),
                )
                break
            except errors.ClientError as e:
                if e.code != 429 or attempt == 2:
                    raise
                # Google сам каже, скільки зачекати: «Please retry in 43.25s»
                delay = re.search(r"retry in ([\d.]+)s", str(e))
                time.sleep(float(delay.group(1)) + 1 if delay else 60)
        vectors.extend(e.values for e in result.embeddings)
    if len(vectors) != len(texts):
        raise RuntimeError(f"Очікувалося {len(texts)} векторів, отримано {len(vectors)}")
    return vectors
