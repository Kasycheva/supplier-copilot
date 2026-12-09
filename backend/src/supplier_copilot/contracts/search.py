"""Пошук за змістом у пунктах договорів (retrieval у RAG).

Запитання → відбиток змісту (ембединг) → база знаходить пункти з найближчими відбитками
(косинусна відстань, оператор <=> з pgvector, індекс HNSW).

Фільтри — звичайним SQL: постачальник і дата (чинна редакція). Так агент не процитує
пункт зі старої редакції, коли питають про сьогодні.
"""

from __future__ import annotations

from datetime import date

import psycopg
from pydantic import BaseModel

from supplier_copilot.config import Settings
from supplier_copilot.contracts.repository import vector_literal
from supplier_copilot.llm import embed, query_text


class ClauseHit(BaseModel):
    supplier_code: str
    supplier_name: str
    contract_number: str
    version: int
    effective_from: date
    effective_to: date | None
    clause_no: str
    section: str
    body: str
    similarity: float  # 1 — той самий зміст, 0 — нічого спільного


def search_clauses(
    conn: psycopg.Connection,
    question: str,
    settings: Settings,
    *,
    supplier_code: str | None = None,
    on_date: date | None = None,
    all_versions: bool = False,
    limit: int = 5,
) -> list[ClauseHit]:
    """Пункти договорів, найближчі за змістом до запитання.

    on_date — яка редакція потрібна (за замовчуванням сьогоднішня); all_versions=True — шукати в усіх редакціях.
    """
    vector = vector_literal(embed([query_text(question)], settings)[0])
    on_date = on_date or date.today()
    rows = conn.execute(
        """
        SELECT s.code, s.name, c.number, c.version, c.effective_from, c.effective_to,
               cl.clause_no, cl.section, cl.body, 1 - (cl.embedding <=> %(v)s::vector) AS similarity
        FROM core.contract_clauses cl
        JOIN core.contracts c ON c.id = cl.contract_id
        JOIN core.suppliers s ON s.id = c.supplier_id
        WHERE cl.embedding_model = %(model)s
          AND (%(supplier)s::text IS NULL OR s.code = %(supplier)s)
          AND (%(all)s OR (c.effective_from <= %(on)s AND (c.effective_to IS NULL OR c.effective_to >= %(on)s)))
        ORDER BY cl.embedding <=> %(v)s::vector
        LIMIT %(limit)s
        """,
        {
            "v": vector,
            "model": settings.embedding_model,
            "supplier": supplier_code,
            "all": all_versions,
            "on": on_date,
            "limit": limit,
        },
    ).fetchall()
    return [
        ClauseHit(
            supplier_code=r[0],
            supplier_name=r[1],
            contract_number=r[2],
            version=r[3],
            effective_from=r[4],
            effective_to=r[5],
            clause_no=r[6],
            section=r[7],
            body=r[8],
            similarity=round(float(r[9]), 3),
        )
        for r in rows
    ]
