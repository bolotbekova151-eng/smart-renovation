"""Этап A: плинтус по периметру, совместимость материалов, упаковки, структура стоимости, миграция БД."""
import shutil
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import db
import main
from main import summarize_costs

client = TestClient(main.app)


def mat(name_part):
    """Найти демо-материал по части названия."""
    return next(m for m in client.get("/materials").json() if name_part in m["name"])


def estimate(surfaces, **extra):
    body = {"scenario": "partial", "room_type": "bedroom", "surfaces": surfaces, **extra}
    return client.post("/estimate", json=body)


def item(resp, name_part):
    return next(x for x in resp.json()["purchase_list"] if name_part in x["name"])


# ---------- 1. Плинтус: только по периметру ----------
def test_skirting_without_perimeter_needs_input():
    r = estimate([{"surface": "floor", "area_m2": 16, "material_id": mat("Ламинат")["id"]}])
    assert r.status_code == 200
    s = item(r, "Плинтус")
    assert s["status"] == "needs_input"
    assert s["purchase_quantity"] is None and s["estimated_total_kgs"] is None
    assert any("периметр" in w for w in r.json()["warnings"])
    assert any("Плинтус" in u for u in r.json()["costs"]["unpriced_items"])
    assert r.json()["costs"]["total"]["is_complete"] is False


def test_skirting_uses_perimeter_not_area():
    # Комната 4x4: площадь 16, периметр 16 -> 16*1.05=16.8 м -> 7 планок по 2.5 м = 17.5 м
    r = estimate([{"surface": "floor", "area_m2": 16, "perimeter_m": 16, "material_id": mat("Ламинат")["id"]}])
    s = item(r, "Плинтус")
    assert s["status"] == "ok" and s["quantity_basis"] == "perimeter" and s["basis_value"] == 16
    assert s["needed_quantity"] == 16.8 and s["packs_to_buy"] == 7 and s["purchase_quantity"] == 17.5
    assert s["estimated_total_kgs"] == 17.5 * 110


def test_skirting_result_differs_from_area_for_long_room():
    # Узкая комната 2x8: площадь 16, периметр 20 — результат должен зависеть от периметра
    r = estimate([{"surface": "floor", "area_m2": 16, "perimeter_m": 20, "material_id": mat("Ламинат")["id"]}])
    assert item(r, "Плинтус")["needed_quantity"] == 21.0


def test_perimeter_validation():
    base = {"surface": "floor", "area_m2": 16, "material_id": 3}
    assert estimate([{**base, "perimeter_m": 5}]).status_code == 422       # меньше квадрата 4x4
    assert estimate([{**base, "perimeter_m": -1}]).status_code == 422
    assert estimate([{**base, "perimeter_m": 0}]).status_code == 422
    wall = {"surface": "wall", "area_m2": 16, "perimeter_m": 16}
    assert estimate([wall]).status_code == 422                              # периметр только для пола
    assert estimate([{**base, "perimeter_m": 16}]).status_code == 200


def test_old_requests_without_perimeter_still_work():
    r = estimate([{"surface": "floor", "area_m2": 12, "material_id": mat("Керамическая плитка")["id"]}])
    assert r.status_code == 200 and r.json()["costs"]["total"]["is_complete"] is True


# ---------- 2. Совместимость материала и поверхности ----------
def test_incompatible_material_is_rejected_in_estimate():
    r = estimate([{"surface": "floor", "area_m2": 10, "material_id": mat("Краска")["id"]}])
    assert r.status_code == 422 and "wall" in r.json()["error"]["message"]


def test_incompatible_material_is_rejected_in_calculate():
    paint = mat("Краска")["id"]
    assert client.post("/materials/calculate", json={"material_id": paint, "area_m2": 10, "surface": "ceiling"}).status_code == 422
    assert client.post("/materials/calculate", json={"material_id": paint, "area_m2": 10, "surface": "wall"}).status_code == 200
    assert client.post("/materials/calculate", json={"material_id": paint, "area_m2": 10}).status_code == 200  # без surface как раньше


def test_all_catalog_dependencies_match_parent_surface():
    with db.get_conn() as c:
        rows = c.execute("""SELECT p.name pn,p.compatible_surface ps,ch.name cn,ch.compatible_surface cs
            FROM material_dependencies d JOIN materials p ON p.id=d.parent_material_id
            JOIN materials ch ON ch.id=d.child_material_id""").fetchall()
    assert rows
    for r in rows:
        assert r["ps"] == r["cs"], f"{r['cn']} не подходит к поверхности {r['ps']} материала {r['pn']}"


# ---------- 3. Необходимое количество и количество к покупке ----------
def test_bags_round_up_and_show_both_quantities():
    r = client.post("/materials/calculate", json={"material_id": mat("Клей плиточный")["id"], "area_m2": 12}).json()
    assert r["needed_quantity"] == 3.15 and r["purchase_quantity"] == 4 and r["packs_to_buy"] == 4
    assert r["estimated_total_kgs"] == 4 * 650


