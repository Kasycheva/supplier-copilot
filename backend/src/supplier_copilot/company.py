"""Профіль компанії клієнта (data/<набір>/company.yaml): валюта, ставка ПДВ, об'єкти.

Усе, що відрізняє одного клієнта від іншого, береться звідси, а не з коду.
"""

from decimal import Decimal
from functools import lru_cache

from supplier_copilot.datagen.loader import load_dataset
from supplier_copilot.datagen.models import Company
from supplier_copilot.db.admin import DATA_ROOT


@lru_cache
def company_profile(dataset: str) -> Company:
    return load_dataset(DATA_ROOT / dataset).company


def vat_rate(dataset: str) -> Decimal:
    return company_profile(dataset).vat_rate
