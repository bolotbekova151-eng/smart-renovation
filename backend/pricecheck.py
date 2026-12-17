"""Сравнение строк сметы со справочником ориентиров и сборка отчёта проверки.

Принципы: нейтральный тон («стоит уточнить»), цена вне диапазона — не обвинение,
условные (placeholder) ориентиры всегда помечаются, неизвестное не выдумывается.
"""
import re
from db import get_conn
from parser import SECTION_KEYWORDS, QUESTION_TEMPLATES

SECTION_LABELS = {
    "demolition": "Демонтаж", "electrical": "Электрика", "plumbing": "Сантехника",
    "rough_materials": "Подготовка и черновые материалы", "finish_materials": "Чистовые материалы",
    "waste_removal": "Вывоз мусора", "delivery": "Доставка",
}
_UNIT_NORM = [
    (r"^(м\s?2|м²|кв\.?\s?м)$", "м²"), (r"^(мешк\w*|меш\.?)$", "мешок"), (r"^(шт\.?|штук\w*)$", "шт."),
    (r"^кг$", "кг"), (r"^(л|литр\w*)$", "л"), (r"^(пог\.?\s?м|п\.?\s?м)$", "пог. м"),
    (r"^(уп\.?|упак\w*)$", "упаковка"), (r"^компл\w*$", "компл."), (r"^рулон\w*$", "рулон"),
]
TOLERANCE = 0.05  # допуск вокруг диапазона, чтобы не шуметь из-за округлений


def norm_unit(unit):
    if not unit:
        return None
    u = unit.strip().lower()
    for rx, name in _UNIT_NORM:
        if re.match(rx, u):
            return name
    return u


def load_refs():
    with get_conn() as c:
        rows = c.execute("SELECT * FROM price_refs").fetchall()
    return [dict(r) for r in rows]


def match_ref(description, refs):
    """Ссылка с самым длинным совпавшим ключевым словом (так «укладка плитки»
    выигрывает у «плитка», а «демонтаж плитки» — у обоих)."""
    text = description.lower().replace("ё", "е")
    best, best_len = None, 0
    for r in refs:
        for kw in r["keywords"].split(","):
            kw = kw.strip().lower().replace("ё", "е")
            if kw and kw in text and len(kw) > best_len:
                best, best_len = r, len(kw)
    return best


def _money(x):
    return f"{x:,.0f}".replace(",", " ")


def analysis_from_lines(lines, declared_total=None):
    """Тот же формат, что у parser.inspect_estimate_text, но для уже готовых строк
    (ручной ввод или результат внешнего OCR)."""
    items, issues = [], []
    for i, ln in enumerate(lines, start=1):
        q, p = float(ln["quantity"]), float(ln["unit_price"])
        total = float(ln["line_total"]) if ln.get("line_total") is not None else round(q * p, 2)
        expected = round(q * p, 2)
        diff = round(total - expected, 2)
        ok = abs(diff) <= max(1.0, abs(expected) * 0.01)
        item = {"line": i, "description": ln["description"][:180], "unit": ln.get("unit"), "quantity": q,
                "unit_price": p, "line_total": total, "calculated_total": expected, "arithmetic_matches": ok}
        items.append(item)
        if not ok:
            issues.append({"line": i, "description": item["description"], "shown_total": total,
                           "calculated_total": expected, "difference": diff})
    text = "\n".join(x["description"] for x in items).lower()
    found = [code for code, words in SECTION_KEYWORDS.items() if any(w in text for w in words)]
    missing = [code for code in SECTION_KEYWORDS if code not in found]
    return {"detected_sections": found, "possibly_missing_sections": missing,
            "questions_for_contractor": [QUESTION_TEMPLATES[x] for x in missing],
            "line_items": items, "arithmetic_issues": issues, "declared_total_kgs": declared_total,
            "parsed_line_totals_sum": round(sum(x["line_total"] for x in items), 2),
            "note": "Проверка строк, введённых или подтверждённых пользователем."}


