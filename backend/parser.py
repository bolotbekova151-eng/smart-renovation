"""PDF text extraction and conservative renovation-estimate inspection."""
import io
import re
import pdfplumber


class PDFParseError(Exception):
    pass


def extract_text_from_pdf(data: bytes) -> str:
    if not data:
        raise PDFParseError("Файл пустой")
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            chunks = [page.extract_text() or "" for page in pdf.pages]
    except Exception as exc:
        raise PDFParseError("Не удалось прочитать PDF. Проверьте, что файл не повреждён.") from exc
    text = "\n".join(part for part in chunks if part).strip()
    if not text:
        raise PDFParseError("В PDF не найден текст. Возможно, это скан; OCR пока не подключён.")
    return text


SECTION_KEYWORDS = {
    "demolition": ("демонтаж", "снятие старого", "разбор", "demolition"),
    "electrical": ("электрик", "провод", "розет", "выключател", "electrical"),
    "plumbing": ("сантех", "труба", "смесител", "канализац", "plumbing"),
    "rough_materials": ("штукатур", "стяжк", "шпакл", "грунтов", "rough materials"),
    "finish_materials": ("плитк", "обои", "краск", "ламинат", "напольн", "finish materials"),
    "waste_removal": ("вывоз мусора", "мешки мусора", "waste removal"),
    "delivery": ("доставк", "delivery"),
}

QUESTION_TEMPLATES = {
    "demolition": "Нужен ли демонтаж старой отделки? Если да, попросите указать объём и цену отдельно.",
    "electrical": "Нужны ли изменения электрики? Уточните количество точек и состав работ.",
    "plumbing": "Нужны ли сантехнические работы? Уточните, входят ли материалы и монтаж.",
    "rough_materials": "Уточнены ли подготовка и черновые материалы: грунтовка, выравнивание, стяжка или шпаклёвка?",
    "finish_materials": "Указаны ли конкретные чистовые материалы, их количество и единицы измерения?",
    "waste_removal": "Уточните, включены ли сбор и вывоз строительного мусора.",
    "delivery": "Уточните, включена ли доставка материалов и как рассчитывается её стоимость.",
}


_UNIT_RE = re.compile(
    r"(?<![\w])(м\s?2|м²|кв\.?\s?м|меш(?:ок|ка|ков|ки)|меш\.|шт\.?|штук(?:а|и)?|кг|л|литр(?:а|ов)?|пог\.?\s?м|п\.\s?м|уп\.|упак(?:овка|овки|овок)?|компл(?:ект(?:а|ов)?|\.)?|рулон(?:а|ов)?)(?![\w])",
    re.I,
)


def _detect_unit(line: str):
    """Единица стоит рядом с количеством, поэтому берём последнее совпадение
    (в «Ротбанд 30 кг мешок 10 …» это «мешок», а не вес «кг»)."""
    matches = list(_UNIT_RE.finditer(line))
    return matches[-1] if matches else None


def _number(value: str) -> float:
    cleaned = value.replace("\u00a0", "").replace(" ", "").replace(",", ".")
    return float(cleaned)


_PLAIN_RE = re.compile(r"(?<![\w/])\d+(?:[.,]\d{1,2})?(?!\w)")


def _readings(tokens):
    """Yield every way to read consecutive digit groups as numbers, where a
    3-digit integer group may be merged into the previous integer as thousands."""
    if not tokens:
        yield []
        return
    first, rest = tokens[0], tokens[1:]
    # option 1: token stands alone
    for tail in _readings(rest):
        yield [first] + tail
    # option 2: absorb following 3-digit groups ("1 200", "14 400")
    merged, i = first, 0
    while merged.isdigit() and i < len(rest) and len(rest[i]) == 3 and rest[i].isdigit():
        merged += rest[i]
        i += 1
        for tail in _readings(rest[i:]):
            yield [merged] + tail


def _pick_columns(line: str):
    """Return (qty, unit_price, total) from a line.

    A space is both a thousands separator ("14 400") and a column separator
    ("12 300 3600"). We try every reading and prefer the one where
    qty * price == total; otherwise fall back to the most "grouped" reading.
    """
    tokens = _PLAIN_RE.findall(line)[-9:]
    fallback = None
    for reading in _readings(tokens):
        if len(reading) < 3:
            continue
        try:
            q, p, t = (_number(x) for x in reading[-3:])
        except ValueError:
            continue
        if abs(t - q * p) <= max(1.0, abs(q * p) * 0.01):
            return q, p, t
        if fallback is None:
            fallback = (q, p, t)
    return fallback


def inspect_estimate_text(text: str) -> dict:
    normalized = text.lower()
    found = [code for code, words in SECTION_KEYWORDS.items() if any(w in normalized for w in words)]
    missing = [code for code in SECTION_KEYWORDS if code not in found]

    # Parse only clear line patterns: description + quantity + unit price + line total.
    # Numbers are interpreted in that order only when at least three numeric fields exist.
    line_items = []
    arithmetic_issues = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if len(stripped) < 5:
            continue
        triple = _pick_columns(stripped)
        if triple is None:
            continue
        qty, unit_price, line_total = triple
        if qty <= 0 or unit_price < 0 or line_total < 0:
            continue
        unit_match = _detect_unit(stripped)
        unit = unit_match.group(1) if unit_match else None
        description = re.sub(r"\s+", " ", stripped)
        if unit_match:
            description = _UNIT_RE.sub(" ", description)
        description = re.sub(r"[\d][\d \u00a0]*(?:[.,]\d{1,2})?", "", description).strip(" \t-:;|")
        if not description or qty <= 0 or unit_price < 0 or line_total < 0:
            continue
        expected = qty * unit_price
        difference = round(line_total - expected, 2)
        item = {
            "line": line_no,
            "description": description[:180],
            "unit": unit,
            "quantity": qty,
            "unit_price": unit_price,
            "line_total": line_total,
            "calculated_total": round(expected, 2),
            "arithmetic_matches": abs(difference) <= max(1.0, abs(expected) * 0.01),
        }
        line_items.append(item)
        if not item["arithmetic_matches"]:
            arithmetic_issues.append({
                "line": line_no,
                "description": description[:180],
                "shown_total": line_total,
                "calculated_total": round(expected, 2),
                "difference": difference,
            })

    # A declared grand total is reported for manual comparison; we do not assume all
    # detected lines are billable items or that the PDF has a single consistent format.
    declared_total = None
    total_match = re.search(
        r"(?:итого|всего|общая стоимость|к оплате|grand total)\s*[:\-]?\s*([\d \u00a0]+(?:[.,]\d{1,2})?)",
        text, re.I,
    )
    if total_match:
        try:
            declared_total = _number(total_match.group(1))
        except ValueError:
            declared_total = None

    questions = [QUESTION_TEMPLATES[x] for x in missing]
    if not line_items:
        questions.append("Не удалось уверенно распознать строки с количеством, ценой за единицу и суммой. Проверьте позиции вручную.")
    if declared_total is None:
        questions.append("В документе не найден явно обозначенный итог. Попросите мастера указать общую сумму.")
    return {
        "detected_sections": found,
        "possibly_missing_sections": missing,
        "questions_for_contractor": questions,
        "line_items": line_items[:200],
        "arithmetic_issues": arithmetic_issues[:100],
        "declared_total_kgs": declared_total,
        "parsed_line_totals_sum": round(sum(x["line_total"] for x in line_items), 2),
        "note": "Предварительная автоматическая проверка текста. Распознавание строк зависит от формата PDF; результаты нужно сверить с оригиналом. Отсутствие раздела не означает, что работа обязательна.",
    }
