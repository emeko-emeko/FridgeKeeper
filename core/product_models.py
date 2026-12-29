"""Какая 3D-моделька стоит в холодильнике на /app: подбор по словам в названии.

Ключ модельки = имя файла static/img/products/<ключ>.webp (рендер: scripts/render_app_fridge.py).
Порядок словаря важен: сначала то, во что продукт превращён (сок, йогурт, варенье), потом сырьё.
Поэтому «томатный сок» это сок, а «йогурт с клубникой» это йогурт.

Слово из словаря ищется в начале слова названия, чтобы ловить окончания: «огур» = «огурцы», «огурчики».
Знак = в конце: слово должно совпасть целиком («сок=» не поймает «соковыжималка»).
Знак + внутри: слова должны стоять рядом («томатн+паст»).
"""

import re

from core.product_names import _normalize

DEFAULT_MODEL = "box"

MODEL_WORDS: dict[str, str] = {
    # готовое и сладкое
    "icecream": "морож пломбир балмұздақ эскимо ice+cream icecream gelato sorbet",
    "dumplings": "пельмен вареник манты= хинкал тұшпара dumpling ravioli gyoza",
    "ketchup": "кетчуп томатн+паст соус+томат аджик ketchup tomato+paste",
    "mayo": "майонез горчиц соус тұздық mayo mustard sauce",
    "honey": "мед= меда= медов бал= honey",
    "jam": "варень джем повидл конфитюр тосап jam= marmalade",
    "chocolate": "шоколад конфет батончик нутелл chocolate candy nutella",
    "cake": "торт пирож пирог кекс чизкейк печенье= печенья= печенька= десерт cake pie= cookie cheesecake",
    "tin": "консерв тушен шпрот паштет сгущ canned tinned pate condensed",
    # напитки
    "juice": "сок= сока= соки= морс нектар компот шырын juice compote",
    "soda": "газиров кола= лимонад пиво= пива= квас энергетик cola coca soda beer lemonade",
    "water": "вода= воды= минерал су= water=",
    # молочное и масло
    "yogurt": "йогурт yogurt yoghurt iogurt",
    "curd": "творог творож сырник сүзбе cottage tvorog curd",
    "sourcream": "сметан сливки= сливок= қаймақ каймак sour+cream heavy+cream whipping+cream smetana",
    "kefir": "кефир айран кумыс қымыз шубат шұбат ряженк простокваш тан= катык қатық kefir ayran buttermilk",
    "oil": "подсолн оливков растительн oil=",
    "butter": "масло= масла= сарымай сары+май маргарин butter margarine maslo",
    "cheese": "сыр= сыра= сыры= сырок= сырки= моцарелл брынз пармезан ірімшік курт= құрт cheese mozzarella parmesan",
    "milk": "молоко= молока= сүт= milk moloko",
    # мясо и рыба
    "franks": "сосиск сардельк шпикач frank",
    "sausage": "колбас шұжық ветчин казы= қазы салям бекон пепперони sausage salami pepperoni ham= bacon kolbasa",
    "fish": "рыб балық форел лосос семг сельд скумбри тунец минтай кревет икра= fish salmon trout tuna herring shrimp",
    "pot": "суп= супа= борщ щи= плов палау каша= каши= бешбармак рагу лагман қуырдақ куырдак солянк бульон сорпа soup stew porridge pilaf broth",
    "eggs": "яйц яиц жұмыртқа egg= eggs=",
    "chicken": "куриц курин куры= цыпл индейк окорочк голен тауық chicken turkey",
    "meat": "мясо= мяса= мясн говядин баранин свинин конин фарш стейк котлет шашлык печень= ет= еті= beef pork lamb mutton steak mince meat=",
    "bread": "хлеб батон лаваш лепешк булк булоч баурсак бауырсақ нан= багет тост bread baguette bun= toast loaf",
    # овощи
    "cucumber": "огур қияр cucumber pickle",
    "tomato": "помидор томат қызанақ tomato",
    "broccoli": "броккол брокол broccoli",
    "cabbage": "капуст қырыққабат айсберг cabbage iceberg",
    "carrot": "морков сәбіз carrot",
    "potato": "картоф картош картоп potato",
    "pepper": "перец перц паприк бұрыш pepper paprika",
    "onion": "лук= лука= пияз чеснок сарымсақ onion garlic",
    "mushrooms": "гриб шампиньон вешенк саңырауқұлақ mushroom",
    "greens": "зелень укроп петрушк кинз салат шпинат руккол аскөк greens dill parsley lettuce salad spinach",
    # фрукты и ягоды
    "apple": "яблок яблоч алма= груш алмұрт apple pear=",
    "banana": "банан banana",
    "orange": "апельсин мандарин грейпфрут orange mandarin tangerine grapefruit",
    "lemon": "лимон лайм lemon lime=",
    "grapes": "виноград жүзім grape",
    "melon": "арбуз дын қарбыз қауын watermelon melon",
    "berries": "клубник малин ягод черник вишн черешн смородин құлпынай жидек berr strawberr raspberr blueberr cherr",
}

_WORDS = re.compile(r"[^\W\d_]+")  # любые буквы, включая казахские ә, қ, ү
_RULES = [
    (model, [[_normalize(word) for word in entry.split("+")] for entry in words.split()])
    for model, words in MODEL_WORDS.items()
]


def _matches(token: str, word: str) -> bool:
    return token == word[:-1] if word.endswith("=") else token.startswith(word)


def find_product_model(name: str) -> str:
    """Ключ модельки для названия продукта. Незнакомое название получает нейтральный контейнер."""
    tokens = _WORDS.findall(_normalize(name))
    for model, entries in _RULES:
        for entry in entries:
            for i in range(len(tokens) - len(entry) + 1):
                if all(_matches(token, word) for token, word in zip(tokens[i:], entry)):
                    return model
    return DEFAULT_MODEL
