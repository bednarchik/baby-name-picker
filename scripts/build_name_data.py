#!/usr/bin/env python3
"""Build a local baby-name analysis dataset and static dashboard.

The script intentionally keeps all dependencies in the Python standard library.
It pulls current public data from the Russian EGR ZAGS portal and a GitHub
mirror of SSA baby-name ranks, then generates CSV files, JSON data, and static
HTML dashboards.
"""

from __future__ import annotations

import csv
import html
import json
import math
import os
import re
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from name_enrichment import (
    MEANING_SOURCE_CATALOG,
    culture_for_ru_name,
    international_seed_rows,
    meaning_details_for_name,
    passport_transliterate,
    rough_latin_to_ru,
)


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
SOURCE_TXT = ROOT / "имена-2026.txt"
INDEX_HTML = ROOT / "index.html"
MOBILE_HTML = ROOT / "mobile.html"
MOBILE_SHARE_HTML = ROOT / "mobile-share.html"

ZAGS_API = "https://zags.nalog.gov.ru/api"
ZAGS_FIRSTNAMES = f"{ZAGS_API}/nameselect/firstnames"
ZAGS_BIRTH_NAMES = f"{ZAGS_API}/analytics/birth_names"
ZAGS_UPDATE_DATE = f"{ZAGS_API}/analytics/update_date"
SSA_GITHUB_RAW = "https://raw.githubusercontent.com/aruljohn/popular-baby-names/master"

USER_AGENT = "SecondSonNameAnalysis/1.0"


CYRILLIC_RE = re.compile(r"^[А-ЯЁа-яё -]+$")
SINGLE_CYRILLIC_RE = re.compile(r"^[А-ЯЁа-яё]+$")
VOWELS = set("аеёиоуыэюяАЕЁИОУЫЭЮЯ")


SLAVIC_ROOT_NAMES = {
    "Бажен",
    "Белогор",
    "Богдан",
    "Боголюб",
    "Борис",
    "Борислав",
    "Боян",
    "Братислав",
    "Бронислав",
    "Будимир",
    "Вадим",
    "Велимир",
    "Владимир",
    "Владислав",
    "Воислав",
    "Всеволод",
    "Вячеслав",
    "Глеб",
    "Гордей",
    "Гостомысл",
    "Добрыня",
    "Добромир",
    "Златомир",
    "Изяслав",
    "Казимир",
    "Любим",
    "Любомир",
    "Мечеслав",
    "Милан",
    "Милослав",
    "Мир",
    "Мирон",
    "Мирослав",
    "Мстислав",
    "Пересвет",
    "Радимир",
    "Радислав",
    "Радомир",
    "Ратибор",
    "Ратмир",
    "Родион",
    "Ростислав",
    "Руслан",
    "Святогор",
    "Святослав",
    "Станислав",
    "Твердислав",
    "Яромир",
    "Ярополк",
    "Ярослав",
}


TRADITIONAL_RUSSIAN_NAMES = {
    "Авдей",
    "Аверьян",
    "Агафон",
    "Аким",
    "Алексей",
    "Анатолий",
    "Андрей",
    "Антон",
    "Аркадий",
    "Арсений",
    "Артем",
    "Артём",
    "Афанасий",
    "Валентин",
    "Валерий",
    "Варфоломей",
    "Василий",
    "Венедикт",
    "Вениамин",
    "Викентий",
    "Виктор",
    "Виссарион",
    "Виталий",
    "Гавриил",
    "Галактион",
    "Геннадий",
    "Георгий",
    "Герасим",
    "Герман",
    "Григорий",
    "Давид",
    "Даниил",
    "Демид",
    "Демьян",
    "Денис",
    "Дмитрий",
    "Евгений",
    "Егор",
    "Елисей",
    "Емельян",
    "Еремей",
    "Ермолай",
    "Ефим",
    "Захар",
    "Игнат",
    "Игорь",
    "Илья",
    "Иннокентий",
    "Иосиф",
    "Ипат",
    "Ираклий",
    "Иван",
    "Кирилл",
    "Климент",
    "Клим",
    "Кондрат",
    "Константин",
    "Корней",
    "Кузьма",
    "Лавр",
    "Лазарь",
    "Лев",
    "Леонтий",
    "Лука",
    "Макар",
    "Максим",
    "Марк",
    "Матвей",
    "Мирон",
    "Митрофан",
    "Назар",
    "Нестор",
    "Никанор",
    "Никита",
    "Николай",
    "Олег",
    "Онисим",
    "Остап",
    "Павел",
    "Петр",
    "Пётр",
    "Платон",
    "Прохор",
    "Роман",
    "Савва",
    "Савелий",
    "Самсон",
    "Семен",
    "Семён",
    "Сергей",
    "Степан",
    "Тарас",
    "Тимофей",
    "Тихон",
    "Трифон",
    "Трофим",
    "Фаддей",
    "Федор",
    "Фёдор",
    "Федот",
    "Феликс",
    "Филипп",
    "Фома",
    "Юрий",
    "Яков",
}


EXOTIC_MARKERS = (
    "абдул",
    "абд",
    "ахм",
    "бай",
    "бек",
    "бул",
    "габд",
    "гаджи",
    "дин",
    "заде",
    "кул",
    "мамед",
    "мух",
    "оглы",
    "салах",
    "улла",
    "хан",
    "шах",
)

TEASE_OR_CONFUSION_MARKERS = {
    "Адольф": "историческая ассоциация",
    "Акакий": "школьные ассоциации",
    "Вилен": "советская аббревиатура",
    "Владлен": "советская аббревиатура",
    "Гамлет": "театральная ассоциация",
    "Емеля": "сказочная ассоциация",
    "Ленар": "советская аббревиатура",
    "Ленин": "политическая ассоциация",
    "Мэлс": "советская аббревиатура",
    "Рэм": "советская аббревиатура",
    "Эльбрус": "географическая ассоциация",
}

NAME_RISK_WATCHLIST = {
    "Акакий": (
        86,
        "сильная школьная и литературная ассоциация; имя почти всегда потребует защиты контекста",
    ),
    "Адольф": (
        95,
        "тяжелая историческая ассоциация, которая будет работать сильнее значения имени",
    ),
    "Гамлет": (
        70,
        "очень узнаваемая литературная роль; имя может звучать как образ, а не как повседневное обращение",
    ),
    "Геннадий": (
        45,
        "короткая форма Гена имеет сильные мульт- и школьные ассоциации; риск зависит от окружения",
    ),
    "Емеля": (
        72,
        "сказочный образ может перетянуть имя в прозвище",
    ),
    "Лавр": (
        38,
        "проверить короткую форму Лаврик и бытовые созвучия вроде Лавр/лаваш; риск умеренный, не критичный",
    ),
    "Лаврентий": (
        52,
        "длинное имя с вероятной короткой формой Лавр/Лаврик; отдельно проверить бытовые рифмы",
    ),
    "Луна": (
        47,
        "имя совпадает с обычным словом; в школе это может стать основой для простых шуток",
    ),
    "Май": (
        45,
        "имя совпадает с названием месяца; может звучать как слово, а не только как имя",
    ),
    "Мир": (
        43,
        "слишком короткое имя-слово; важно проверить сочетание с фамилией и обращение в классе",
    ),
}

WORD_LIKE_NAMES = {
    "Баян": "совпадает с бытовым/мемным словом",
    "Воля": "совпадает с обычным словом",
    "Заря": "совпадает с обычным словом",
    "Искра": "совпадает с обычным словом",
    "Луна": "совпадает с обычным словом",
    "Май": "совпадает с названием месяца",
    "Мир": "совпадает с обычным словом",
    "Платина": "звучит как материал/брендовая ассоциация",
    "Рада": "совпадает с кратким прилагательным/словом",
}

COUNTRY_CONTEXTS = [
    "Россия",
    "США",
    "Германия",
    "Франция",
    "Великобритания",
    "Испания",
    "Италия",
    "Португалия",
    "Бразилия",
    "Мексика",
    "Аргентина",
    "Чили",
    "Япония",
    "Корея",
    "Китай",
    "Индия",
    "Арабский мир",
    "Международный контекст",
]

COUNTRY_CULTURE_MATCHES = {
    "Россия": ("Россия", "славян", "православ", "русск"),
    "США": ("Англосфера", "английск", "американ"),
    "Германия": ("герман", "немец", "германская", "скандинав"),
    "Франция": ("Франция", "француз"),
    "Великобритания": ("Англосфера", "английск", "британ"),
    "Испания": ("испан", "баск"),
    "Италия": ("итальян"),
    "Португалия": ("португ"),
    "Бразилия": ("португ", "латиноамерикан"),
    "Мексика": ("испан", "латиноамерикан"),
    "Аргентина": ("испан", "латиноамерикан"),
    "Чили": ("испан", "латиноамерикан"),
    "Япония": ("япон"),
    "Корея": ("корей"),
    "Китай": ("китай"),
    "Индия": ("индий"),
    "Арабский мир": ("араб", "мусульман", "персид"),
}

HISTORICAL_NAME_CONTEXTS = {
    "адольф": {
        "score": 0,
        "cap": 12,
        "countries": COUNTRY_CONTEXTS,
        "note": "тяжелая глобальная ассоциация с Адольфом Гитлером; значение имени не компенсирует исторический контекст",
    },
    "adolf": {
        "score": 0,
        "cap": 12,
        "countries": COUNTRY_CONTEXTS,
        "note": "тяжелая глобальная ассоциация с Adolf Hitler; имя небезопасно в большинстве стран",
    },
    "ленин": {
        "score": 8,
        "cap": 22,
        "countries": COUNTRY_CONTEXTS,
        "note": "сильная политическая ассоциация, имя будет восприниматься как идеологический знак",
    },
    "иуда": {
        "score": 6,
        "cap": 20,
        "countries": COUNTRY_CONTEXTS,
        "note": "устойчивая негативная религиозно-культурная ассоциация",
    },
    "каин": {
        "score": 18,
        "cap": 35,
        "countries": COUNTRY_CONTEXTS,
        "note": "тяжелая библейская ассоциация; риск зависит от страны и религиозной среды",
    },
}

PUBLIC_FIGURE_CONTEXTS = {
    "адольф": "Adolf Hitler",
    "adolf": "Adolf Hitler",
    "ленин": "Владимир Ленин / политический символ",
    "владлен": "советская аббревиатура от Владимир Ленин",
    "вилен": "советская аббревиатура от Владимир Ильич Ленин",
    "мэлс": "советская идеологическая аббревиатура",
}

RHYME_SENSITIVE_ENDINGS = {
    "аша": "открытая концовка -аша легко превращается в детскую рифму",
    "иша": "открытая концовка -иша легко превращается в детскую рифму",
    "еша": "открытая концовка -еша легко превращается в детскую рифму",
    "юша": "открытая концовка -юша легко превращается в детскую рифму",
    "ка": "концовка -ка часто дает простые школьные рифмы и уменьшительные прозвища",
    "ша": "концовка -ша часто воспринимается как разговорная короткая форма",
    "ик": "концовка -ик может звучать как уменьшительное прозвище",
    "он": "звонкая концовка -он легко рифмуется; стоит прогнать вслух с фамилией",
    "ан": "звонкая концовка -ан легко рифмуется; стоит прогнать вслух с фамилией",
}

NAME_RISK_RESEARCH_SOURCES = [
    {
        "id": "crozier-dimmock-1999",
        "type": "study",
        "title": "Name-calling and nicknames in a sample of primary school children",
        "url": "https://openurl.ebsco.com/contentitem/gcd:24646651",
        "takeaway_ru": "обзывания и нежелательные прозвища в начальной школе распространены и могут задевать идентичность ребенка",
        "applied_to": "общий школьный риск, прозвища, рифмы",
    },
    {
        "id": "crozier-skliopidou-2002",
        "type": "study",
        "title": "Adult recollections of name-calling at school",
        "url": "https://www.tandfonline.com/doi/abs/10.1080/01443410120101288",
        "takeaway_ru": "в воспоминаниях взрослых часто встречалась игра с собственным именем, а болезненные прозвища могли связываться с более широкой травлей",
        "applied_to": "игра слов, рифмы, устойчивые клички",
    },
    {
        "id": "ntu-say-my-name",
        "type": "study",
        "title": "Say My Name / Nottingham Trent University",
        "url": "https://www.ntu.ac.uk/research/groups-and-centres/projects/say-my-name-experiences-and-impacts-of-pronunciation-of-names-in-higher-education-in-contexts-of-culturally-diverse-student-identities",
        "takeaway_ru": "систематическое искажение имени связано с мотивацией, принадлежностью и ощущением видимости в группе",
        "applied_to": "трудность произношения, культурная дистанция, международные имена",
    },
    {
        "id": "anderson-clark-2008",
        "type": "study",
        "title": "The Relationship Between First Names and Teacher Expectations for Achievement Motivation",
        "url": "https://journals.sagepub.com/doi/10.1177/0261927X07309514",
        "takeaway_ru": "имена могут запускать социальные стереотипы у взрослых; это не про судьбу, а про восприятие",
        "applied_to": "социальная читаемость имени",
    },
    {
        "id": "reddit-teachers-rhyme",
        "type": "forum",
        "title": "r/Teachers: discussion about weird names and bullying",
        "url": "https://www.reddit.com/r/Teachers/comments/skhnom/do_kids_still_get_bullied_because_of_weird_names/",
        "takeaway_ru": "учителя и участники часто считают, что само имя не причина травли, но плохая рифма или грязное созвучие быстро становится поводом",
        "applied_to": "рифменный аудит и проверка коротких форм",
    },
    {
        "id": "babyblog-russia-naming",
        "type": "forum",
        "title": "Babyblog: дразнилки по поводу имени",
        "url": "https://www.babyblog.ru/community/naming/post/3056820",
        "takeaway_ru": "в российских обсуждениях повторяется мысль, что разнообразие имен стало нормальнее, но отдельные созвучия вроде Лавр/лаваш все равно всплывают",
        "applied_to": "русская школьная среда, бытовые рифмы",
    },
    {
        "id": "7ya-russia-nicknames",
        "type": "forum",
        "title": "7ya: имена и дразнилки",
        "url": "https://conf.7ya.ru/fulltext-thread.aspx?cnf=misc&trd=241576",
        "takeaway_ru": "участники часто вспоминают, что прозвища появлялись не только из имени, но из фамилии, внешности, поведения и общего контекста",
        "applied_to": "не переоценивать имя как единственную причину",
    },
    {
        "id": "reddit-rus-unusual-name",
        "type": "forum",
        "title": "r/rusAskReddit: опыт необычного имени в Москве",
        "url": "https://www.reddit.com/r/rusAskReddit/comments/19aintm/",
        "takeaway_ru": "необычное для локальной культуры имя может вызывать постоянные вопросы, неверие и искажения",
        "applied_to": "культурная дистанция и международные имена в России",
    },
]