def test_paint_is_bought_in_cans():
    # 35 м2 / 8 м2 на л * 1.10 = 4.8125 л -> 1 банка по 5 л
    r = client.post("/materials/calculate", json={"material_id": mat("Краска")["id"], "area_m2": 35}).json()
    assert r["needed_quantity"] == 4.81 and r["pack_size"] == 5 and r["packs_to_buy"] == 1 and r["purchase_quantity"] == 5
    assert r["estimated_total_kgs"] == 5 * 450
    # 45 м2 -> 6.1875 л -> 2 банки = 10 л
    r = client.post("/materials/calculate", json={"material_id": mat("Краска")["id"], "area_m2": 45}).json()
    assert r["packs_to_buy"] == 2 and r["purchase_quantity"] == 10


def test_area_materials_without_pack_round_up_to_hundredths():
    r = client.post("/materials/calculate", json={"material_id": mat("Ламинат")["id"], "area_m2": 10.01}).json()
    assert r["pack_size"] is None and r["packs_to_buy"] is None
    assert r["needed_quantity"] == 10.81 and r["purchase_quantity"] == 10.82  # 10.8108 -> купить вверх


def test_exact_pack_boundary_is_not_bumped_up():
    # 4 м2 клея без запаса = ровно 1 мешок, а не 2
    r = client.post("/materials/calculate", json={"material_id": mat("Клей плиточный")["id"], "area_m2": 4, "waste_percent": 0}).json()
    assert r["packs_to_buy"] == 1


def test_waste_percent_zero_is_respected():
    r = client.post("/materials/calculate", json={"material_id": mat("Ламинат")["id"], "area_m2": 10, "waste_percent": 0}).json()
    assert r["needed_quantity"] == 10 and r["waste_percent"] == 0


def test_invalid_inputs():
    assert client.post("/materials/calculate", json={"material_id": 999, "area_m2": 10}).status_code == 404
    assert client.post("/materials/calculate", json={"material_id": 3, "area_m2": 0}).status_code == 422
    assert client.post("/materials/calculate", json={"material_id": 3, "area_m2": -5}).status_code == 422


# ---------- 4. Структура стоимости ----------
def test_costs_structure_and_totals():
    r = estimate([{"surface": "floor", "area_m2": 12, "material_id": mat("Керамическая плитка")["id"]}]).json()
    c = r["costs"]
    assert set(c) == {"currency", "materials", "labor", "unpriced_items", "total", "price_mode", "not_included"}
    items = [x["estimated_total_kgs"] for x in r["purchase_list"]]
    assert c["materials"]["total_kgs"] == round(sum(items), 2)
    assert c["materials"]["demo_kgs"] == c["materials"]["total_kgs"] and c["materials"]["verified_kgs"] == 0
    assert c["labor"]["min_kgs"] == 12 * 450 and c["labor"]["max_kgs"] == 12 * 800
    assert c["total"]["min_kgs"] == round(c["materials"]["total_kgs"] + 5400, 2)
    assert c["total"]["max_kgs"] == round(c["materials"]["total_kgs"] + 9600, 2)
    assert c["total"]["min_kgs"] < c["total"]["max_kgs"]
    assert r["price_mode"] == "DEMO_ONLY" and any("DEMO_ONLY" in w for w in r["warnings"])
    assert "labor_estimate" not in r


def test_surface_without_material_marks_total_incomplete():
    r = estimate([{"surface": "wall", "area_m2": 20}]).json()
    assert r["purchase_list"] == [] and r["costs"]["materials"]["total_kgs"] == 0
    assert r["costs"]["total"]["is_complete"] is False and r["costs"]["unpriced_items"]
    assert r["costs"]["labor"]["items"][0]["surface"] == "wall"


def test_not_included_lists_unpriced_extras():
    r = estimate([{"surface": "floor", "area_m2": 10}], needs_electrical=True, include_delivery=True).json()
    assert r["costs"]["not_included"] == ["delivery", "waste_removal", "electrical"]


def test_multiple_surfaces_are_summed():
    r = estimate([{"surface": "wall", "area_m2": 35, "material_id": mat("Краска")["id"]},
                  {"surface": "ceiling", "area_m2": 16, "material_id": mat("Натяжной потолок")["id"]}]).json()
    assert {x["surface"] for x in r["purchase_list"]} == {"wall", "ceiling"}
    assert r["costs"]["labor"]["min_kgs"] == 35 * 350 + 16 * 300


def test_summarize_costs_verified_vs_demo_and_modes():
    base = {"status": "ok", "estimated_total_kgs": 100.0}
    s = summarize_costs([{**base, "is_placeholder": False}, {**base, "estimated_total_kgs": 50.0, "is_placeholder": True}], [], [])
    assert s["materials"] == {"verified_kgs": 100.0, "demo_kgs": 50.0, "total_kgs": 150.0} and s["price_mode"] == "DEMO_ONLY"
    s = summarize_costs([{**base, "is_placeholder": False}], [], [])
    assert s["price_mode"] == "VERIFIED" and s["total"]["is_complete"] is True
    assert summarize_costs([], [], ["x"])["price_mode"] == "NO_PRICES"
    s = summarize_costs([{**base, "is_placeholder": False}, {"status": "needs_input", "estimated_total_kgs": None, "is_placeholder": True}], [], ["x"])
    assert s["materials"]["total_kgs"] == 100.0 and s["total"]["is_complete"] is False


