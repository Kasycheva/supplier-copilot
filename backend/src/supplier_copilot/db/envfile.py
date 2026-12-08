"""Запись значений в backend/.env без вывода на экран.

Существующие строки с тем же ключом заменяются, остальные строки файла не трогаем.
"""

from pathlib import Path


def set_env_values(path: Path, values: dict[str, str]) -> None:
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    remaining = dict(values)
    result = []
    for line in lines:
        key = line.split("=", 1)[0].strip()
        if key in remaining:
            result.append(f"{key}={remaining.pop(key)}")
        else:
            result.append(line)
    result.extend(f"{key}={value}" for key, value in remaining.items())
    path.write_text("\n".join(result) + "\n", encoding="utf-8", newline="\n")
