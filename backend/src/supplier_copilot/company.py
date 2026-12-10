"""Профіль компанії клієнта (data/<набір>/company.yaml): валюта, ставка ПДВ, мова документів, об'єкти.

Усе, що відрізняє одного клієнта від іншого, береться звідси, а не з коду.
"""

from functools import lru_cache

from supplier_copilot.config import DATA_ROOT
from supplier_copilot.datagen.loader import load_dataset
from supplier_copilot.datagen.models import Company, Dataset


@lru_cache
def dataset_files(dataset: str) -> Dataset:
    """Довідники набору з YAML (компанія, товари зі ставками ПДВ, постачальники)."""
    return load_dataset(DATA_ROOT / dataset)


def company_profile(dataset: str) -> Company:
    return dataset_files(dataset).company
