"""«Фото» накладной: страница PDF → картинка, как будто её сфотографировали телефоном на столе."""

from __future__ import annotations

import random
from pathlib import Path

import pdfplumber
from PIL import Image, ImageChops, ImageFilter


def photo_from_pdf(pdf_path: Path, out_path: Path, rng: random.Random) -> None:
    with pdfplumber.open(pdf_path) as doc:
        page = doc.pages[0].to_image(resolution=130).original.convert("RGB")

    # Бумага немного темнее и теплее белого
    paper = Image.new("RGB", page.size, (244, 240, 230))
    page = ImageChops.multiply(page, paper)

    # Стол вокруг листа и небольшой наклон
    margin = 60
    desk_color = (rng.randint(95, 125), rng.randint(80, 100), rng.randint(60, 80))
    desk = Image.new("RGB", (page.width + 2 * margin, page.height + 2 * margin), desk_color)
    desk.paste(page, (margin, margin))
    angle = rng.uniform(-4.0, 4.0)
    photo = desk.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=desk_color)

    # Неравномерный свет: тень от руки/телефона с одной стороны
    gradient = Image.linear_gradient("L").resize(photo.size)
    if rng.random() < 0.5:
        gradient = gradient.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    shade = gradient.point(lambda v: 150 + v * 105 // 255)
    photo = ImageChops.multiply(photo, Image.merge("RGB", (shade, shade, shade)))

    # Шум сенсора (воспроизводимый: из нашего генератора случайных чисел)
    small = (photo.width // 2, photo.height // 2)
    noise = Image.frombytes("L", small, rng.randbytes(small[0] * small[1])).resize(photo.size)
    noise = noise.point(lambda v: 128 + (v - 128) // 6)
    photo = ImageChops.add(
        ImageChops.subtract(photo, Image.new("RGB", photo.size, (8, 8, 8))),
        Image.merge("RGB", (noise, noise, noise)),
        offset=-120,
    )

    photo = photo.filter(ImageFilter.GaussianBlur(0.7))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    photo.save(out_path, "JPEG", quality=72, optimize=True)
