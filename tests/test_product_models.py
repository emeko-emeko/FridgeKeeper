"""Подбор 3D-модельки продукта по словам в названии."""

from pathlib import Path

import pytest

from core.product_models import DEFAULT_MODEL, MODEL_WORDS, find_product_model
from core.product_names import KNOWN_PRODUCTS


@pytest.mark.parametrize(
    ("name", "model"),
    [
        ("Молоко 3,2%", "milk"),
        ("Йогурт Natige", "yogurt"),
        # важен вид продукта, а не порядок слов
        ("Томатный сок", "juice"),
        ("Йогурт с клубникой", "yogurt"),
        ("Молочный шоколад", "chocolate"),
        ("Молочная каша", "pot"),
        ("Куриный суп", "pot"),
        ("Сгущённое молоко", "tin"),
        ("Томатная паста", "ketchup"),
        # похожие слова
        ("Печень говяжья", "meat"),
        ("Печенье овсяное", "cake"),
        ("Колбаса сырокопчёная", "sausage"),
        ("Масло сливочное", "butter"),
        ("Масло подсолнечное", "oil"),
        ("Watermelon", "melon"),
        ("Cream cheese", "cheese"),
        ("Лимонад", "soda"),
        # окончания и казахский
        ("Огурчики", "cucumber"),
        ("Құрт", "cheese"),
        ("Сүт", "milk"),
        ("Қазы", "sausage"),
        # незнакомое и пустое
        ("Тофу", DEFAULT_MODEL),
        ("123", DEFAULT_MODEL),
        ("", DEFAULT_MODEL),
    ],
)
def test_model_for_name(name, model):
    assert find_product_model(name) == model


def test_every_known_product_has_its_own_model():
    assert [n for n in KNOWN_PRODUCTS if find_product_model(n) == DEFAULT_MODEL] == []


def test_every_model_has_a_picture():
    folder = Path(__file__).parent.parent / "static" / "img" / "products"
    assert {*MODEL_WORDS, DEFAULT_MODEL, "fridge"} == {f.stem for f in folder.glob("*.webp")}