def build_report(analysis, refs=None):
    refs = load_refs() if refs is None else refs
    findings = []
    items = analysis.get("line_items", [])
    compared = 0
    used_dates = []

    for it in items:
        ref = match_ref(it["description"], refs)
        if ref is None:
            continue
        line_unit, ref_unit = norm_unit(it.get("unit")), norm_unit(ref["unit"])
        base = {"line": it["line"], "description": it["description"]}
        if line_unit and ref_unit and line_unit != ref_unit:
            findings.append({**base, "type": "needs_clarification",
                "message": f"Единица в смете «{it['unit']}», а ориентир задан в «{ref['unit']}». Цены сравнить нельзя: уточните у мастера, за что указана цена."})
            continue
        compared += 1
        used_dates.append(ref["price_date"])
        lo, hi, price = ref["min_price"], ref["max_price"], it["unit_price"]
        demo = bool(ref["is_placeholder"])
        details = {"price": price, "min": lo, "max": hi, "unit": ref["unit"], "reference": ref["name"],
                   "source": ref["source"], "source_url": ref["source_url"], "price_date": ref["price_date"],
                   "reference_is_placeholder": demo}
        tail = " Ориентир демонстрационный, не подтверждённая рыночная цена." if demo else f" Источник: {ref['source']}."
        if price > hi * (1 + TOLERANCE):
            findings.append({**base, "type": "price_above", "details": details,
                "message": f"Цена {_money(price)} сом выше обычного диапазона {_money(lo)}–{_money(hi)} сом за {ref['unit']}. Это не обязательно ошибка, но стоит спросить, откуда разница.{tail}"})
        elif price < lo * (1 - TOLERANCE):
            findings.append({**base, "type": "price_below", "details": details,
                "message": f"Цена {_money(price)} сом заметно ниже обычного диапазона {_money(lo)}–{_money(hi)} сом за {ref['unit']}. Проверьте, какие работы и материалы включены.{tail}"})

    for iss in analysis.get("arithmetic_issues", []):
        findings.append({"type": "needs_clarification", "line": iss["line"], "description": iss["description"],
            "message": f"Сумма в строке {_money(iss['shown_total'])} сом, а по количеству и цене получается {_money(iss['calculated_total'])} сом. Возможно, строка прочитана неверно или есть скидка: стоит уточнить."})

    declared, summed = analysis.get("declared_total_kgs"), analysis.get("parsed_line_totals_sum")
    if declared is not None and len(items) >= 2 and abs(declared - summed) > max(1.0, declared * 0.01):
        findings.append({"type": "total_mismatch",
            "message": f"Сумма распознанных строк {_money(summed)} сом не совпадает с итогом в смете {_money(declared)} сом (разница {_money(abs(declared - summed))} сом). Возможно, часть строк не распознана или в итог входят скрытые позиции."})

    for code in analysis.get("possibly_missing_sections", []):
        findings.append({"type": "section_missing", "section": code,
            "message": f"В смете не найден раздел «{SECTION_LABELS.get(code, code)}». Уточните у бригады, входит ли он в цену. Это не означает, что работа обязательна."})

    counts = {}
    for f in findings:
        counts[f["type"]] = counts.get(f["type"], 0) + 1
    questions = []
    for f in findings:
        if f["type"] == "section_missing":
            questions.append(QUESTION_TEMPLATES[f["section"]])
        elif f["type"] in ("price_above", "price_below"):
            questions.append(f"Строка «{f['description']}»: из чего сложилась цена и что в неё входит?")
        elif f["type"] == "needs_clarification":
            questions.append(f"Строка «{f.get('description', '')}»: уточните единицу измерения, количество и сумму.".replace("«»", "сметы"))
        elif f["type"] == "total_mismatch":
            questions.append("Из каких позиций складывается итоговая сумма в смете?")
    seen, uniq = set(), []
    for q in questions:
        if q not in seen:
            seen.add(q); uniq.append(q)
    all_dates = used_dates or [r["price_date"] for r in refs]
    price_date = max(all_dates) if all_dates else None
    return {
        "summary": {"counts": counts, "total_findings": len(findings), "lines_parsed": len(items),
                    "lines_price_checked": compared, "coverage_text": f"Проверено по ценам {compared} из {len(items)} строк",
                    "reference_date": price_date,
                    "has_verified_references": any(not r["is_placeholder"] for r in refs)},
        "findings": findings,
        "questions_for_contractor": uniq[:7],
        "disclaimer": f"Проверка ориентировочная, не заменяет договор и консультацию специалиста. Цены собраны на дату {price_date}.",
    }
