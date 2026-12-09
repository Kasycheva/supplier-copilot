"""Читання довідників набору даних (data/<набір>/*.yaml) і перевірка зв'язків між ними."""

from pathlib import Path

import yaml

from supplier_copilot.datagen.models import Catalog, Company, Dataset, Scenario, Supplier


def _read(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_dataset(folder: Path) -> Dataset:
    dataset = Dataset(
        company=Company.model_validate(_read(folder / "company.yaml")),
        catalog=Catalog.model_validate(_read(folder / "catalog.yaml")),
        suppliers=[Supplier.model_validate(s) for s in _read(folder / "suppliers.yaml")["suppliers"]],
        scenarios=[Scenario.model_validate(s) for s in _read(folder / "scenarios.yaml")["discrepancies"]],
    )
    _check_references(dataset)
    return dataset


def _check_references(ds: Dataset) -> None:
    """Усі коди, на які посилаються файли, мають існувати. Помилку краще побачити одразу."""
    groups = {g.code for c in ds.catalog.categories for g in c.groups}
    products = {p.code for p in ds.catalog.products}
    suppliers = {s.code for s in ds.suppliers}
    locations = {loc.code for loc in ds.company.locations}
    errors: list[str] = []

    for p in ds.catalog.products:
        if p.group not in groups:
            errors.append(f"товар {p.code}: немає групи {p.group}")
    for s in ds.suppliers:
        for item in s.spec:
            if item.product not in products:
                errors.append(f"постачальник {s.code}: немає товару {item.product}")
        for n in s.price_notices:
            if n.product not in products:
                errors.append(f"постачальник {s.code}: повідомлення про ціну на невідомий товар {n.product}")
    for sc in ds.scenarios:
        if sc.supplier not in suppliers:
            errors.append(f"сценарій {sc.id}: немає постачальника {sc.supplier}")
        for loc in sc.locations:
            if loc not in locations:
                errors.append(f"сценарій {sc.id}: немає об'єкта {loc}")
        for code in (sc.product, sc.actual_product):
            if code and code not in products:
                errors.append(f"сценарій {sc.id}: немає товару {code}")
    if errors:
        raise ValueError("Помилки в довідниках:\n" + "\n".join(errors))