EDITORIAL_NAME_NOTES = {
    "Яромир": "славянский корень, редкое, хорошо отделяется от сверхпопулярных славянских форм",
    "Добрыня": "русский сказочно-былинный пласт, теплое звучание",
    "Радомир": "славянский корень, мягче и реже Ярослава/Мирослава",
    "Лавр": "короткое, строгое, редкое; требует проверки полного ФИО",
    "Фаддей": "старое православное, редкое, звучит взросло",
    "Остап": "западнорусская/украинская традиция, короткое и ясное",
    "Прохор": "старое русское в быту имя, редкое без экзотики",
    "Клим": "короткое, русифицированная форма Климент",
    "Лазарь": "старое библейское имя, редкое и узнаваемое",
    "Аким": "короткое традиционное, редкое в детской среде",
}


@dataclass
class NameRecord:
    name: str
    gender_code: str
    gender_name: str
    zags_rank: int
    source: str


def get_url(url: str, *, retries: int = 3, timeout: int = 40) -> bytes:
    command = [
        "curl",
        "-fsSL",
        "--compressed",
        "--max-time",
        str(timeout),
        "--retry",
        str(max(0, retries - 1)),
        "-A",
        USER_AGENT,
        url,
    ]
    result = subprocess.run(command, capture_output=True)
    if result.returncode == 0:
        return result.stdout
    stderr = result.stderr.decode("utf-8", errors="replace").strip()
    raise RuntimeError(f"Could not fetch {url}: curl exit {result.returncode}: {stderr}")


def get_json(url: str) -> Any:
    return json.loads(get_url(url).decode("utf-8"))


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load_cached_zags_records(gender_code: str) -> list[NameRecord]:
    cache_path = DATA_DIR / "zags_firstnames_2026.csv"
    rows = [row for row in read_csv_rows(cache_path) if row.get("gender_code") == gender_code]
    if not rows:
        raise RuntimeError(f"No cached ZAGS rows for {gender_code} in {cache_path}")
    return [
        NameRecord(
            name=row["name"].strip(),
            gender_code=row["gender_code"],
            gender_name=row["gender_name"],
            zags_rank=int(row["zags_gender_rank"]),
            source="EGR_ZAGS_API_CACHE",
        )
        for row in rows
    ]


def load_cached_birth_rows() -> list[dict[str, Any]]:
    rows = read_csv_rows(DATA_DIR / "birth_name_top5_russia_moscow_2021_2026.csv")
    if not rows:
        raise RuntimeError("No cached Russian birth-name rows")
    return rows


def load_cached_usa_rows() -> list[dict[str, Any]]:
    rows = read_csv_rows(DATA_DIR / "usa_ssa_boy_top1000_1926_2024.csv")
    if not rows:
        raise RuntimeError("No cached USA SSA rows")
    for row in rows:
        row["year"] = int(row["year"])
        row["rank"] = int(row["rank"])
    return rows


def load_cached_update_date() -> str:
    metadata_path = DATA_DIR / "metadata.json"
    if metadata_path.exists():
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        if metadata.get("zags_update_date"):
            return str(metadata["zags_update_date"])
    return "cached"


def parse_source_txt(path: Path) -> tuple[list[dict[str, Any]], int | None]:
    if not path.exists():
        return [], None

    lines = [line.strip() for line in path.read_text(encoding="utf-8-sig").splitlines()]
    declared_count: int | None = None
    for index, line in enumerate(lines):
        if line == "Количество имен:":
            for next_line in lines[index + 1 : index + 6]:
                digits = re.sub(r"\D", "", next_line)
                if digits:
                    declared_count = int(digits)
                    break
            break

    start = None
    for index, line in enumerate(lines):
        if line == "select-indicator" and index > 0 and lines[index - 1] == "Избранное":
            start = index + 1
            break
    if start is None:
        return [], declared_count

    rows: list[dict[str, Any]] = []
    i = start
    overall_rank = 0
    male_rank = 0
    female_rank = 0
    while i + 2 < len(lines):
        name, gender, favorite = lines[i], lines[i + 1], lines[i + 2]
        if gender not in {"Мужской", "Женский"} or favorite != "избранное" or not name:
            break
        overall_rank += 1
        if gender == "Мужской":
            male_rank += 1
            gender_code = "M"
            gender_rank = male_rank
        else:
            female_rank += 1
            gender_code = "F"
            gender_rank = female_rank
        rows.append(
            {
                "name": name,
                "gender_code": gender_code,
                "gender_name": gender,
                "txt_overall_rank": overall_rank,
                "txt_gender_rank": gender_rank,
            }
        )
        i += 3
    return rows, declared_count


def fetch_zags_firstnames(gender_code: str) -> list[NameRecord]:
    query = urllib.parse.urlencode(
        {
            "search": "",
            "favorite": "false",
            "gender": gender_code,
            "page": 1,
            "size": 10000,
            "clearfavorites": "false",
            "sort": "p",
        }
    )
    data = get_json(f"{ZAGS_FIRSTNAMES}?{query}")
    names = data["firstNames"]
    if len(names) != data["firstNamesCount"]:
        raise RuntimeError(
            f"Unexpected partial ZAGS response for {gender_code}: "
            f"{len(names)} of {data['firstNamesCount']}"
        )
    return [
        NameRecord(
            name=item["name"].strip(),
            gender_code=item["genderCode"],
            gender_name=item["genderName"],
            zags_rank=index + 1,
            source="EGR_ZAGS_API",
        )
        for index, item in enumerate(names)
    ]


def fetch_zags_update_date() -> str:
    return get_url(ZAGS_UPDATE_DATE).decode("utf-8").strip()


def fetch_zags_birth_names(region_code: str, region_name: str, years: range) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for year in years:
        query = urllib.parse.urlencode({"year": year, "region": region_code})
        data = get_json(f"{ZAGS_BIRTH_NAMES}?{query}")
        for field, gender_code, list_type in (
            ("polularNameM", "M", "popular"),
            ("polularNameG", "F", "popular"),
        ):
            for rank, item in enumerate(data.get(field, []), start=1):
                rows.append(
                    {
                        "year": year,
                        "region_code": region_code,
                        "region_name": region_name,
                        "gender_code": gender_code,
                        "list_type": list_type,
                        "rank": rank,
                        "name": item["name"],
                        "count": item.get("count", ""),
                    }
                )
        for field, gender_code in (("rareNameM", "M"), ("rareNameG", "F")):
            for rank, name in enumerate(data.get(field, []), start=1):
                rows.append(
                    {
                        "year": year,
                        "region_code": region_code,
                        "region_name": region_name,
                        "gender_code": gender_code,
                        "list_type": "rare",
                        "rank": rank,
                        "name": name,
                        "count": "",
                    }
                )
    return rows


def fetch_usa_top_boy_names(years: range) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for year in years:
        if year % 10 == 0:
            print(f"fetching USA SSA ranks {year}...", file=sys.stderr)
        url = f"{SSA_GITHUB_RAW}/{year}/boy_names_{year}.csv"
        try:
            text = get_url(url, retries=2, timeout=30).decode("utf-8-sig")
        except RuntimeError as exc:
            print(f"warning: skipped SSA mirror year {year}: {exc}", file=sys.stderr)
            continue
        reader = csv.DictReader(text.splitlines())
        for row in reader:
            rows.append(
                {
                    "year": year,
                    "country": "USA",
                    "source": "SSA via aruljohn/popular-baby-names mirror",
                    "rank": int(row["Rank"]),
                    "name": row["Name"],
                }
            )
    return rows


def normalize_name(name: str) -> str:
    return name.replace("Ё", "Е").replace("ё", "е").strip().lower()


def syllable_count(name: str) -> int:
    return max(1, sum(1 for char in name if char in VOWELS))


def transliterate_rough(name: str) -> str:
    mapping = {
        "а": "a",
        "б": "b",
        "в": "v",
        "г": "g",
        "д": "d",
        "е": "e",
        "ё": "yo",
        "ж": "zh",
        "з": "z",
        "и": "i",
        "й": "y",
        "к": "k",
        "л": "l",
        "м": "m",
        "н": "n",
        "о": "o",
        "п": "p",
        "р": "r",
        "с": "s",
        "т": "t",
        "у": "u",
        "ф": "f",
        "х": "kh",
        "ц": "ts",
        "ч": "ch",
        "ш": "sh",
        "щ": "shch",
        "ъ": "",
        "ы": "y",
        "ь": "",
        "э": "e",
        "ю": "yu",
        "я": "ya",
    }
    return "".join(mapping.get(char.lower(), char.lower()) for char in name)


def classify_origin(name: str) -> str:
    lower = normalize_name(name)
    if name in SLAVIC_ROOT_NAMES:
        return "русские/славянские корни"
    if name in TRADITIONAL_RUSSIAN_NAMES:
        return "традиционное русское употребление"
    if any(marker in lower for marker in EXOTIC_MARKERS):
        return "кавказское/тюркское/арабское звучание"
    if " " in name or "-" in name:
        return "составное/иностранное"
    if lower.endswith(("слав", "бор", "полк")):
        return "вероятно славянский корень"
    if lower.endswith(("ей", "ий", "ел", "он", "ор", "им", "ан")):
        return "интернациональное/церковное"
    if not CYRILLIC_RE.match(name):
        return "латиница/иностранное"
    return "не классифицировано"


def sound_fit_score(name: str, gender_code: str = "M") -> tuple[int, list[str]]:
    score = 50
    notes: list[str] = []
    length = len(name)
    syllables = syllable_count(name)

    if 4 <= length <= 7:
        score += 12
        notes.append("комфортная длина")
    elif 8 <= length <= 9:
        score += 6
        notes.append("длиннее, но читаемо")
    else:
        score -= 10
        notes.append("неудобная длина")

    if 2 <= syllables <= 3:
        score += 8
    elif syllables > 4:
        score -= 8

    lower = normalize_name(name)
    if lower.startswith("андр"):
        score -= 8
        notes.append("может повторять имя отца в отдельных семьях")
    if (
        gender_code == "M"
        and name.endswith(("а", "я"))
        and name not in {"Илья", "Никита", "Кузьма", "Лука", "Фома", "Добрыня"}
    ):
        score -= 18
        notes.append("может восприниматься как женское/необычное")
    if " " in name or "-" in name:
        score -= 25
        notes.append("составное имя усложнит документы и обращение")
    if not SINGLE_CYRILLIC_RE.match(name):
        score -= 12
        notes.append("нестандартная запись")

    ending = lower[-1:]
    if gender_code == "M" and ending in {"р", "м", "н", "в", "д", "т"}:
        score += 7
        notes.append("четкая мужская концовка")
    if gender_code == "F" and ending in {"а", "я"}:
        score += 7
        notes.append("привычная женская концовка")
    if lower.endswith(("ей", "ий")):
        score += 2
    if "рч" in lower or "дрч" in lower:
        score -= 6

    return max(0, min(100, score)), notes


def risk_level(score: int) -> str:
    if score >= 75:
        return "высокий"
    if score >= 50:
        return "повышенный"
    if score >= 35:
        return "умеренный"
    return "низкий"


def consonant_cluster_count(name: str) -> int:
    consonants = "бвгджзйклмнпрстфхцчшщ"
    return len(re.findall(f"[{consonants}]{{3,}}", normalize_name(name)))


def ending_rhythm_note(name: str) -> str:
    lower = normalize_name(name)
    for ending, note in RHYME_SENSITIVE_ENDINGS.items():
        if lower.endswith(ending):
            return note
    if syllable_count(name) == 1:
        return "односложное имя звучит сильно, но легко становится коротким ярлыком"
    if lower.endswith(("мир", "слав", "бор")):
        return "устойчивая славянская концовка; важно не перегрузить рядом с фамилией"
    if lower.endswith(("ей", "ий")):
        return "мягкая церковно-русская концовка, обычно хорошо переносится в классе"
    if lower.endswith(("р", "м", "н", "в", "д", "т")):
        return "закрытая согласная концовка обычно хорошо держит ритм полного ФИО"
    if lower.endswith(("а", "я")):
        return "открытая концовка требует отдельной проверки рифм и короткой формы"
    return "нейтральный ритм: основная проверка на короткую форму и фамилию"


