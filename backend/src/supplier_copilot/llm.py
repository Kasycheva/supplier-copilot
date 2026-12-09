"""Единственное место, где создаются модель и эмбеддинги. Провайдер, модели, тайм-аут, повторы — из настроек."""

import asyncio
import re
import threading
import time
from collections import deque

from langchain_core.rate_limiters import BaseRateLimiter
from langchain_google_genai import ChatGoogleGenerativeAI

from supplier_copilot.config import Settings

EMBEDDING_DIM = 768  # совпадает с vector(768) в миграции 005
EMBED_BATCH = 40
# Бесплатный тариф: 100 текстов в минуту на gemini-embedding-2 (каждый текст в запросе считается отдельно).
# Держим запас, чтобы не упираться в лимит.
EMBED_PER_MINUTE = 90
_sent: deque[tuple[float, int]] = deque()  # (время отправки, сколько текстов)


def _wait_for_quota(count: int) -> None:
    """Ждёт, пока за последние 60 с отправлено меньше EMBED_PER_MINUTE текстов."""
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
        raise NotImplementedError(f"Провайдер {settings.llm_provider} ещё не подключён")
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
    """Не больше N запросов за любые 60 секунд.

    Стандартный InMemoryRateLimiter стартует с пустым «запасом» и заставляет ждать даже перед первым
    запросом (при 4 в минуту — 15 с). Здесь первые N запросов идут сразу, ждём только при исчерпании лимита.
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
    """Один ограничитель на модель на весь процесс: запросы не чаще лимита бесплатного тарифа."""
    if model not in _limiters:
        _limiters[model] = SlidingWindowLimiter(per_minute)
    return _limiters[model]


# ---------- эмбеддинги (gemini-embedding-2) ----------
# По документации Google: у gemini-embedding-2 нет параметра task_type — задача пишется в тексте;
# несколько текстов в одном запросе нужно оборачивать в отдельные Content, иначе вернётся ОДИН общий вектор.


def document_text(text: str, title: str | None = None) -> str:
    return f"title: {title or 'none'} | text: {text}"


def query_text(question: str) -> str:
    return f"task: question answering | query: {question}"


def embed(texts: list[str], settings: Settings) -> list[list[float]]:
    """Отпечаток смысла для каждого текста (768 чисел). Тексты уже оформлены document_text / query_text."""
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
                # Google сам говорит, сколько подождать: «Please retry in 43.25s»
                delay = re.search(r"retry in ([\d.]+)s", str(e))
                time.sleep(float(delay.group(1)) + 1 if delay else 60)
        vectors.extend(e.values for e in result.embeddings)
    if len(vectors) != len(texts):
        raise RuntimeError(f"Ожидалось {len(texts)} векторов, получено {len(vectors)}")
    return vectors