def test_legacy_material_still_blocked_in_estimate():
    legacy = next(m for m in client.get("/materials?include_unverified=true").json() if m["source"] == "legacy catalog; unverified")
    assert estimate([{"surface": "floor", "area_m2": 10, "material_id": legacy["id"]}]).status_code == 409


# ---------- 5. Безопасная миграция БД ----------
def test_migration_keeps_old_data_and_is_idempotent(tmp_path, monkeypatch):
    old = Path(__file__).parent / "fixtures" / "reference_v7.db"   # настоящая БД версии v7 (до Этапа A)
    work = tmp_path / "reference.db"
    shutil.copy(old, work)
    with sqlite3.connect(work) as c:
        before = c.execute("SELECT id,name,unit,price_kgs,source FROM materials ORDER BY id").fetchall()
        assert "quantity_basis" not in {r[1] for r in c.execute("PRAGMA table_info(materials)")}
    monkeypatch.setattr(db, "DB_PATH", work)
    db.init_db(); db.init_db()   # дважды: миграция должна быть повторяемой
    with sqlite3.connect(work) as c:
        cols = {r[1] for r in c.execute("PRAGMA table_info(materials)")}
        assert {"quantity_basis", "pack_size"} <= cols
        after = c.execute("SELECT id,name,unit,price_kgs,source FROM materials ORDER BY id").fetchall()
        assert after == before                                          # ни одна строка не изменилась
        assert c.execute("SELECT quantity_basis,pack_size FROM materials WHERE name LIKE 'Плинтус%'").fetchone() == ("perimeter", 2.5)
        assert c.execute("SELECT COUNT(*) FROM material_dependencies").fetchone()[0] == 6
        assert c.execute("SELECT COUNT(*) FROM labor_rates").fetchone()[0] == 4


def test_planner_uses_fixed_ceiling_wall_floor_order():
    response = estimate([
        {"surface": "floor", "area_m2": 12, "condition": "unfinished"},
        {"surface": "wall", "area_m2": 20, "condition": "unfinished"},
        {"surface": "ceiling", "area_m2": 12, "condition": "unfinished"},
    ])
    assert response.status_code == 200
    plan = response.json()["plan"]
    finishes = [item["surface"] for item in plan if item["code"] in {"wall_finish", "floor_finish", "ceiling_finish"}]
    assert finishes == ["ceiling", "wall", "floor"]
    assert [item["order"] for item in plan] == list(range(1, len(plan) + 1))


def test_planner_includes_actions_and_surface_fields():
    response = estimate([{"surface": "wall", "area_m2": 20, "condition": "unfinished", "material_id": mat("Краска")["id"]}])
    assert response.status_code == 200
    stage = next(item for item in response.json()["plan"] if item["code"] == "wall_finish")
    assert stage["surface"] == "wall"
    assert stage["actions"]
    assert stage["materials"][0]["material_id"] == mat("Краска")["id"]


def test_planner_respects_ready_surface_condition():
    response = estimate([{"surface": "wall", "area_m2": 20, "condition": "ready"}])
    assert response.status_code == 200
    codes = [item["code"] for item in response.json()["plan"]]
    assert "preparation" not in codes
    assert "wall_preparation" not in codes
    assert "wall_repair" not in codes
    assert "wall_finish" not in codes


def test_planner_adds_repair_stage_for_damaged_surface():
    response = estimate([{"surface": "wall", "area_m2": 20, "condition": "needs_repair"}])
    assert response.status_code == 200
    codes = [item["code"] for item in response.json()["plan"]]
    assert "wall_repair" in codes
    assert "wall_preparation" not in codes


def test_duplicate_surfaces_are_rejected():
    response = estimate([
        {"surface": "wall", "area_m2": 20},
        {"surface": "wall", "area_m2": 10},
    ])
    assert response.status_code == 422


def test_unknown_request_fields_are_rejected():
    response = client.post("/estimate", json={
        "scenario": "partial", "room_type": "bedroom", "level": "premium",
        "surfaces": [{"surface": "wall", "area_m2": 20}],
    })
    assert response.status_code == 422


def test_error_response_has_consistent_shape():
    response = client.post("/estimate", json={
        "scenario": "partial", "room_type": "bedroom", "surfaces": [{"surface": "wall", "area_m2": 0}]
    })
    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == "validation_error"
    assert body["error"]["message"]


def test_plan_stage_materials_are_enriched_from_purchase_list():
    paint = mat("Краска")
    response = estimate([{"surface": "wall", "area_m2": 20, "material_id": paint["id"]}])
    assert response.status_code == 200
    stage = next(x for x in response.json()["plan"] if x["code"] == "wall_finish")
    assert any(x["material_id"] == paint["id"] and x["name"] == paint["name"] for x in stage["materials"])


def test_api_tests_use_temporary_database():
    from db import DB_PATH
    assert DB_PATH.name.startswith("smart_renovation_pytest_")
    assert DB_PATH.name != "reference.db"