def school_teasing_audit(name: str, origin_group: str, gender_code: str = "M") -> dict[str, Any]:
    risk = 22
    reasons: list[str] = []
    rhyme_flags: list[str] = []
    source_ids = {
        "crozier-dimmock-1999",
        "crozier-skliopidou-2002",
        "reddit-teachers-rhyme",
        "7ya-russia-nicknames",
    }
    lower = normalize_name(name)
    syllables = syllable_count(name)

    if name in NAME_RISK_WATCHLIST:
        manual_score, manual_reason = NAME_RISK_WATCHLIST[name]
        risk = max(risk, manual_score)
        reasons.append(manual_reason)
        source_ids.add("babyblog-russia-naming")
    elif name in TEASE_OR_CONFUSION_MARKERS:
        risk = max(risk, 82)
        reasons.append(TEASE_OR_CONFUSION_MARKERS[name])

    if name in WORD_LIKE_NAMES:
        risk += 14
        reasons.append(WORD_LIKE_NAMES[name])
        rhyme_flags.append("имя совпадает с обычным словом")

    if " " in name or "-" in name:
        risk += 30
        reasons.append("составная запись: сложнее для документов, учителей и сверстников")
        source_ids.add("ntu-say-my-name")
    if len(name) > 10:
        risk += 12
        reasons.append("очень длинное имя чаще будут сокращать без контроля семьи")
        source_ids.add("ntu-say-my-name")
    elif len(name) <= 3:
        risk += 4
        reasons.append("очень короткое имя легко превращается в односложный ярлык")

    cluster_count = consonant_cluster_count(name)
    if cluster_count:
        risk += min(18, 8 * cluster_count)
        reasons.append("есть плотная группа согласных: выше шанс искажения произношения")
        source_ids.add("ntu-say-my-name")

    if syllables > 4:
        risk += 10
        reasons.append("много слогов: вероятны самовольные сокращения")
        source_ids.add("ntu-say-my-name")
    elif syllables == 1:
        rhyme_flags.append("односложная форма: проверить, не звучит ли как кличка")

    if (
        gender_code == "M"
        and name.endswith(("а", "я"))
        and name not in {"Илья", "Никита", "Кузьма", "Лука", "Фома", "Добрыня"}
    ):
        risk += 18
        reasons.append("для мужского имени неожиданная открытая концовка")
    if gender_code == "F" and not name.endswith(("а", "я", "ь")) and origin_group != "иностранное/международное":
        risk += 8
        reasons.append("для женского имени непривычная русская концовка")

    if origin_group in {"кавказское/тюркское/арабское звучание", "составное/иностранное"}:
        risk += 10
        reasons.append("имя сильнее отличается от русской школьной нормы")
        source_ids.add("reddit-rus-unusual-name")
    elif origin_group == "иностранное/международное":
        risk += 9
        reasons.append("понадобится объяснять русскую запись и произношение")
        source_ids.add("ntu-say-my-name")
        source_ids.add("reddit-rus-unusual-name")

    if any(marker in lower for marker in ("мэлс", "вилен", "владлен", "ленин", "адольф")):
        risk += 38
        reasons.append("сильная политическая или историческая ассоциация")
    if "рч" in lower or "дрч" in lower:
        risk += 7
        reasons.append("жесткая стыковка звуков; проверить с конкретным отчеством")
    if not SINGLE_CYRILLIC_RE.match(name):
        risk += 16
        reasons.append("нестандартная запись усложнит чтение")
        source_ids.add("ntu-say-my-name")

    ending_note = ending_rhythm_note(name)
    if any(lower.endswith(ending) for ending in RHYME_SENSITIVE_ENDINGS):
        risk += 7
        rhyme_flags.append(ending_note)
    elif ending_note:
        rhyme_flags.append(ending_note)

    risk = max(0, min(100, risk))
    if not reasons:
        reasons.append("низкий явный риск: нет сильной рифмы, слова-двойника или трудной записи")
    level = risk_level(risk)
    if risk >= 65:
        school_note = "перед добавлением в шорт-лист прогнать вслух с фамилией, отчеством и 2-3 возможными сокращениями"
    elif risk >= 35:
        school_note = "оставить в списке, но проверить короткую форму, рифму последнего слога и реакцию взрослых"
    else:
        school_note = "форма имени выглядит спокойной; финально проверить только фамилию и семейные сокращения"

    return {
        "teasing_risk_score": risk,
        "teasing_risk_reason": "; ".join(dict.fromkeys(reasons)),
        "school_risk_level": level,
        "rhythm_profile": ending_note,
        "rhyme_watch": "; ".join(dict.fromkeys(rhyme_flags)) if rhyme_flags else "явных рифменных крючков не найдено",
        "school_risk_note": school_note,
        "risk_source_ids": ", ".join(sorted(source_ids)),
    }


def teasing_risk(name: str, origin_group: str, gender_code: str = "M") -> tuple[int, str]:
    audit = school_teasing_audit(name, origin_group, gender_code)
    return audit["teasing_risk_score"], audit["teasing_risk_reason"]


def rarity_bucket(rank: int, total: int) -> str:
    if rank <= 100:
        return "очень распространенное"
    if rank <= 250:
        return "знакомое"
    if rank <= 700:
        return "умеренно редкое"
    if rank <= 1800:
        return "редкое, но знакомое"
    if rank <= 4500:
        return "очень редкое"
    return "экзотическое/крайне редкое"


def clamp_score(value: float) -> int:
    return int(round(max(0, min(100, value))))


def popularity_score(rank: int, total: int) -> int:
    if total <= 1:
        return 50
    value = 100 * (1 - math.log(rank) / math.log(total + 1))
    return clamp_score(value)


def rarity_balance_score(rank: int, total: int) -> int:
    # Public recommendation favors known names first, but avoids both top saturation
    # and the far tail where spelling/pronunciation risk rises sharply.
    percentile = rank / max(1, total)
    center = 0.12
    sigma = 0.18
    gaussian = math.exp(-((percentile - center) ** 2) / (2 * sigma**2))
    if rank <= 20:
        gaussian *= 0.82
    if percentile > 0.7:
        gaussian *= 0.65
    return clamp_score(100 * gaussian)


def cultural_readability_score(origin_group: str) -> int:
    if origin_group in {"традиционное русское употребление", "интернациональное/церковное"}:
        return 88
    if origin_group in {"русские/славянские корни", "вероятно славянский корень"}:
        return 82
    if origin_group == "иностранное/международное":
        return 66
    if origin_group in {"кавказское/тюркское/арабское звучание", "составное/иностранное"}:
        return 54
    if origin_group == "не классифицировано":
        return 48
    return 58


def name_context_keys(name: str) -> set[str]:
    normalized = normalize_name(name)
    return {normalized, transliterate_rough(name), passport_transliterate(name).lower()}


def historical_context_audit(name: str, country: str = "Россия") -> dict[str, Any]:
    for key in name_context_keys(name):
        item = HISTORICAL_NAME_CONTEXTS.get(key)
        if item and (country in item["countries"] or "Международный контекст" in item["countries"]):
            return {
                "historical_context_score": item["score"],
                "context_score_cap": item["cap"],
                "historical_context_note": item["note"],
            }
    return {
        "historical_context_score": 82,
        "context_score_cap": 100,
        "historical_context_note": "критичных исторических ассоциаций в базовом контексте не найдено",
    }


def country_fit_score(country: str, culture_region: str, culture_group: str, origin_group: str) -> tuple[int, str]:
    if country == "Международный контекст":
        if origin_group == "иностранное/международное":
            return 82, "имя уже рассматривается как международное"
        if origin_group in {"традиционное русское употребление", "интернациональное/церковное"}:
            return 76, "имя привычно в России и может иметь международные аналоги"
        return 62, "международная читаемость требует отдельной проверки"

    markers = COUNTRY_CULTURE_MATCHES.get(country, ())
    haystack = f"{culture_region} {culture_group} {origin_group}".lower()
    if any(marker.lower() in haystack for marker in markers):
        return 88, f"культурный слой хорошо совпадает со страной: {country}"
    if country == "Россия" and origin_group in {"традиционное русское употребление", "интернациональное/церковное"}:
        return 84, "имя привычно для русскоязычной среды"
    if country == "Россия" and origin_group == "не классифицировано":
        return 74, "имя есть в российской базе, но культурный слой пока не классифицирован"
    if origin_group == "иностранное/международное":
        return 58, f"для страны {country} нужна проверка произношения и локальных ассоциаций"
    return 66, f"явного совпадения с культурным контекстом страны {country} не найдено"


def public_association_audit(name: str) -> dict[str, Any]:
    for key in name_context_keys(name):
        figure = PUBLIC_FIGURE_CONTEXTS.get(key)
        if figure:
            score = 0 if key in {"адольф", "adolf"} else 25
            return {
                "public_association_score": score,
                "public_association_note": f"сильная публичная ассоциация: {figure}",
            }
    if name in EDITORIAL_NAME_NOTES:
        return {
            "public_association_score": 72,
            "public_association_note": "есть редакционная заметка; публичная ассоциация не выглядит критичной",
        }
    return {
        "public_association_score": 76,
        "public_association_note": "доминирующей негативной публичной ассоциации не найдено",
    }


def trend_stability_score(
    gender_code: str,
    name: str,
    trend_names: set[tuple[str, str]],
    usa_recent_top: set[str],
) -> int:
    score = 86
    if (gender_code, name) in trend_names:
        score -= 30
    if transliterate_rough(name).title() in usa_recent_top:
        score -= 12
    return clamp_score(score)


def meaning_score(meaning: str) -> int:
    if not meaning:
        return 45
    if "зависит" in meaning.lower() or "толкования различаются" in meaning.lower():
        return 62
    return 80


def score_candidate(
    record: NameRecord,
    total_by_gender: int,
    trend_names: set[tuple[str, str]],
    usa_recent_top: set[str],
) -> dict[str, Any]:
    name = record.name
    origin = classify_origin(name)
    fit, fit_notes = sound_fit_score(name, record.gender_code)
    risk_audit = school_teasing_audit(name, origin, record.gender_code)
    risk = risk_audit["teasing_risk_score"]
    pct = record.zags_rank / total_by_gender
    rarity = rarity_bucket(record.zags_rank, total_by_gender)
    culture_region, culture_group = culture_for_ru_name(name, origin)
    meaning_details = meaning_details_for_name(name)
    meaning = meaning_details["meaning_ru"]
    historical_audit = historical_context_audit(name, "Россия")
    country_context_score, country_context_note = country_fit_score("Россия", culture_region, culture_group, origin)
    public_audit = public_association_audit(name)

    popularity = popularity_score(record.zags_rank, total_by_gender)
    rarity_balance = rarity_balance_score(record.zags_rank, total_by_gender)
    safety = 100 - risk
    culture_score = cultural_readability_score(origin)
    trend_score = trend_stability_score(record.gender_code, name, trend_names, usa_recent_top)
    meaning_component = meaning_score(meaning)
    score = (
        popularity * 0.12
        + rarity_balance * 0.10
        + fit * 0.12
        + safety * 0.16
        + country_context_score * 0.10
        + historical_audit["historical_context_score"] * 0.14
        + public_audit["public_association_score"] * 0.10
        + trend_score * 0.05
        + meaning_component * 0.03
        + culture_score * 0.08
    )
    score = min(score, historical_audit["context_score_cap"])
    reasons: list[str] = []
    if name in EDITORIAL_NAME_NOTES:
        reasons.append(EDITORIAL_NAME_NOTES[name])
    if origin in {"русские/славянские корни", "вероятно славянский корень"}:
        reasons.append("есть русско-славянский слой")
    elif origin == "традиционное русское употребление":
        reasons.append("традиционно употребляется по-русски")
    if 200 <= record.zags_rank <= 1600:
        reasons.append("не в верхушке популярности")
    if (record.gender_code, name) in trend_names:
        reasons.append("есть в свежих топах, осторожно")
    if risk < 35:
        reasons.append("низкий школьный риск по форме")
    if historical_audit["historical_context_score"] < 30:
        reasons.append("исторический контекст резко ограничивает рекомендацию")

    return {
        "name": name,
        "name_ru": name,
        "name_latin": "",
        "passport_latin": passport_transliterate(name),
        "display_latin": passport_transliterate(name),
        "gender_code": record.gender_code,
        "gender_name": record.gender_name,
        "source_type": "ЕГР ЗАГС",
        "zags_male_rank": record.zags_rank,
        "zags_gender_rank": record.zags_rank,
        "zags_rarity_percentile": round(pct, 4),
        "rarity_bucket": rarity,
        "origin_group": origin,
        "culture_region": culture_region,
        "culture_group": culture_group,
        "meaning_ru": meaning,
        "meaning_source": meaning_details["meaning_source"],
        "meaning_confidence": meaning_details["meaning_confidence"],
        "meaning_note": meaning_details["meaning_note"],
        "length": len(name),
        "syllables": syllable_count(name),
        "sound_fit_score": fit,
        "teasing_risk_score": risk,
        "teasing_risk_reason": risk_audit["teasing_risk_reason"],
        "school_risk_level": risk_audit["school_risk_level"],
        "rhythm_profile": risk_audit["rhythm_profile"],
        "rhyme_watch": risk_audit["rhyme_watch"],
        "school_risk_note": risk_audit["school_risk_note"],
        "risk_source_ids": risk_audit["risk_source_ids"],
        "trend_penalty": 1 if (record.gender_code, name) in trend_names else 0,
        "usa_recent_top_match": 1 if transliterate_rough(name).title() in usa_recent_top else 0,
        "overall_score": round(score, 2),
        "popularity_score": popularity,
        "rarity_balance_score": rarity_balance,
        "safety_score": safety,
        "culture_score": culture_score,
        "historical_context_score": historical_audit["historical_context_score"],
        "country_context_score": country_context_score,
        "public_association_score": public_audit["public_association_score"],
        "context_score_cap": historical_audit["context_score_cap"],
        "historical_context_note": historical_audit["historical_context_note"],
        "country_context_note": country_context_note,
        "public_association_note": public_audit["public_association_note"],
        "trend_stability_score": trend_score,
        "meaning_score": meaning_component,
        "fit_notes": "; ".join(fit_notes),
        "recommendation_note": "; ".join(dict.fromkeys(reasons)),
    }


