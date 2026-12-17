from pathlib import Path
import os
import sqlite3
DB_PATH = Path(os.environ.get("SMART_RENOVATION_DB", Path(__file__).resolve().parent / "reference.db")).resolve()
DEMO_MATERIALS = [
    ("Керамическая плитка (пример)", "м²", "finish", "floor", 1200, 1.0, 10),
    ("Ламинат (пример)", "м²", "finish", "floor", 950, 1.0, 8),
    ("Краска интерьерная (пример)", "л", "finish", "wall", 450, 8.0, 10),
    ("Штукатурка гипсовая 30 кг (пример)", "мешок", "base", "wall", 450, 1.5, 10),
    ("Клей плиточный 25 кг (пример)", "мешок", "auxiliary", "floor", 650, 4.0, 5),
    ("Затирка для швов (пример)", "кг", "auxiliary", "floor", 180, 5.0, 5),
    ("Крестики для плитки (пример)", "упаковка", "auxiliary", "floor", 120, 20.0, 5),
    ("Грунтовка универсальная (пример)", "л", "base", "wall", 160, 10.0, 10),
    ("Шпаклёвка финишная 20 кг (пример)", "мешок", "base", "wall", 520, 8.0, 10),
    ("Подложка под ламинат (пример)", "м²", "auxiliary", "floor", 90, 1.0, 5),
    ("Плинтус напольный (пример)", "пог. м", "auxiliary", "floor", 110, 1.0, 5),
    ("Потолочная грунтовка (пример)", "л", "base", "ceiling", 170, 10.0, 10),
    ("Натяжной потолок (пример)", "м²", "finish", "ceiling", 850, 1.0, 5),
]
DEMO_SOURCE = "DEMO — условная цена для прототипа"
# Дополнительные ДЕМО-параметры (не рыночные данные!): на чём основан расчёт и каким размером
# упаковки продаётся материал. pack_size — в единицах материала (л, кг, пог. м).
# Для мешков/упаковок/рулонов/штук упаковкой считается сама единица, pack_size не нужен.
DEMO_MATERIAL_EXTRAS = {
    "Краска интерьерная (пример)": ("area", 5),
    "Грунтовка универсальная (пример)": ("area", 5),
    "Потолочная грунтовка (пример)": ("area", 5),
    "Затирка для швов (пример)": ("area", 2),
    "Плинтус напольный (пример)": ("perimeter", 2.5),
}
DEMO_LABOR = [
    ("wall_finish", "м²", 350, 650),
    ("floor_finish", "м²", 450, 800),
    ("ceiling_finish", "м²", 300, 550),
    ("preparation", "м²", 150, 300),
]
SECTIONS = [("preparation","Подготовка и демонтаж"),("electrical","Электрика"),("plumbing","Сантехника"),("wall_finish","Отделка стен"),("floor_finish","Отделка пола"),("ceiling_finish","Отделка потолка"),("final_work","Завершающие работы"),("delivery","Доставка"),("waste_removal","Вывоз мусора")]
# Справочник ориентиров для проверки сметы. is_placeholder=1 — условные значения
# (не рыночные данные): в отчёте они подписаны как демонстрационные.
# Реальные цены добавляйте через `python import_prices.py prices.csv`.
PRICE_REFS = [
    # code, name, keywords, kind, unit, min, max, source, url, date, placeholder, note
    ("rotband_30", "Штукатурка гипсовая Knauf Ротбанд 30 кг", "ротбанд,rotband,штукатурка гипсовая", "material", "мешок", 620, 725,
     "kurulushtsh.kg 620 с; shop.molotok.kg 660 с; max.kg 725 с (Бишкек)", "https://max.kg/item/137509/otdelochnyy-material-knauf-rotband-30kg", "2026-12-16", 0,
     "Три магазина Бишкека. Страница kurulushtsh.kg последний раз менялась 2024-05-28, цену стоит перепроверить."),
    ("tile", "Керамическая плитка", "плитка керамическая,плитка,плитк,керамогранит", "material", "м²", 900, 1500, "DEMO — условный ориентир", None, "2026-12-15", 1, None),
    ("tile_glue", "Клей плиточный 25 кг", "клей плиточный,клей для плитки,плиточный клей,клей", "material", "мешок", 500, 800, "DEMO — условный ориентир", None, "2026-12-15", 1, None),
    ("grout", "Затирка для швов", "затирка", "material", "кг", 140, 230, "DEMO — условный ориентир", None, "2026-12-15", 1, None),
    ("paint", "Краска интерьерная", "краска,краски", "material", "л", 350, 550, "DEMO — условный ориентир", None, "2026-12-15", 1, None),
    ("primer", "Грунтовка", "грунтовка,грунт", "material", "л", 120, 200, "DEMO — условный ориентир", None, "2026-12-15", 1, None),
    ("putty", "Шпаклёвка финишная 20 кг", "шпаклевка,шпаклёвка", "material", "мешок", 400, 650, "DEMO — условный ориентир", None, "2026-12-15", 1, None),
    ("work_tile", "Укладка плитки", "укладка плитк,укладк,облицовка", "work", "м²", 450, 800, "DEMO — условная ставка", None, "2026-12-15", 1, None),
    ("work_wall", "Отделка стен", "отделка стен,покраска стен,штукатурка стен", "work", "м²", 350, 650, "DEMO — условная ставка", None, "2026-12-15", 1, None),
    ("work_ceiling", "Отделка потолка", "отделка потолка,потолок", "work", "м²", 300, 550, "DEMO — условная ставка", None, "2026-12-15", 1, None),
    ("work_prep", "Подготовка основания", "подготовка основания,выравнивание,стяжка", "work", "м²", 150, 300, "DEMO — условная ставка", None, "2026-12-15", 1, None),
    ("work_demolition", "Демонтаж покрытия", "демонтаж", "work", "м²", 500, 900, "DEMO — условная ставка", None, "2026-12-15", 1, None),
]
def get_conn():
    c=sqlite3.connect(DB_PATH,timeout=10); c.row_factory=sqlite3.Row; c.execute("PRAGMA foreign_keys=ON"); return c
