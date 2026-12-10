"""Готові відповіді на приклади запитань для публічної версії.

Відвідувач одним кліком ставить приклад (data/<набір>/questions.yaml, `example: true`) і отримує відповідь,
яку агент уже дав і яку перевірено за еталоном (`python -m supplier_copilot.agent snapshot <набір>`).
Модель при цьому не викликається, ліміт запитань не витрачається, відповідь не залежить від безкоштовної квоти.
Власні запитання відвідувача, як і раніше, йдуть до агента.

Файл data/<набір>/generated/answers.json лежить у репозиторії поруч із документами: це дані, а не стан сервера.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache

from supplier_copilot.agent.service import AgentReply
from supplier_copilot.config import DATA_ROOT


def normalize(question: str) -> str:
    """Той самий приклад із зайвими пробілами чи іншим регістром — той самий ключ."""
    return re.sub(r"\s+", " ", question).strip().casefold()


def path(dataset: str):
    return DATA_ROOT / dataset / "generated" / "answers.json"


@lru_cache
def _load(dataset: str) -> dict[str, AgentReply]:
    file = path(dataset)
    if not file.exists():
        return {}
    raw = json.loads(file.read_text(encoding="utf-8"))
    return {normalize(q): AgentReply.model_validate(r) for q, r in raw.items()}


def canned_reply(dataset: str, question: str) -> AgentReply | None:
    return _load(dataset).get(normalize(question))