def build_candidate_rows(
    records: list[NameRecord],
    russian_trends: list[dict[str, Any]],
    usa_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    trend_names = {
        (row["gender_code"], row["name"])
        for row in russian_trends
        if row["list_type"] == "popular"
        and int(row["year"]) >= 2024
        and int(row["rank"]) <= 5
    }
    usa_recent_top = {
        row["name"]
        for row in usa_rows
        if int(row["year"]) >= 2020 and int(row["rank"]) <= 20
    }
    totals_by_gender = Counter(record.gender_code for record in records)
    rows = [
        score_candidate(record, totals_by_gender[record.gender_code], trend_names, usa_recent_top)
        for record in records
    ]
    rows.sort(
        key=lambda row: (
            row["gender_code"],
            int(row["zags_gender_rank"]),
            -float(row["overall_score"]),
            row["name"],
        )
    )
    return rows


def top_name_counts(rows: list[dict[str, Any]], years: range, region_name: str) -> list[dict[str, Any]]:
    counts: Counter[str] = Counter()
    top_rank_sum: defaultdict[str, int] = defaultdict(int)
    for row in rows:
        if (
            row["region_name"] == region_name
            and row["gender_code"] == "M"
            and row["list_type"] == "popular"
            and int(row["year"]) in years
        ):
            counts[row["name"]] += 1
            top_rank_sum[row["name"]] += int(row["rank"])
    return [
        {
            "name": name,
            "top5_years": count,
            "avg_rank": round(top_rank_sum[name] / count, 2),
        }
        for name, count in counts.most_common()
    ]


def build_international_candidates(seed_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for seed in seed_rows:
        name = seed["name_ru"]
        gender_code = seed["gender_code"]
        origin = "иностранное/международное"
        fit, fit_notes = sound_fit_score(name, gender_code)
        risk_audit = school_teasing_audit(name, origin, gender_code)
        risk = risk_audit["teasing_risk_score"]
        meaning = seed["meaning_ru"]
        historical_audit = historical_context_audit(name, "Международный контекст")
        country_context_score, country_context_note = country_fit_score(
            "Международный контекст", seed["culture_region"], seed["culture_group"], origin
        )
        public_audit = public_association_audit(name)
        popularity = 55
        rarity_balance = 62
        safety = 100 - risk
        culture_score = cultural_readability_score(origin)
        trend_score = 78
        meaning_component = meaning_score(meaning)
        score = (
            popularity * 0.12
            + rarity_balance * 0.10
            + fit * 0.12
            + safety * 0.16
            + country_context_score * 0.10
            + historical_audit["historical_context_score"] * 0.14
            + public_audit["public_association_score"] * 0.10
            + trend_score * 0.05
            + meaning_component * 0.03
            + culture_score * 0.08
        )
        score = min(score, historical_audit["context_score_cap"])
        rows.append(
            {
                "name": name,
                "name_ru": name,
                "name_latin": seed["name_latin"],
                "passport_latin": seed["passport_latin"],
                "display_latin": seed["name_latin"],
                "gender_code": gender_code,
                "gender_name": seed["gender_name"],
                "source_type": "международная база",
                "zags_male_rank": "",
                "zags_gender_rank": "",
                "zags_rarity_percentile": "",
                "rarity_bucket": "зарубежное имя",
                "origin_group": origin,
                "culture_region": seed["culture_region"],
                "culture_group": seed["culture_group"],
                "meaning_ru": meaning,
                "meaning_source": seed.get("meaning_source", "international_seed"),
                "meaning_confidence": seed.get("meaning_confidence", "medium"),
                "meaning_note": seed.get("meaning_note", "ручная международная seed-база"),
                "length": len(name),
                "syllables": syllable_count(name),
                "sound_fit_score": fit,
                "teasing_risk_score": risk,
                "teasing_risk_reason": risk_audit["teasing_risk_reason"],
                "school_risk_level": risk_audit["school_risk_level"],
                "rhythm_profile": risk_audit["rhythm_profile"],
                "rhyme_watch": risk_audit["rhyme_watch"],
                "school_risk_note": risk_audit["school_risk_note"],
                "risk_source_ids": risk_audit["risk_source_ids"],
                "trend_penalty": 0,
                "usa_recent_top_match": 0,
                "overall_score": round(score, 2),
                "popularity_score": popularity,
                "rarity_balance_score": rarity_balance,
                "safety_score": safety,
                "culture_score": culture_score,
                "historical_context_score": historical_audit["historical_context_score"],
                "country_context_score": country_context_score,
                "public_association_score": public_audit["public_association_score"],
                "context_score_cap": historical_audit["context_score_cap"],
                "historical_context_note": historical_audit["historical_context_note"],
                "country_context_note": country_context_note,
                "public_association_note": public_audit["public_association_note"],
                "trend_stability_score": trend_score,
                "meaning_score": meaning_component,
                "fit_notes": "; ".join(fit_notes),
                "recommendation_note": (
                    f"оригинал: {seed['name_latin']}; русская запись: {name}; "
                    f"культура: {seed['culture_group']}"
                ),
            }
        )
    rows.sort(key=lambda row: (row["gender_code"], -float(row["overall_score"]), row["name"]))
    return rows


def data_bootstrap_script(variable_name: str, data: dict[str, Any] | None, src: str | None) -> str:
    if src:
        return f'<script src="{html.escape(src)}"></script>'
    if data is None:
        raise ValueError("inline data is required when src is not provided")
    data_json = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f"<script>window.{variable_name}={data_json};</script>"


def generate_data_js(variable_name: str, data: dict[str, Any]) -> str:
    data_json = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f"window.{variable_name}={data_json};\n"


def generate_html(app_data: dict[str, Any] | None = None, *, data_src: str | None = "data/app_data.js") -> str:
    data_script = data_bootstrap_script("NAME_APP_DATA", app_data, data_src)
    return f"""<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Подбор имени</title>
  <style>
    :root {{
      --bg: #f4f6f8;
      --panel: #ffffff;
      --text: #1f2933;
      --muted: #65748b;
      --line: #d9e2ec;
      --blue: #2266aa;
      --green: #1f7a5c;
      --red: #b64242;
      --amber: #9a6b16;
      --soft-blue: #eaf3ff;
    }}
    * {{ box-sizing: border-box; }}
    html, body {{ width: 100%; max-width: 100%; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Arial, sans-serif;
      color: var(--text);
      background: var(--bg);
      font-size: 15px;
    }}
    header {{
      background: #162331;
      color: white;
      padding: 22px 28px 18px;
      border-bottom: 1px solid #0d1721;
    }}
    h1 {{ margin: 0 0 10px; font-size: 28px; line-height: 1.15; font-weight: 650; }}
    .subtitle {{ color: #cbd6e2; max-width: 1060px; line-height: 1.45; }}
    main {{ max-width: 1440px; margin: 0 auto; padding: 18px; }}
    .stats {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
      gap: 10px;
      margin-bottom: 14px;
    }}
    .stat, .panel {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      box-shadow: 0 1px 2px rgba(16, 24, 40, 0.04);
    }}
    .stat {{ padding: 12px; min-height: 76px; }}
    .stat b {{ display: block; font-size: 24px; margin-bottom: 4px; }}
    .stat span {{ color: var(--muted); font-size: 13px; line-height: 1.25; }}
    .layout {{ display: grid; grid-template-columns: 340px 1fr; gap: 14px; align-items: start; }}
    .panel {{ padding: 14px; }}
    .panel h2 {{ margin: 0 0 12px; font-size: 17px; }}
    .filter-head {{ display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 8px; }}
    .filter-head h2 {{ margin: 0; }}
    .filter-section {{ border-top: 1px solid #edf1f5; padding-top: 12px; margin-top: 12px; }}
    .filter-section:first-of-type {{ border-top: 0; padding-top: 0; margin-top: 0; }}
    .section-title {{ color: #344054; font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em; margin-bottom: 8px; }}
    .filter-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }}
    label {{ display: block; color: var(--muted); font-size: 12px; margin: 12px 0 5px; }}
    input, select {{
      width: 100%;
      min-height: 36px;
      border: 1px solid #c8d3df;
      border-radius: 6px;
      padding: 7px 9px;
      background: white;
      color: var(--text);
      font: inherit;
    }}
    button {{
      min-height: 34px;
      border: 1px solid #c8d3df;
      border-radius: 6px;
      background: white;
      color: var(--text);
      font: inherit;
      cursor: pointer;
      padding: 7px 10px;
    }}
    button:hover {{ border-color: var(--blue); background: #f8fbff; }}
    .ghost-button {{ color: var(--blue); background: #f8fbff; border-color: #b8d3ef; }}
    .preset-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }}
    .preset-grid button {{ text-align: left; font-size: 13px; }}
    .toolbar {{
      display: grid;
      grid-template-columns: 1fr;
      gap: 10px;
      margin-bottom: 12px;
    }}
    .toolbar-title h2 {{ margin: 0 0 4px; }}
    .sort-controls {{ display: grid; grid-template-columns: minmax(190px, 1fr) 130px; gap: 8px; max-width: 520px; }}
    .sort-controls label {{ margin-top: 0; }}
    input[type="range"] {{ padding: 0; }}
    .checkline {{ display: flex; align-items: center; gap: 8px; margin-top: 11px; color: var(--text); }}
    .checkline input {{ width: 18px; min-height: 18px; }}
    .pillbar {{ display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }}
    .pill {{
      border: 1px solid var(--line);
      border-radius: 999px;
      padding: 5px 8px;
      background: #f8fafc;
      color: #425466;
      font-size: 12px;
    }}
    .pill.strong {{ background: var(--soft-blue); color: #164f86; border-color: #b8d3ef; }}
    .small {{ font-size: 12px; color: var(--muted); }}
    .score {{ font-weight: 700; }}
    .score.good {{ color: var(--green); }}
    .score.mid {{ color: var(--amber); }}
    .score.bad {{ color: var(--red); }}
    .bar {{
      height: 8px;
      width: 110px;
      background: #e9eef4;
      border-radius: 999px;
      overflow: hidden;
      margin-top: 5px;
    }}
    .bar > span {{ display: block; height: 100%; background: var(--blue); }}
    .candidate-grid {{ display: grid; gap: 12px; width: 100%; max-width: 100%; overflow: hidden; }}
    .candidate-card {{
      display: grid;
      grid-template-columns: minmax(190px, 0.95fr) minmax(240px, 1.05fr) minmax(260px, 1.15fr);
      gap: 14px;
      padding: 14px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: #fff;
      box-shadow: 0 1px 2px rgba(16, 24, 40, 0.04);
      animation: cardIn 180ms ease both;
      transition: transform 160ms ease, box-shadow 160ms ease, border-color 160ms ease;
      min-width: 0;
    }}
    .candidate-card:hover {{ transform: translateY(-1px); border-color: #b8d3ef; box-shadow: 0 10px 22px rgba(16, 24, 40, 0.08); }}
    .card-name {{ min-width: 0; }}
    .name-title {{ font-size: 24px; font-weight: 720; line-height: 1.08; overflow-wrap: anywhere; }}
    .full-name {{ margin-top: 5px; color: #344054; overflow-wrap: anywhere; }}
    .latin-line {{ margin-top: 8px; color: var(--blue); font-size: 13px; overflow-wrap: anywhere; }}
    .rank-line {{ display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }}
    .metric-stack {{ display: grid; gap: 7px; margin-top: 9px; }}
    .metric-row {{ display: grid; grid-template-columns: 96px 1fr 38px; gap: 8px; align-items: center; font-size: 12px; color: var(--muted); }}
    .metric-bar {{ height: 7px; border-radius: 999px; background: #e9eef4; overflow: hidden; }}
    .metric-bar span {{ display: block; height: 100%; border-radius: inherit; background: linear-gradient(90deg, #2266aa, #1f7a5c); }}
    .meaning-box {{
      border-left: 3px solid #b8d3ef;
      background: #f8fbff;
      padding: 10px 11px;
      border-radius: 7px;
      line-height: 1.35;
      min-width: 0;
    }}
    .meaning-title {{ font-size: 12px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; margin-bottom: 5px; }}
    .audit-block {{ display: grid; gap: 8px; min-width: 0; }}
    .audit-line {{ color: #39485c; font-size: 13px; line-height: 1.35; overflow-wrap: anywhere; }}
    .cards-meta {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; margin-top: 14px; }}
    .cards {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-top: 14px; }}
    .mini-list {{ display: grid; gap: 7px; }}
    .mini-row {{ display: flex; justify-content: space-between; gap: 10px; padding: 7px 0; border-bottom: 1px solid #edf1f5; }}
    .mini-row:last-child {{ border-bottom: none; }}
    .mono {{ font-variant-numeric: tabular-nums; }}
    .sources {{ color: var(--muted); font-size: 12px; line-height: 1.45; margin-top: 12px; }}
    @keyframes cardIn {{
      from {{ opacity: 0; transform: translateY(8px); }}
      to {{ opacity: 1; transform: translateY(0); }}
    }}
    @media (max-width: 1020px) {{
      .stats {{ grid-template-columns: repeat(2, minmax(150px, 1fr)); }}
      .layout {{ grid-template-columns: 1fr; }}
      .candidate-card, .cards-meta {{ grid-template-columns: 1fr; }}
      .cards {{ grid-template-columns: 1fr; }}
      .toolbar {{ align-items: stretch; flex-direction: column; }}
      .sort-controls {{ min-width: 0; }}
    }}
    @media (max-width: 560px) {{
      header {{ padding: 18px; }}
      main {{ padding: 10px; }}
      .stats {{ grid-template-columns: 1fr; }}
      .filter-grid, .preset-grid, .sort-controls {{ grid-template-columns: 1fr; }}
      .candidate-card {{ padding: 12px; }}
      .name-title {{ font-size: 21px; }}
      .metric-row {{ grid-template-columns: 84px 1fr 34px; }}
    }}
  </style>
</head>
<body>
  <header>
    <h1>Подбор имени</h1>
    <div class="subtitle">Каталог имен с популярностью, культурой, значением, паспортной латиницей, школьным риск-аудитом и предпросмотром полного ФИО.</div>
  </header>
  <main>
    <section class="stats" id="stats"></section>
    <section class="layout">
      <aside class="panel">
        <div class="filter-head">
          <h2>Фильтры</h2>
          <button id="resetFilters" class="ghost-button" type="button">Сброс</button>
        </div>
        <div class="filter-section">
          <div class="section-title">Быстрый отбор</div>
          <div class="preset-grid">
            <button type="button" data-preset="family">Семейный список</button>
            <button type="button" data-preset="rare">Редкие русские</button>
            <button type="button" data-preset="boys">Мужские варианты</button>
            <button type="button" data-preset="girls">Женские варианты</button>
            <button type="button" data-preset="international">Международные</button>
            <button type="button" data-preset="all">Вся база</button>
          </div>
        </div>
        <div class="filter-section">
          <div class="section-title">Семья</div>
          <div class="filter-grid">
            <div>
              <label for="fatherName">Имя отца</label>
              <input id="fatherName" type="text" placeholder="например, Иван">
            </div>
            <div>
              <label for="surname">Фамилия</label>
              <input id="surname" type="text" placeholder="например, Иванов">
            </div>
          </div>
          <label for="countryContext">Страна / социальный контекст</label>
          <select id="countryContext"></select>
        </div>
        <div class="filter-section">
          <div class="section-title">Поиск</div>
          <label for="search">Имя, латиница, значение или риск</label>
          <input id="search" type="search" placeholder="например: Илья, Louis, мир, рифма">
        </div>
        <div class="filter-section">
          <div class="section-title">Происхождение</div>
          <label for="gender">Пол</label>
          <select id="gender">
            <option value="" selected>Все</option>
            <option value="M">Мальчик</option>
            <option value="F">Девочка</option>
          </select>
          <label for="sourceType">Источник</label>
          <select id="sourceType"></select>
          <label for="culture">Регион / культура</label>
          <select id="culture"></select>
          <label for="origin">Происхождение</label>
          <select id="origin"></select>
        </div>
        <div class="filter-section">
          <div class="section-title">Скоринг</div>
          <label for="rarity">Редкость</label>
          <select id="rarity"></select>
          <label for="minScore">Минимальный общий балл: <span id="scoreLabel">0</span></label>
          <input id="minScore" type="range" min="0" max="100" value="0">
          <label for="maxRisk">Максимальный школьный риск: <span id="riskLabel">100</span></label>
          <input id="maxRisk" type="range" min="0" max="100" value="100">
          <label for="riskLevel">Уровень школьного риска</label>
          <select id="riskLevel"></select>
          <div class="filter-grid">
            <div>
              <label for="minRank">Не популярнее ранга</label>
              <input id="minRank" type="number" min="1" value="1">
            </div>
            <div>
              <label for="maxRank">Не реже ранга</label>
              <input id="maxRank" type="number" min="1" value="999999">
            </div>
          </div>
        </div>
        <div class="filter-section">
          <div class="section-title">Ограничения</div>
          <label class="checkline"><input id="onlyRussian" type="checkbox"> русские корни или традиционное русское употребление</label>
          <label class="checkline"><input id="hideTrend" type="checkbox"> убрать свежие топ-имена РФ/Москвы</label>
          <label class="checkline"><input id="singleOnly" type="checkbox" checked> только однословные кириллические имена</label>
        </div>
        <div class="pillbar" id="activePills"></div>
        <div class="sources" id="sources"></div>
      </aside>
      <section class="panel">
        <div class="toolbar">
          <div class="toolbar-title">
            <h2>Кандидаты <span class="small mono" id="resultCount"></span></h2>
            <div class="small" id="sortHint"></div>
          </div>
          <div class="sort-controls">
            <div>
              <label for="sortBy">Сортировка</label>
              <select id="sortBy">
                <option value="zags_gender_rank" selected>Популярность ЕГР ЗАГС</option>
                <option value="overall_score">Динамический общий балл</option>
                <option value="teasing_risk_score">Школьный риск</option>
                <option value="sound_fit_score">Сочетание с отчеством</option>
                <option value="popularity_score">Популярность</option>
                <option value="rarity_balance_score">Баланс редкости</option>
                <option value="safety_score">Безопасность звучания</option>
                <option value="name">Имя А-Я</option>
                <option value="length">Длина</option>
              </select>
            </div>
            <div>
              <label for="sortDir">Порядок</label>
              <select id="sortDir">
                <option value="asc" selected>По возрастанию</option>
                <option value="desc">По убыванию</option>
              </select>
            </div>
          </div>
        </div>
        <div class="candidate-grid" id="rows"></div>
        <div class="cards-meta">
          <div class="panel">
            <h2>Свежие топы РФ</h2>
            <div class="mini-list" id="russiaTop"></div>
          </div>
          <div class="panel">
            <h2>Свежие топы США</h2>
            <div class="mini-list" id="usaTop"></div>
          </div>
          <div class="panel">
            <h2>Источники школьного риска</h2>
            <div class="mini-list" id="riskSources"></div>
          </div>
        </div>
      </section>
    </section>
  </main>
  {data_script}
  <script>
    const data = window.NAME_APP_DATA;
    const byId = id => document.getElementById(id);
    const rowsEl = byId('rows');
    const inputs = ['search','fatherName','surname','countryContext','gender','sourceType','culture','origin','rarity','minScore','maxRisk','riskLevel','minRank','maxRank','sortBy','sortDir','onlyRussian','hideTrend','singleOnly'].map(byId);

    function unique(values) {{
      return Array.from(new Set(values.filter(Boolean))).sort((a,b) => a.localeCompare(b, 'ru'));
    }}
    function initSelect(id, values, allLabel) {{
      const select = byId(id);
      select.innerHTML = `<option value="">${{allLabel}}</option>` + values.map(v => `<option value="${{escapeHtml(v)}}">${{escapeHtml(v)}}</option>`).join('');
    }}
    function escapeHtml(value) {{
      return String(value).replace(/[&<>"']/g, ch => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[ch]));
    }}
    function scoreClass(value) {{
      if (value >= 70) return 'good';
      if (value >= 50) return 'mid';
      return 'bad';
    }}
    function isRussianPreferred(row) {{
      return ['русские/славянские корни','вероятно славянский корень','традиционное русское употребление'].includes(row.origin_group);
    }}
    function isSingleCyrillic(name) {{
      return /^[А-ЯЁа-яё]+$/.test(name);
    }}
    function patronymic(fatherName, gender) {{
      const clean = String(fatherName || '').trim();
      if (!clean) return '';
      const lower = clean.toLowerCase();
      if (lower === 'илья') return gender === 'F' ? 'Ильинична' : 'Ильич';
      if (lower.endsWith('й')) return clean.slice(0, -1) + (gender === 'F' ? 'евна' : 'евич');
      if (lower.endsWith('ь')) return clean.slice(0, -1) + (gender === 'F' ? 'евна' : 'евич');
      if (lower.endsWith('а') || lower.endsWith('я')) return clean.slice(0, -1) + (gender === 'F' ? 'ична' : 'ич');
      return clean + (gender === 'F' ? 'овна' : 'ович');
    }}
    function fullName(row, filters) {{
      return [row.name, patronymic(filters.fatherName, row.gender_code), filters.surname].filter(Boolean).join(' ');
    }}
    function searchRank(row, query) {{
      const fields = [row.name, row.name_ru, row.name_latin, row.passport_latin].filter(Boolean).map(v => String(v).toLowerCase());
      if (fields.includes(query)) return 0;
      if (fields.some(v => v.startsWith(query))) return 1;
      if (fields.some(v => v.includes(query))) return 2;
      return 3;
    }}
    const countryMarkers = {{
      'Россия': ['россия', 'славян', 'православ', 'русск'],
      'США': ['англосфера', 'английск', 'американ'],
      'Германия': ['герман', 'немец', 'германская', 'скандинав'],
      'Франция': ['франция', 'француз'],
      'Великобритания': ['англосфера', 'английск', 'британ'],
      'Испания': ['испан', 'баск'],
      'Италия': ['итальян'],
      'Португалия': ['португ'],
      'Бразилия': ['португ', 'латиноамерикан'],
      'Мексика': ['испан', 'латиноамерикан'],
      'Аргентина': ['испан', 'латиноамерикан'],
      'Чили': ['испан', 'латиноамерикан'],
      'Япония': ['япон'],
      'Корея': ['корей'],
      'Китай': ['китай'],
      'Индия': ['индий'],
      'Арабский мир': ['араб', 'мусульман', 'персид']
    }};
    function normalizeText(value) {{
      return String(value || '').toLowerCase().replaceAll('ё', 'е').trim();
    }}
    function countryFit(row, country) {{
      if (!country || country === 'Международный контекст') {{
        if (row.origin_group === 'иностранное/международное') return {{ score: 82, note: 'международная форма имени' }};
        return {{ score: 68, note: 'международную читаемость нужно проверять отдельно' }};
      }}
      const haystack = normalizeText([row.culture_region, row.culture_group, row.origin_group].join(' '));
      const matched = (countryMarkers[country] || []).some(marker => haystack.includes(marker));
      if (matched) return {{ score: 94, note: `хорошо совпадает со страной: ${{country}}` }};
      if (country === 'Россия' && ['традиционное русское употребление','интернациональное/церковное','русские/славянские корни','вероятно славянский корень'].includes(row.origin_group)) {{
        return {{ score: 84, note: 'привычно для русскоязычной среды' }};
      }}
      if (country === 'Россия' && row.source_type === 'ЕГР ЗАГС') {{
        return {{ score: 74, note: 'имя есть в российской базе, но культурный слой пока не классифицирован' }};
      }}
      if (row.origin_group === 'иностранное/международное') return {{ score: 52, note: `для страны ${{country}} проверить произношение и локальные ассоциации` }};
      return {{ score: 38, note: `нет явного культурного совпадения со страной: ${{country}}` }};
    }}
    function familyFit(row, filters) {{
      let score = Number(row.sound_fit_score || 60);
      const notes = [];
      const name = normalizeText(row.name);
      const surname = normalizeText(filters.surname);
      const father = normalizeText(filters.fatherName);
      const patron = normalizeText(patronymic(filters.fatherName, row.gender_code));
      if (father && father === name) {{
        score -= 10;
        notes.push('имя совпадает с именем отца; это может быть осознанной традицией, но снижает различимость');
      }}
      if (surname) {{
        if (surname.startsWith(name.slice(0, Math.min(4, name.length)))) {{
          score -= 14;
          notes.push('имя и фамилия начинают звучать слишком похоже');
        }}
        if (surname.includes(name) || name.includes(surname)) {{
          score -= 18;
          notes.push('имя и фамилия частично дублируют друг друга');
        }}
        if (name.slice(-1) === surname[0]) {{
          score -= 5;
          notes.push('на стыке имени и фамилии повторяется звук');
        }}
      }}
      if (patron && name.slice(-1) === patron[0]) {{
        score -= 4;
        notes.push('на стыке имени и отчества повторяется звук');
      }}
      return {{
        score: Math.max(0, Math.min(100, Math.round(score))),
        note: notes.length ? notes.join('; ') : 'критичного конфликта с отчеством/фамилией не найдено'
      }};
    }}
    function dynamicContext(row, filters) {{
      const country = countryFit(row, filters.countryContext);
      const family = familyFit(row, filters);
      const history = Number(row.historical_context_score ?? 82);
      const publicAssociation = Number(row.public_association_score ?? 76);
      const safety = Number(row.safety_score ?? (100 - Number(row.teasing_risk_score || 0)));
      let overall =
        Number(row.popularity_score || 0) * 0.12 +
        Number(row.rarity_balance_score || 0) * 0.10 +
        family.score * 0.12 +
        safety * 0.16 +
        country.score * 0.10 +
        history * 0.14 +
        publicAssociation * 0.10 +
        Number(row.trend_stability_score || 0) * 0.05 +
        Number(row.meaning_score || 0) * 0.03 +
        Number(row.culture_score || 0) * 0.08;
      const cap = Number(row.context_score_cap ?? 100);
      overall = Math.min(overall, cap);
      return {{
        overall: Math.max(0, Math.min(100, overall)),
        countryScore: country.score,
        countryNote: country.note,
        familyScore: family.score,
        familyNote: family.note,
        historyScore: history,
        publicScore: publicAssociation,
        cap
      }};
    }}
    function sortValue(row, key, filters) {{
      if (key === 'name') return row.name;
      if (key === 'zags_gender_rank') return row.zags_gender_rank === '' ? 999999 : Number(row.zags_gender_rank);
      if (key === 'overall_score') return dynamicContext(row, filters).overall;
      return Number(row[key] || 0);
    }}
    function sortRows(rows, filters) {{
      const direction = filters.sortDir === 'asc' ? 1 : -1;
      rows.sort((a, b) => {{
        if (filters.search) {{
          const rankDiff = searchRank(a, filters.search) - searchRank(b, filters.search);
          if (rankDiff) return rankDiff;
        }}
        const av = sortValue(a, filters.sortBy, filters);
        const bv = sortValue(b, filters.sortBy, filters);
        if (typeof av === 'string' || typeof bv === 'string') {{
          return direction * String(av).localeCompare(String(bv), 'ru');
        }}
        if (av !== bv) return direction * (av - bv);
        return a.name.localeCompare(b.name, 'ru');
      }});
    }}
    function currentFilters() {{
      return {{
        search: byId('search').value.trim().toLowerCase(),
        fatherName: byId('fatherName').value.trim(),
        surname: byId('surname').value.trim(),
        countryContext: byId('countryContext').value,
        gender: byId('gender').value,
        sourceType: byId('sourceType').value,
        culture: byId('culture').value,
        origin: byId('origin').value,
        rarity: byId('rarity').value,
        minScore: Number(byId('minScore').value),
        maxRisk: Number(byId('maxRisk').value),
        riskLevel: byId('riskLevel').value,
        minRank: Number(byId('minRank').value || 1),
        maxRank: Number(byId('maxRank').value || 999999),
        sortBy: byId('sortBy').value,
        sortDir: byId('sortDir').value,
        onlyRussian: byId('onlyRussian').checked,
        hideTrend: byId('hideTrend').checked,
        singleOnly: byId('singleOnly').checked
      }};
    }}
    function applyFilters() {{
      const f = currentFilters();
      byId('scoreLabel').textContent = f.minScore;
      byId('riskLabel').textContent = f.maxRisk;
      const focusedSearch = f.search.length > 0;
      const filtered = data.candidates.filter(row => {{
        const ctx = dynamicContext(row, f);
        const haystack = [row.name, row.name_ru, row.name_latin, row.passport_latin, row.meaning_ru, row.meaning_source, row.meaning_note, row.culture_region, row.culture_group, row.rhythm_profile, row.rhyme_watch, row.school_risk_note, row.historical_context_note, row.public_association_note].join(' ').toLowerCase();
        if (f.search && !haystack.includes(f.search)) return false;
        if (!focusedSearch && f.countryContext && !['Россия','Международный контекст'].includes(f.countryContext) && ctx.countryScore < 80) return false;
        if (f.gender && row.gender_code !== f.gender) return false;
        if (f.sourceType && row.source_type !== f.sourceType) return false;
        if (f.culture && row.culture_region !== f.culture) return false;
        if (f.origin && row.origin_group !== f.origin) return false;
        if (f.rarity && row.rarity_bucket !== f.rarity) return false;
        if (f.riskLevel && row.school_risk_level !== f.riskLevel) return false;
        if (!focusedSearch && ctx.overall < f.minScore) return false;
        if (!focusedSearch && Number(row.teasing_risk_score) > f.maxRisk) return false;
        const rank = row.zags_gender_rank === '' ? null : Number(row.zags_gender_rank);
        if (!focusedSearch && rank !== null && rank < f.minRank) return false;
        if (!focusedSearch && rank !== null && rank > f.maxRank) return false;
        if (!focusedSearch && !f.sourceType && f.onlyRussian && !isRussianPreferred(row)) return false;
        if (!focusedSearch && f.hideTrend && Number(row.trend_penalty)) return false;
        if (!focusedSearch && f.singleOnly && !isSingleCyrillic(row.name)) return false;
        return true;
      }});
      sortRows(filtered, f);
      renderRows(filtered.slice(0, 250), f);
      byId('resultCount').textContent = `${{filtered.length}} из ${{data.candidates.length}}`;
      const exampleGender = f.gender || 'M';
      const examplePatronymic = patronymic(f.fatherName, exampleGender);
      byId('sortHint').textContent = examplePatronymic || f.surname ? `ФИО: ${{[examplePatronymic, f.surname].filter(Boolean).join(' ')}}` : 'Введите имя отца и фамилию для предпросмотра ФИО';
      renderPills(f);
    }}
    function handleCountryContextChange() {{
      const country = byId('countryContext').value;
      if (country && country !== 'Россия') {{
        setValue('sortBy', 'overall_score');
        setValue('sortDir', 'desc');
      }}
      applyFilters();
    }}
    function renderMetric(label, value) {{
      const number = Number(value || 0);
      return `<div class="metric-row"><span>${{escapeHtml(label)}}</span><div class="metric-bar"><span style="width:${{Math.max(0, Math.min(100, number))}}%"></span></div><b class="mono">${{number}}</b></div>`;
    }}
    function renderRows(rows, filters) {{
      rowsEl.innerHTML = rows.map(row => {{
        const ctx = dynamicContext(row, filters);
        const score = Number(ctx.overall);
        const fit = Number(ctx.familyScore);
        const risk = Number(row.teasing_risk_score);
        const rankText = row.zags_gender_rank === '' ? 'без ранга ЗАГС' : `#${{row.zags_gender_rank}} в ЗАГС`;
        const latin = row.name_latin || row.passport_latin || '';
        const passport = row.passport_latin || '';
        const nameLine = fullName(row, filters);
        const meaningSource = [row.meaning_source, row.meaning_confidence].filter(Boolean).join(' · ');
        return `<article class="candidate-card">
          <div class="card-name">
            <div class="name-title">${{escapeHtml(row.name)}}</div>
            <div class="full-name">${{escapeHtml(nameLine || row.name)}}</div>
            <div class="latin-line">${{escapeHtml(latin)}} · паспорт: ${{escapeHtml(passport)}}</div>
            <div class="rank-line">
              <span class="pill strong">${{escapeHtml(rankText)}}</span>
              <span class="pill">${{escapeHtml(row.gender_name)}}</span>
              <span class="pill">${{escapeHtml(row.source_type)}}</span>
              <span class="pill">${{row.length}} букв · ${{row.syllables}} сл.</span>
            </div>
          </div>
          <div>
            <div><span class="score ${{scoreClass(score)}}">${{score.toFixed(1)}}</span> <span class="small">общий балл</span></div>
            <div class="bar"><span style="width:${{Math.max(0, Math.min(100, score))}}%"></span></div>
            <div class="metric-stack">
              ${{renderMetric('популярность', row.popularity_score)}}
              ${{renderMetric('редкость', row.rarity_balance_score)}}
              ${{renderMetric('семья/ФИО', fit)}}
              ${{renderMetric('безопасность', row.safety_score)}}
              ${{renderMetric('страна', ctx.countryScore)}}
              ${{renderMetric('история', ctx.historyScore)}}
              ${{renderMetric('публичность', ctx.publicScore)}}
            </div>
          </div>
          <div class="audit-block">
            <div class="meaning-box">
              <div class="meaning-title">Значение</div>
              <div>${{escapeHtml(row.meaning_ru || 'значение требует уточнения')}}</div>
              <div class="small">${{escapeHtml(meaningSource || 'источник не подключен')}}</div>
              <div class="small">${{escapeHtml(row.meaning_note || '')}}</div>
            </div>
            <div class="audit-line"><b>Культура:</b> ${{escapeHtml(row.culture_region)}} · ${{escapeHtml(row.culture_group || row.origin_group)}}</div>
            <div class="audit-line"><b>Страна:</b> ${{escapeHtml(filters.countryContext)}} · ${{escapeHtml(ctx.countryNote)}}</div>
            <div class="audit-line"><b>ФИО:</b> ${{escapeHtml(ctx.familyNote)}}</div>
            <div class="audit-line"><b>История:</b> ${{escapeHtml(row.historical_context_note || '')}}</div>
            <div class="audit-line"><b>Публичные ассоциации:</b> ${{escapeHtml(row.public_association_note || '')}}</div>
            <div class="audit-line"><b>Риск ${{risk}}/100:</b> ${{escapeHtml(row.school_risk_level || '')}} · ${{escapeHtml(row.teasing_risk_reason)}}</div>
            <div class="audit-line"><b>Ритм:</b> ${{escapeHtml(row.rhythm_profile || '')}} Рифмы: ${{escapeHtml(row.rhyme_watch || '')}}</div>
            <div class="audit-line">${{escapeHtml(row.school_risk_note || row.recommendation_note || '')}}</div>
          </div>
        </article>`;
      }}).join('');
    }}
    function renderPills(f) {{
      const pills = [];
      if (f.search) {{
        pills.push('поиск по всей базе');
      }} else {{
        if (f.gender) pills.push(f.gender === 'M' ? 'мальчик' : 'девочка');
        if (f.countryContext) pills.push(`страна: ${{f.countryContext}}`);
        const fioParts = [patronymic(f.fatherName, f.gender || 'M'), f.surname].filter(Boolean).join(' ');
        if (fioParts) pills.push(fioParts);
        pills.push(`балл >= ${{f.minScore}}`);
        pills.push(`риск <= ${{f.maxRisk}}`);
        if (f.riskLevel) pills.push(`риск: ${{f.riskLevel}}`);
        pills.push(`ранг ${{f.minRank}}-${{f.maxRank}}`);
        if (f.onlyRussian) pills.push('русская традиция');
        if (f.hideTrend) pills.push('без свежих топов');
      }}
      byId('activePills').innerHTML = pills.map(p => `<span class="pill">${{escapeHtml(p)}}</span>`).join('');
    }}
    function renderStats() {{
      const stats = [
        [data.meta.zags_male_count, 'мужских имен ЕГР ЗАГС'],
        [data.meta.zags_female_count, 'женских имен ЕГР ЗАГС'],
        [data.meta.international_count, 'зарубежных имен в seed-базе'],
        [data.meta.total_candidate_count, 'имен в интерфейсе'],
        [data.meta.source_txt_declared_count, 'имен заявлено на странице'],
        [data.meta.risk_source_count, 'источников по школьному риску'],
      ];
      byId('stats').innerHTML = stats.map(([value, label]) => `<div class="stat"><b>${{escapeHtml(value)}}</b><span>${{escapeHtml(label)}}</span></div>`).join('');
    }}
    function renderMiniLists() {{
      byId('russiaTop').innerHTML = data.russia_recent_top.slice(0, 10).map(row => `<div class="mini-row"><span>${{escapeHtml(row.name)}}</span><span class="mono">${{row.top5_years}} лет, ср. #${{row.avg_rank}}</span></div>`).join('');
      byId('usaTop').innerHTML = data.usa_recent_top.slice(0, 10).map(row => `<div class="mini-row"><span>${{escapeHtml(row.name)}}</span><span class="mono">${{row.top5_years}} лет, ср. #${{row.avg_rank}}</span></div>`).join('');
      byId('riskSources').innerHTML = (data.risk_sources || []).map(row => `<div class="mini-row"><span>${{escapeHtml(row.title)}}</span><span>${{escapeHtml(row.type)}}</span></div><div class="small">${{escapeHtml(row.takeaway_ru)}}</div>`).join('');
    }}
    function renderSources() {{
      byId('sources').innerHTML = [
        `ЕГР ЗАГС API, обновление: ${{escapeHtml(data.meta.zags_update_date)}}.`,
        `Исходный файл: имена-2026.txt.`,
        `США: зеркало SSA top-1000, 1926-2024.`,
        `Паспортная латиница: приближенная таблица МВД для просмотра.`,
        `Школьный риск: эвристика по исследованиям name-calling, mispronunciation и форумным кейсам.`
      ].join('<br>');
    }}
    function setValue(id, value) {{
      const el = byId(id);
      if (el.type === 'checkbox') el.checked = Boolean(value);
      else el.value = value;
    }}
    function resetFilters() {{
      setValue('search', '');
      setValue('fatherName', '');
      setValue('surname', '');
      setValue('countryContext', 'Россия');
      setValue('gender', '');
      setValue('sourceType', '');
      setValue('culture', '');
      setValue('origin', '');
      setValue('rarity', '');
      setValue('minScore', 0);
      setValue('maxRisk', 100);
      setValue('riskLevel', '');
      setValue('minRank', 1);
      setValue('maxRank', 999999);
      setValue('sortBy', 'zags_gender_rank');
      setValue('sortDir', 'asc');
      setValue('onlyRussian', false);
      setValue('hideTrend', false);
      setValue('singleOnly', true);
      applyFilters();
    }}
    function applyPreset(preset) {{
      resetFilters();
      if (preset === 'family') {{
        setValue('gender', 'M');
        setValue('minScore', 55);
        setValue('maxRisk', 45);
        setValue('minRank', 50);
        setValue('maxRank', 2200);
        setValue('sortBy', 'overall_score');
        setValue('sortDir', 'desc');
        setValue('onlyRussian', true);
        setValue('hideTrend', true);
      }}
      else if (preset === 'rare') {{
        setValue('gender', 'M');
        setValue('minScore', 45);
        setValue('maxRisk', 45);
        setValue('minRank', 250);
        setValue('maxRank', 3500);
        setValue('sortBy', 'zags_gender_rank');
        setValue('sortDir', 'asc');
        setValue('onlyRussian', true);
        setValue('hideTrend', true);
      }} else if (preset === 'boys') {{
        setValue('gender', 'M');
        setValue('minScore', 0);
        setValue('maxRisk', 100);
        setValue('maxRank', 999999);
        setValue('sortBy', 'zags_gender_rank');
        setValue('sortDir', 'asc');
      }} else if (preset === 'girls') {{
        setValue('gender', 'F');
        setValue('minScore', 0);
        setValue('maxRisk', 100);
        setValue('maxRank', 999999);
        setValue('sortBy', 'zags_gender_rank');
        setValue('sortDir', 'asc');
      }} else if (preset === 'international') {{
        setValue('sourceType', 'международная база');
        setValue('onlyRussian', false);
        setValue('singleOnly', false);
        setValue('minScore', 0);
        setValue('maxRisk', 70);
        setValue('minRank', 1);
        setValue('maxRank', 999999);
      }} else if (preset === 'all') {{
        setValue('onlyRussian', false);
        setValue('hideTrend', false);
        setValue('singleOnly', false);
        setValue('minScore', 0);
        setValue('maxRisk', 100);
        setValue('minRank', 1);
        setValue('maxRank', 999999);
      }}
      applyFilters();
    }}
    renderStats();
    initSelect('countryContext', data.meta.country_contexts || ['Россия','Международный контекст'], 'Россия');
    setValue('countryContext', 'Россия');
    initSelect('sourceType', unique(data.candidates.map(r => r.source_type)), 'Все источники');
    initSelect('culture', unique(data.candidates.map(r => r.culture_region)), 'Все регионы');
    initSelect('origin', unique(data.candidates.map(r => r.origin_group)), 'Все группы');
    initSelect('rarity', unique(data.candidates.map(r => r.rarity_bucket)), 'Все уровни');
    initSelect('riskLevel', unique(data.candidates.map(r => r.school_risk_level)), 'Любой уровень');
    renderMiniLists();
    renderSources();
    byId('resetFilters').addEventListener('click', resetFilters);
    document.querySelectorAll('[data-preset]').forEach(button => button.addEventListener('click', () => applyPreset(button.dataset.preset)));
    inputs.forEach(input => input.addEventListener('input', applyFilters));
    inputs.forEach(input => input.addEventListener('change', input.id === 'countryContext' ? handleCountryContextChange : applyFilters));
    applyFilters();
  </script>
</body>
</html>
"""


def generate_mobile_html(
    app_data: dict[str, Any] | None = None,
    *,
    data_src: str | None = "data/mobile_data.js",
) -> str:
    data_script = data_bootstrap_script("MOBILE_NAME_DATA", app_data, data_src)
    return f"""<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Короткий список имен</title>
  <style>
    :root {{
      --bg: #f6f7f9;
      --card: #ffffff;
      --text: #1f2933;
      --muted: #667085;
      --line: #d7dee8;
      --blue: #1f5f9f;
      --green: #1f7a5c;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Arial, sans-serif;
      font-size: 16px;
      overflow-x: hidden;
    }}
    header {{
      position: sticky;
      top: 0;
      z-index: 2;
      background: #17212d;
      color: white;
      padding: 14px 14px 12px;
      border-bottom: 1px solid #0e1721;
      max-width: 100vw;
      overflow-x: hidden;
    }}
    h1 {{ margin: 0 0 8px; font-size: 20px; line-height: 1.15; }}
    .hint {{ color: #cbd5e1; font-size: 13px; line-height: 1.35; }}
    .filters {{
      display: grid;
      grid-template-columns: 1fr;
      gap: 8px;
      padding: 10px;
      background: #eef2f6;
      border-bottom: 1px solid var(--line);
      max-width: 100vw;
      overflow-x: hidden;
    }}
    input, select {{
      width: 100%;
      min-width: 0;
      min-height: 40px;
      border: 1px solid #c5cfdb;
      border-radius: 8px;
      padding: 8px 10px;
      background: white;
      font: inherit;
    }}
    #search {{ grid-column: 1 / -1; }}
    main {{ padding: 10px; width: 100%; max-width: 100vw; overflow-x: hidden; }}
    .count {{ color: var(--muted); font-size: 13px; margin: 2px 2px 10px; }}
    .card {{
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 12px;
      margin-bottom: 10px;
      box-shadow: 0 1px 2px rgba(16, 24, 40, 0.04);
      min-width: 0;
      width: 100%;
      max-width: 100%;
      overflow: hidden;
      animation: cardIn 180ms ease both;
    }}
    .topline {{ display: flex; justify-content: space-between; gap: 10px; align-items: flex-start; }}
    .topline > div:first-child {{ min-width: 0; }}
    .name {{ font-size: 24px; font-weight: 700; line-height: 1.05; }}
    .score {{ color: var(--green); font-weight: 700; font-variant-numeric: tabular-nums; }}
    .latin {{ color: var(--blue); margin-top: 4px; font-size: 14px; }}
    .meta {{ color: var(--muted); font-size: 13px; line-height: 1.4; margin-top: 7px; }}
    .meaning {{ margin-top: 9px; line-height: 1.35; }}
    .note {{ margin-top: 8px; color: #39485c; font-size: 14px; line-height: 1.35; }}
    .tagbar {{ display: flex; flex-wrap: wrap; gap: 6px; margin-top: 9px; }}
    .tag {{ border: 1px solid var(--line); border-radius: 999px; padding: 4px 7px; font-size: 12px; color: #4b5b6b; background: #f8fafc; }}
    .hint, .latin, .meta, .meaning, .note, .tag {{ overflow-wrap: anywhere; word-break: break-word; }}
    @keyframes cardIn {{
      from {{ opacity: 0; transform: translateY(8px); }}
      to {{ opacity: 1; transform: translateY(0); }}
    }}
    @media (max-width: 520px) {{
      .latin, .meta, .meaning, .note {{ max-width: calc(100vw - 88px); }}
    }}
    @media (max-width: 430px) {{
      .latin, .meta, .meaning, .note {{ max-width: 100%; }}
    }}
    @media (min-width: 720px) {{
      body {{ max-width: 720px; margin: 0 auto; border-left: 1px solid var(--line); border-right: 1px solid var(--line); }}
    }}
  </style>
</head>
<body>
  <header>
    <h1>Короткий список имен</h1>
    <div class="hint">Значение, культура, латиница и риск звучания.</div>
  </header>
  <section class="filters">
    <input id="search" type="search" placeholder="поиск по имени, латинице, значению">
    <input id="fatherName" type="text" placeholder="Имя отца" aria-label="Имя отца">
    <input id="surname" type="text" placeholder="Фамилия" aria-label="Фамилия">
    <select id="countryContext"></select>
    <select id="gender">
      <option value="" selected>Все</option>
      <option value="M">Мальчик</option>
      <option value="F">Девочка</option>
    </select>
    <select id="culture"></select>
    <select id="sortBy">
      <option value="zags_gender_rank" selected>По популярности</option>
      <option value="overall_score">По баллу</option>
      <option value="teasing_risk_score">По риску</option>
      <option value="name">По имени</option>
    </select>
  </section>
  <main>
    <div class="count" id="count"></div>
    <div id="cards"></div>
  </main>
  {data_script}
  <script>
    const data = window.MOBILE_NAME_DATA;
    const cards = document.getElementById('cards');
    const count = document.getElementById('count');
    const search = document.getElementById('search');
    const fatherName = document.getElementById('fatherName');
    const surname = document.getElementById('surname');
    const countryContext = document.getElementById('countryContext');
    const gender = document.getElementById('gender');
    const culture = document.getElementById('culture');
    const sortBy = document.getElementById('sortBy');
    function escapeHtml(value) {{
      return String(value ?? '').replace(/[&<>"']/g, ch => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[ch]));
    }}
    function unique(values) {{
      return Array.from(new Set(values.filter(Boolean))).sort((a,b) => a.localeCompare(b, 'ru'));
    }}
    function patronymic(father, genderCode) {{
      const clean = String(father || '').trim();
      if (!clean) return '';
      const lower = clean.toLowerCase();
      if (lower === 'илья') return genderCode === 'F' ? 'Ильинична' : 'Ильич';
      if (lower.endsWith('й')) return clean.slice(0, -1) + (genderCode === 'F' ? 'евна' : 'евич');
      if (lower.endsWith('ь')) return clean.slice(0, -1) + (genderCode === 'F' ? 'евна' : 'евич');
      if (lower.endsWith('а') || lower.endsWith('я')) return clean.slice(0, -1) + (genderCode === 'F' ? 'ична' : 'ич');
      return clean + (genderCode === 'F' ? 'овна' : 'ович');
    }}
    function searchRank(row, query) {{
      const fields = [row.name, row.name_latin, row.passport_latin].filter(Boolean).map(v => String(v).toLowerCase());
      if (fields.includes(query)) return 0;
      if (fields.some(v => v.startsWith(query))) return 1;
      if (fields.some(v => v.includes(query))) return 2;
      return 3;
    }}
    function sortValue(row, key) {{
      if (key === 'name') return row.name;
      if (key === 'zags_gender_rank') return row.zags_gender_rank === '' ? 999999 : Number(row.zags_gender_rank);
      if (key === 'overall_score') return dynamicScore(row).overall;
      return Number(row[key] || 0);
    }}
    function normalizeText(value) {{
      return String(value || '').toLowerCase().replaceAll('ё', 'е').trim();
    }}
    function familyScore(row) {{
      let score = Number(row.sound_fit_score || 60);
      const name = normalizeText(row.name);
      const s = normalizeText(surname.value);
      const f = normalizeText(fatherName.value);
      if (f && f === name) score -= 10;
      if (s && s.startsWith(name.slice(0, Math.min(4, name.length)))) score -= 14;
      if (s && (s.includes(name) || name.includes(s))) score -= 18;
      return Math.max(0, Math.min(100, Math.round(score)));
    }}
    function countryScore(row) {{
      const country = countryContext.value || 'Россия';
      const haystack = normalizeText([row.culture_region, row.culture_group, row.origin_group].join(' '));
      const markers = {{
        'Россия': ['россия', 'славян', 'православ', 'русск'],
        'США': ['англосфера', 'английск', 'американ'],
        'Германия': ['герман', 'немец', 'германская', 'скандинав'],
        'Франция': ['франция', 'француз'],
        'Великобритания': ['англосфера', 'английск', 'британ'],
        'Испания': ['испан', 'баск'],
        'Италия': ['итальян'],
        'Португалия': ['португ'],
        'Бразилия': ['португ', 'латиноамерикан'],
        'Мексика': ['испан', 'латиноамерикан'],
        'Аргентина': ['испан', 'латиноамерикан'],
        'Чили': ['испан', 'латиноамерикан'],
        'Япония': ['япон'],
        'Корея': ['корей'],
        'Китай': ['китай'],
        'Индия': ['индий'],
        'Арабский мир': ['араб', 'мусульман', 'персид']
      }}[country] || [];
      if (markers.some(marker => haystack.includes(marker))) return 94;
      if (country === 'Международный контекст' && row.origin_group === 'иностранное/международное') return 82;
      if (country === 'Россия' && row.source_type === 'ЕГР ЗАГС') return 74;
      if (row.origin_group === 'иностранное/международное') return 52;
      return 38;
    }}
    function dynamicScore(row) {{
      let score =
        Number(row.popularity_score || 0) * 0.12 +
        Number(row.rarity_balance_score || 0) * 0.10 +
        familyScore(row) * 0.12 +
        Number(row.safety_score || 0) * 0.16 +
        countryScore(row) * 0.10 +
        Number(row.historical_context_score ?? 82) * 0.14 +
        Number(row.public_association_score ?? 76) * 0.10 +
        Number(row.trend_stability_score || 0) * 0.05 +
        Number(row.meaning_score || 0) * 0.03 +
        Number(row.culture_score || 0) * 0.08;
      score = Math.min(score, Number(row.context_score_cap ?? 100));
      return {{ overall: Math.max(0, Math.min(100, score)) }};
    }}
    countryContext.innerHTML = (data.meta.country_contexts || ['Россия','Международный контекст']).map(v => `<option value="${{escapeHtml(v)}}">${{escapeHtml(v)}}</option>`).join('');
    countryContext.value = 'Россия';
    culture.innerHTML = '<option value="">Все культуры</option>' + unique(data.candidates.map(r => r.culture_region)).map(v => `<option value="${{escapeHtml(v)}}">${{escapeHtml(v)}}</option>`).join('');
    function render() {{
      const q = search.value.trim().toLowerCase();
      const g = gender.value;
      const c = culture.value;
      const sortKey = sortBy.value;
      const result = data.candidates.filter(row => {{
        const haystack = [row.name, row.name_latin, row.passport_latin, row.meaning_ru, row.meaning_source, row.meaning_note, row.culture_region, row.culture_group, row.rhythm_profile, row.rhyme_watch, row.school_risk_note].join(' ').toLowerCase();
        if (q && !haystack.includes(q)) return false;
        if (!q && countryContext.value && !['Россия','Международный контекст'].includes(countryContext.value) && countryScore(row) < 80) return false;
        if (g && row.gender_code !== g) return false;
        if (c && row.culture_region !== c) return false;
        return true;
      }});
      if (q) {{
        result.sort((a, b) => searchRank(a, q) - searchRank(b, q) || a.name.localeCompare(b.name, 'ru'));
      }} else {{
        result.sort((a, b) => {{
          const av = sortValue(a, sortKey);
          const bv = sortValue(b, sortKey);
          if (typeof av === 'string' || typeof bv === 'string') return String(av).localeCompare(String(bv), 'ru');
          const direction = sortKey === 'teasing_risk_score' || sortKey === 'zags_gender_rank' ? 1 : -1;
          return direction * (av - bv) || a.name.localeCompare(b.name, 'ru');
        }});
      }}
      const visible = result.slice(0, 80);
      count.textContent = `${{result.length}} вариантов`;
      cards.innerHTML = visible.map(row => {{
        const score = dynamicScore(row).overall;
        return `
        <article class="card">
          <div class="topline">
            <div>
              <div class="name">${{escapeHtml(row.name)}}</div>
              <div class="meta">${{escapeHtml([row.name, patronymic(fatherName.value, row.gender_code), surname.value.trim()].filter(Boolean).join(' '))}}</div>
              <div class="latin">${{escapeHtml(row.name_latin || row.passport_latin)}} · паспорт: ${{escapeHtml(row.passport_latin)}}</div>
            </div>
            <div class="score">${{score.toFixed(0)}}</div>
          </div>
          <div class="meaning">${{escapeHtml(row.meaning_ru || 'Значение требует уточнения')}}</div>
          <div class="meta">источник значения: ${{escapeHtml([row.meaning_source, row.meaning_confidence].filter(Boolean).join(' · ') || 'не подключен')}}</div>
          <div class="meta">${{escapeHtml(row.gender_name)}} · ${{escapeHtml(row.culture_region)}}</div>
          <div class="meta">история: ${{escapeHtml(row.historical_context_note || '')}}</div>
          <div class="meta">${{escapeHtml(row.rarity_bucket)}}</div>
          <div class="note">${{escapeHtml(row.school_risk_note || row.recommendation_note || '')}}</div>
          <div class="note">${{escapeHtml(row.rhythm_profile || '')}}</div>
          <div class="tagbar">
            <span class="tag">${{escapeHtml(row.source_type)}}</span>
            <span class="tag">риск ${{escapeHtml(row.teasing_risk_score)}}/100 · ${{escapeHtml(row.school_risk_level)}}</span>
            <span class="tag">${{escapeHtml(row.culture_group)}}</span>
          </div>
        </article>
      `; }}).join('');
    }}
    search.addEventListener('input', render);
    fatherName.addEventListener('input', render);
    surname.addEventListener('input', render);
    countryContext.addEventListener('change', () => {{
      if (countryContext.value && countryContext.value !== 'Россия') sortBy.value = 'overall_score';
      render();
    }});
    gender.addEventListener('change', render);
    culture.addEventListener('change', render);
    sortBy.addEventListener('change', render);
    render();
  </script>
</body>
</html>
"""


def main() -> None:
    DATA_DIR.mkdir(exist_ok=True)
    offline = "--offline" in sys.argv or os.environ.get("SECOND_SON_OFFLINE") == "1"

    txt_rows, txt_declared_count = parse_source_txt(SOURCE_TXT)
    txt_lookup = {(row["name"], row["gender_code"]): row for row in txt_rows}

    if offline:
        male_records = load_cached_zags_records("M")
        female_records = load_cached_zags_records("F")
    else:
        try:
            male_records = fetch_zags_firstnames("M")
            female_records = fetch_zags_firstnames("F")
        except RuntimeError as exc:
            print(f"warning: ZAGS firstnames unavailable, using cached CSV: {exc}", file=sys.stderr)
            male_records = load_cached_zags_records("M")
            female_records = load_cached_zags_records("F")
    all_records = male_records + female_records
    if offline:
        zags_update_date = load_cached_update_date()
    else:
        try:
            zags_update_date = fetch_zags_update_date()
        except RuntimeError as exc:
            print(f"warning: ZAGS update date unavailable, using cached metadata: {exc}", file=sys.stderr)
            zags_update_date = load_cached_update_date()

    zags_rows: list[dict[str, Any]] = []
    for record in all_records:
        txt_row = txt_lookup.get((record.name, record.gender_code), {})
        origin = classify_origin(record.name)
        culture_region, culture_group = culture_for_ru_name(record.name, origin)
        meaning_details = meaning_details_for_name(record.name)
        meaning = meaning_details["meaning_ru"]
        zags_rows.append(
            {
                "name": record.name,
                "name_ru": record.name,
                "passport_latin": passport_transliterate(record.name),
                "gender_code": record.gender_code,
                "gender_name": record.gender_name,
                "zags_gender_rank": record.zags_rank,
                "origin_group": origin,
                "culture_region": culture_region,
                "culture_group": culture_group,
                "meaning_ru": meaning,
                "meaning_source": meaning_details["meaning_source"],
                "meaning_confidence": meaning_details["meaning_confidence"],
                "meaning_note": meaning_details["meaning_note"],
                "source": record.source,
                "present_in_source_txt": 1 if txt_row else 0,
                "txt_overall_rank": txt_row.get("txt_overall_rank", ""),
                "txt_gender_rank": txt_row.get("txt_gender_rank", ""),
            }
        )

    birth_years = range(2021, date.today().year + 1)
    if offline:
        birth_rows = load_cached_birth_rows()
    else:
        try:
            russia_birth_rows = fetch_zags_birth_names("00", "Россия", birth_years)
            moscow_birth_rows = fetch_zags_birth_names("77", "Москва", birth_years)
            birth_rows = russia_birth_rows + moscow_birth_rows
        except RuntimeError as exc:
            print(f"warning: ZAGS birth analytics unavailable, using cached CSV: {exc}", file=sys.stderr)
            birth_rows = load_cached_birth_rows()

    if offline:
        usa_rows = load_cached_usa_rows()
    else:
        try:
            usa_rows = fetch_usa_top_boy_names(range(1926, 2025))
        except RuntimeError as exc:
            print(f"warning: USA SSA mirror unavailable, using cached CSV: {exc}", file=sys.stderr)
            usa_rows = load_cached_usa_rows()
    zags_candidates = build_candidate_rows(all_records, birth_rows, usa_rows)
    international_rows = international_seed_rows()
    international_candidates = build_international_candidates(international_rows)
    candidates = zags_candidates + international_candidates
    candidates.sort(
        key=lambda row: (
            row["gender_code"],
            -float(row["overall_score"]),
            row["source_type"],
            row["name"],
        )
    )

    write_csv(
        DATA_DIR / "zags_firstnames_2026.csv",
        zags_rows,
        [
            "name",
            "name_ru",
            "passport_latin",
            "gender_code",
            "gender_name",
            "zags_gender_rank",
            "origin_group",
            "culture_region",
            "culture_group",
            "meaning_ru",
            "meaning_source",
            "meaning_confidence",
            "meaning_note",
            "source",
            "present_in_source_txt",
            "txt_overall_rank",
            "txt_gender_rank",
        ],
    )
    write_csv(
        DATA_DIR / "zags_male_names_2026.csv",
        [row for row in zags_rows if row["gender_code"] == "M"],
        [
            "name",
            "name_ru",
            "passport_latin",
            "gender_code",
            "gender_name",
            "zags_gender_rank",
            "origin_group",
            "culture_region",
            "culture_group",
            "meaning_ru",
            "meaning_source",
            "meaning_confidence",
            "meaning_note",
            "source",
            "present_in_source_txt",
            "txt_overall_rank",
            "txt_gender_rank",
        ],
    )
    write_csv(
        DATA_DIR / "zags_female_names_2026.csv",
        [row for row in zags_rows if row["gender_code"] == "F"],
        [
            "name",
            "name_ru",
            "passport_latin",
            "gender_code",
            "gender_name",
            "zags_gender_rank",
            "origin_group",
            "culture_region",
            "culture_group",
            "meaning_ru",
            "meaning_source",
            "meaning_confidence",
            "meaning_note",
            "source",
            "present_in_source_txt",
            "txt_overall_rank",
            "txt_gender_rank",
        ],
    )
    write_csv(
        DATA_DIR / "international_names_seed.csv",
        international_rows,
        [
            "source",
            "name",
            "name_ru",
            "name_latin",
            "gender_code",
            "gender_name",
            "rank",
            "culture_region",
            "culture_group",
            "meaning_ru",
            "meaning_source",
            "meaning_confidence",
            "meaning_note",
            "passport_latin",
            "display_latin",
            "notes",
            "seed_order",
        ],
    )
    write_csv(
        DATA_DIR / "name_risk_sources.csv",
        NAME_RISK_RESEARCH_SOURCES,
        ["id", "type", "title", "url", "takeaway_ru", "applied_to"],
    )
    write_csv(
        DATA_DIR / "birth_name_top5_russia_moscow_2021_2026.csv",
        birth_rows,
        ["year", "region_code", "region_name", "gender_code", "list_type", "rank", "name", "count"],
    )
    write_csv(
        DATA_DIR / "usa_ssa_boy_top1000_1926_2024.csv",
        usa_rows,
        ["year", "country", "source", "rank", "name"],
    )
    write_csv(
        DATA_DIR / "candidate_scores.csv",
        candidates,
        [
            "name",
            "name_ru",
            "name_latin",
            "passport_latin",
            "display_latin",
            "gender_code",
            "gender_name",
            "source_type",
            "zags_male_rank",
            "zags_gender_rank",
            "zags_rarity_percentile",
            "rarity_bucket",
            "origin_group",
            "culture_region",
            "culture_group",
            "meaning_ru",
            "meaning_source",
            "meaning_confidence",
            "meaning_note",
            "length",
            "syllables",
            "sound_fit_score",
            "teasing_risk_score",
            "teasing_risk_reason",
            "school_risk_level",
            "rhythm_profile",
            "rhyme_watch",
            "school_risk_note",
            "risk_source_ids",
            "trend_penalty",
            "usa_recent_top_match",
            "overall_score",
            "popularity_score",
            "rarity_balance_score",
            "safety_score",
            "culture_score",
            "historical_context_score",
            "country_context_score",
            "public_association_score",
            "context_score_cap",
            "historical_context_note",
            "country_context_note",
            "public_association_note",
            "trend_stability_score",
            "meaning_score",
            "fit_notes",
            "recommendation_note",
        ],
    )

    app_candidates = candidates
    russia_recent_top = top_name_counts(birth_rows, range(2024, date.today().year + 1), "Россия")
    usa_counts: Counter[str] = Counter()
    usa_rank_sum: defaultdict[str, int] = defaultdict(int)
    for row in usa_rows:
        if int(row["year"]) >= 2020 and int(row["rank"]) <= 20:
            usa_counts[row["name"]] += 1
            usa_rank_sum[row["name"]] += int(row["rank"])
    usa_recent_top = [
        {"name": name, "top5_years": count, "avg_rank": round(usa_rank_sum[name] / count, 2)}
        for name, count in usa_counts.most_common()
    ]

    app_data = {
        "meta": {
            "generated_at": date.today().isoformat(),
            "zags_update_date": zags_update_date,
            "zags_male_count": len(male_records),
            "zags_female_count": len(female_records),
            "international_count": len(international_rows),
            "total_candidate_count": len(candidates),
            "source_txt_parsed_count": len(txt_rows),
            "source_txt_declared_count": txt_declared_count or "",
            "risk_source_count": len(NAME_RISK_RESEARCH_SOURCES),
            "meaning_source_count": len(MEANING_SOURCE_CATALOG),
            "country_contexts": COUNTRY_CONTEXTS,
            "usa_year_range": "1926-2024",
        },
        "candidates": app_candidates,
        "russia_recent_top": russia_recent_top,
        "usa_recent_top": usa_recent_top,
        "risk_sources": NAME_RISK_RESEARCH_SOURCES,
        "meaning_sources": MEANING_SOURCE_CATALOG,
    }
    mobile_candidates = [
        row
        for row in candidates
        if float(row["overall_score"]) >= 70
        or row["source_type"] == "международная база"
        or row["name"] in EDITORIAL_NAME_NOTES
    ]
    mobile_candidates.sort(
        key=lambda row: (
            row["gender_code"],
            int(row["zags_gender_rank"]) if row["zags_gender_rank"] != "" else 999999,
            -float(row["overall_score"]),
            row["name"],
        )
    )
    mobile_data = {
        "meta": app_data["meta"],
        "candidates": mobile_candidates[:650],
        "risk_sources": NAME_RISK_RESEARCH_SOURCES,
        "meaning_sources": MEANING_SOURCE_CATALOG,
    }
    (DATA_DIR / "app_data.json").write_text(
        json.dumps(app_data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (DATA_DIR / "mobile_data.json").write_text(
        json.dumps(mobile_data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (DATA_DIR / "app_data.js").write_text(
        generate_data_js("NAME_APP_DATA", app_data), encoding="utf-8"
    )
    (DATA_DIR / "mobile_data.js").write_text(
        generate_data_js("MOBILE_NAME_DATA", mobile_data), encoding="utf-8"
    )
    INDEX_HTML.write_text(generate_html(), encoding="utf-8")
    MOBILE_HTML.write_text(generate_mobile_html(), encoding="utf-8")
    MOBILE_SHARE_HTML.write_text(generate_mobile_html(mobile_data, data_src=None), encoding="utf-8")

    metadata = {
        "generated_at": date.today().isoformat(),
        "zags_update_date": zags_update_date,
        "source_file": SOURCE_TXT.name,
        "source_txt_declared_count": txt_declared_count,
        "source_txt_parsed_count": len(txt_rows),
        "zags_api_male_count": len(male_records),
        "zags_api_female_count": len(female_records),
        "zags_api_total_count": len(all_records),
        "international_seed_count": len(international_rows),
        "total_candidate_count": len(candidates),
        "risk_source_count": len(NAME_RISK_RESEARCH_SOURCES),
        "meaning_source_count": len(MEANING_SOURCE_CATALOG),
        "russian_birth_top5_years": [birth_years.start, birth_years.stop - 1],
        "usa_ssa_rank_years": [1926, 2024],
        "sources": [
            "https://zags.nalog.gov.ru/services/name-selection",
            "https://zags.nalog.gov.ru/api/nameselect/firstnames",
            "https://zags.nalog.gov.ru/api/analytics/birth_names",
            "https://github.com/aruljohn/popular-baby-names",
            "https://www.ssa.gov/oact/babynames/",
            "https://openurl.ebsco.com/contentitem/gcd:24646651",
            "https://www.tandfonline.com/doi/abs/10.1080/01443410120101288",
            "https://www.ntu.ac.uk/research/groups-and-centres/projects/say-my-name-experiences-and-impacts-of-pronunciation-of-names-in-higher-education-in-contexts-of-culturally-diverse-student-identities",
            "https://journals.sagepub.com/doi/10.1177/0261927X07309514",
            "https://www.reddit.com/r/Teachers/comments/skhnom/do_kids_still_get_bullied_because_of_weird_names/",
            "https://www.babyblog.ru/community/naming/post/3056820",
            "https://conf.7ya.ru/fulltext-thread.aspx?cnf=misc&trd=241576",
            "https://www.reddit.com/r/rusAskReddit/comments/19aintm/",
            "https://www.wikidata.org/wiki/Wikidata:REST_API",
            "https://www.wikidata.org/wiki/Help:Data_access",
            "https://www.wiktionary.org/",
            "https://www.behindthename.com/api/",
        ],
    }
    (DATA_DIR / "metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"Generated {len(male_records)} male ZAGS names")
    print(f"Generated {len(female_records)} female ZAGS names")
    print(f"Generated {len(international_rows)} international seed names")
    print(f"Generated {len(candidates)} candidate scores")
    print(f"Dashboard: {INDEX_HTML}")
    print(f"Mobile page: {MOBILE_HTML}")
    print(f"Shareable mobile page: {MOBILE_SHARE_HTML}")


if __name__ == "__main__":
    main()
