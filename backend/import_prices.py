"""Импорт реальных цен в справочник price_refs из CSV.

    python import_prices.py prices.csv

Колонки (заголовок обязателен): code,name,keywords,kind,unit,min_price,max_price,source,source_url,price_date,note
- kind: material | work;  keywords: через запятую (самое длинное совпадение выигрывает)
- Цена из CSV считается проверенной (is_placeholder=0). Укажите источник и дату!
Существующая запись с тем же code обновляется.
"""
import csv, sys
from db import get_conn, init_db

REQUIRED = ["code", "name", "keywords", "kind", "unit", "min_price", "max_price", "source", "price_date"]

def main(path):
    init_db()
    n = 0
    with open(path, encoding="utf-8-sig", newline="") as f, get_conn() as c:
        for row in csv.DictReader(f):
            missing = [k for k in REQUIRED if not (row.get(k) or "").strip()]
            if missing:
                sys.exit(f"Строка {row}: нет полей {missing} (источник и дата обязательны)")
            if row["kind"] not in ("material", "work"):
                sys.exit(f"{row['code']}: kind должен быть material или work")
            lo, hi = float(row["min_price"]), float(row["max_price"])
            if not 0 <= lo <= hi:
                sys.exit(f"{row['code']}: ожидается 0 <= min_price <= max_price")
            c.execute("""INSERT INTO price_refs(code,name,keywords,kind,unit,min_price,max_price,source,source_url,price_date,is_placeholder,note)
                VALUES(?,?,?,?,?,?,?,?,?,?,0,?) ON CONFLICT(code) DO UPDATE SET name=excluded.name,keywords=excluded.keywords,kind=excluded.kind,
                unit=excluded.unit,min_price=excluded.min_price,max_price=excluded.max_price,source=excluded.source,source_url=excluded.source_url,
                price_date=excluded.price_date,is_placeholder=0,note=excluded.note""",
                (row["code"].strip(), row["name"].strip(), row["keywords"].strip(), row["kind"], row["unit"].strip(), lo, hi,
                 row["source"].strip(), (row.get("source_url") or "").strip() or None, row["price_date"].strip(), (row.get("note") or "").strip() or None))
            n += 1
    print(f"Импортировано записей: {n}")

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