def cols(c,t): return {r[1] for r in c.execute(f"PRAGMA table_info({t})")}
def add(c,t,n,d):
    if n not in cols(c,t): c.execute(f"ALTER TABLE {t} ADD COLUMN {n} {d}")
def init_db():
    with get_conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS sections(code TEXT PRIMARY KEY,name TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS materials(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,unit TEXT NOT NULL DEFAULT 'шт.',category TEXT,compatible_surface TEXT,price_kgs REAL,coverage_per_unit REAL,waste_percent REAL NOT NULL DEFAULT 10,source TEXT,price_date TEXT,is_placeholder INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS labor_rates(id INTEGER PRIMARY KEY AUTOINCREMENT,work_code TEXT NOT NULL,unit TEXT NOT NULL,min_price REAL NOT NULL,max_price REAL NOT NULL,source TEXT,price_date TEXT,is_placeholder INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS material_dependencies(
            parent_material_id INTEGER NOT NULL REFERENCES materials(id),
            child_material_id INTEGER NOT NULL REFERENCES materials(id),
            PRIMARY KEY(parent_material_id, child_material_id)
        );
        """)
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_material_demo_unique ON materials(name, source)")
        for n,d in [("category","TEXT"),("compatible_surface","TEXT"),("price_kgs","REAL"),("coverage_per_unit","REAL"),("waste_percent","REAL NOT NULL DEFAULT 10"),("source","TEXT"),("price_date","TEXT"),("is_placeholder","INTEGER NOT NULL DEFAULT 1"),
                     # Этап A: безопасная миграция — только добавляем столбцы, данные не трогаем.
                     ("quantity_basis","TEXT NOT NULL DEFAULT 'area'"),("pack_size","REAL")]: add(c,"materials",n,d)
        legacy=Path(__file__).resolve().parent/"smart_estimate.db"
        if legacy.exists():
            old=sqlite3.connect(legacy)
            try:
                tabs={r[0] for r in old.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if "catalog_items" in tabs:
                    for name,unit,price in old.execute("SELECT name,unit,price FROM catalog_items"):
                        if not c.execute("SELECT 1 FROM materials WHERE name=? AND source='legacy catalog; unverified'",(name,)).fetchone():
                            c.execute("INSERT INTO materials(name,unit,price_kgs,source,is_placeholder) VALUES(?,?,?,'legacy catalog; unverified',1)",(name,unit or "шт.",price))
            finally: old.close()
        c.execute("""CREATE TABLE IF NOT EXISTS price_refs(code TEXT PRIMARY KEY,name TEXT NOT NULL,keywords TEXT NOT NULL,kind TEXT NOT NULL,unit TEXT NOT NULL,
            min_price REAL NOT NULL,max_price REAL NOT NULL,source TEXT NOT NULL,source_url TEXT,price_date TEXT NOT NULL,is_placeholder INTEGER NOT NULL DEFAULT 1,note TEXT)""")
        # INSERT OR IGNORE: ручные правки и импорт из CSV не затираются при перезапуске.
        c.executemany("INSERT OR IGNORE INTO price_refs(code,name,keywords,kind,unit,min_price,max_price,source,source_url,price_date,is_placeholder,note) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",PRICE_REFS)
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_labor_demo_unique ON labor_rates(work_code, source)")
        c.executemany("INSERT OR IGNORE INTO sections(code,name) VALUES(?,?)",SECTIONS)
        # Явно демонстрационные цены для MVP. Это не рыночные котировки.
        for name,unit,category,surface,price,coverage,waste in DEMO_MATERIALS:
            c.execute("""INSERT OR IGNORE INTO materials
                (name,unit,category,compatible_surface,price_kgs,coverage_per_unit,waste_percent,source,price_date,is_placeholder)
                VALUES(?,?,?,?,?,?,?,?,?,1)""",
                (name,unit,category,surface,price,coverage,waste,"DEMO — условная цена для прототипа","2026-12-15"))
        c.execute("DELETE FROM materials WHERE name='Штукатурка гипсовая (пример)' AND source='DEMO — условная цена для прототипа' AND EXISTS (SELECT 1 FROM materials newer WHERE newer.name='Штукатурка гипсовая 30 кг (пример)' AND newer.source='DEMO — условная цена для прототипа')")
        c.execute("UPDATE materials SET price_kgs=450,coverage_per_unit=1.5,unit='мешок',name='Штукатурка гипсовая 30 кг (пример)' WHERE name='Штукатурка гипсовая (пример)' AND source='DEMO — условная цена для прототипа'")
        for name,(basis,pack) in DEMO_MATERIAL_EXTRAS.items():
            c.execute("UPDATE materials SET quantity_basis=?,pack_size=COALESCE(pack_size,?) WHERE name=? AND source=?",(basis,pack,name,DEMO_SOURCE))
        # Комплекты сопутствующих материалов для демонстрационного сценария плитки.
        tile=c.execute("SELECT id FROM materials WHERE name='Керамическая плитка (пример)'").fetchone()
        if tile:
            for child_name in ("Клей плиточный 25 кг (пример)","Затирка для швов (пример)","Крестики для плитки (пример)"):
                child=c.execute("SELECT id FROM materials WHERE name=?",(child_name,)).fetchone()
                if child:
                    c.execute("INSERT OR IGNORE INTO material_dependencies(parent_material_id,child_material_id) VALUES(?,?)",(tile["id"],child["id"]))
        paint=c.execute("SELECT id FROM materials WHERE name='Краска интерьерная (пример)'").fetchone()
        if paint:
            primer=c.execute("SELECT id FROM materials WHERE name='Грунтовка универсальная (пример)'").fetchone()
            if primer:
                c.execute("INSERT OR IGNORE INTO material_dependencies(parent_material_id,child_material_id) VALUES(?,?)",(paint["id"],primer["id"]))
        laminate=c.execute("SELECT id FROM materials WHERE name='Ламинат (пример)'").fetchone()
        if laminate:
            for child_name in ("Подложка под ламинат (пример)","Плинтус напольный (пример)"):
                child=c.execute("SELECT id FROM materials WHERE name=?",(child_name,)).fetchone()
                if child:
                    c.execute("INSERT OR IGNORE INTO material_dependencies(parent_material_id,child_material_id) VALUES(?,?)",(laminate["id"],child["id"]))
        for code,unit,lo,hi in DEMO_LABOR:
            c.execute("""INSERT OR IGNORE INTO labor_rates
                (work_code,unit,min_price,max_price,source,price_date,is_placeholder)
                VALUES(?,?,?,?,?,?,1)""",
                (code,unit,lo,hi,"DEMO — условная ставка для прототипа","2026-12-15"))
