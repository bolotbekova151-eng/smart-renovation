from fastapi.testclient import TestClient
import main
client=TestClient(main.app)

def test_catalog_and_health():
    assert client.get("/health").status_code==200
    assert len(client.get("/rooms").json())==6
    assert {x["code"] for x in client.get("/surfaces").json()}=={"wall","floor","ceiling"}
    assert client.get("/materials").status_code==200

def test_partial_estimate_no_tier():
    r=client.post("/estimate",json={"scenario":"partial","room_type":"bathroom","surfaces":[{"surface":"floor","area_m2":12}]})
    assert r.status_code==200
    b=r.json()
    assert b["scenario"]=="partial" and b["plan"][0]["code"]=="preparation"
    assert "level" not in b

def test_full_room_stages():
    r=client.post("/estimate",json={"scenario":"full_room","room_type":"bedroom","surfaces":[{"surface":"wall","area_m2":35},{"surface":"floor","area_m2":16},{"surface":"ceiling","area_m2":16}],"needs_electrical":True})
    assert r.status_code==200
    codes={x["code"] for x in r.json()["plan"]}
    assert {"electrical","wall_finish","floor_finish","ceiling_finish"}.issubset(codes)
    assert "plumbing" not in codes

def test_validation():
    assert client.post("/estimate",json={"scenario":"partial","room_type":"bathroom","surfaces":[{"surface":"floor","area_m2":0}]}).status_code==422

def test_old_level_removed_from_check_estimate():
    from io import BytesIO
    from reportlab.pdfgen import canvas
    buf=BytesIO(); c=canvas.Canvas(buf); c.drawString(50,750,"демонтаж 5000 электрика 12000"); c.save()
    r=client.post("/check-estimate",data={"room_type":"bathroom","area_m2":"12"},files={"file":("a.pdf",buf.getvalue(),"application/pdf")})
    assert r.status_code==200 and "level" not in r.json()


def test_demo_prices_and_labor_are_explicit():
    mats=client.get("/materials?surface=floor").json()
    assert any(m["is_placeholder"] and m["price_kgs"] for m in mats)
    rates=client.get("/labor-rates").json()
    assert rates and all(r["is_placeholder"] for r in rates)
    tile = next(m for m in mats if "Керамическая плитка" in m["name"])
    r=client.post("/estimate",json={"scenario":"partial","room_type":"bathroom","surfaces":[{"surface":"floor","area_m2":12,"material_id":tile["id"]}]})
    assert r.status_code==200
    body=r.json()
    assert body["price_mode"]=="DEMO_ONLY"
    assert body["costs"]["total"]["min_kgs"] > 0
    assert body["warnings"]


def test_tile_material_recommendations_and_estimate_bundle():
    mats=client.get("/materials?surface=floor").json()
    tile=next(m for m in mats if "Керамическая плитка" in m["name"])
    rec=client.get(f"/materials/recommendations?material_id={tile['id']}").json()
    names={m["name"] for m in rec["recommended_materials"]}
    assert any("Клей плиточный" in n for n in names)
    assert any("Затирка" in n for n in names)
    assert any("Крестики" in n for n in names)
    response=client.post("/estimate",json={"scenario":"partial","room_type":"bathroom","surfaces":[{"surface":"floor","area_m2":12,"material_id":tile["id"]}]})
    assert response.status_code==200
    purchases=response.json()["purchase_list"]
    assert len(purchases)>=4
    assert sum(1 for x in purchases if x["role"]=="recommended_accessory")==3


def test_pdf_inspection_extracts_line_math_and_questions():
    from parser import inspect_estimate_text
    text = """Отделка ванной
Плитка 12 м2 1200 14400
Клей плиточный 4 мешка 650 2600
Итого: 17000
"""
    result = inspect_estimate_text(text)
    assert len(result["line_items"]) == 2
    assert result["arithmetic_issues"] == []
    assert result["declared_total_kgs"] == 17000
    assert result["questions_for_contractor"]

def test_pdf_inspection_flags_wrong_line_total():
    from parser import inspect_estimate_text
    result = inspect_estimate_text("Плитка 12 1200 13000")
    assert len(result["arithmetic_issues"]) == 1
    assert result["arithmetic_issues"][0]["calculated_total"] == 14400


def test_material_calculation_rounds_whole_packages_up():
    mats = client.get("/materials?surface=floor").json()
    adhesive = next(m for m in mats if "Клей плиточный 25 кг" in m["name"])
    response = client.post("/materials/calculate", json={"material_id": adhesive["id"], "area_m2": 12})
    assert response.status_code == 200
    body = response.json()
    # 12 м² / 4 м² на мешок + 5% запаса = 3.15, значит нужно 4 мешка.
    assert body["needed_quantity"] == 3.15 and body["purchase_quantity"] == 4 and body["packs_to_buy"] == 4
    assert body["estimated_total_kgs"] == 2600


def test_estimate_without_selected_material_returns_warning():
    response = client.post("/estimate", json={
        "scenario": "partial",
        "room_type": "bedroom",
        "surfaces": [{"surface": "wall", "area_m2": 20}]
    })
    assert response.status_code == 200
    body = response.json()
    assert body["purchase_list"] == []
    assert any("материал ещё не выбран" in warning for warning in body["warnings"])


def test_invalid_surface_is_rejected():
    response = client.post("/estimate", json={
        "scenario": "partial",
        "room_type": "bedroom",
        "surfaces": [{"surface": "window", "area_m2": 5}]
    })
    assert response.status_code == 422


def test_unverified_legacy_materials_are_hidden_by_default():
    default_catalog = client.get("/materials").json()
    assert all(m["source"] != "legacy catalog; unverified" for m in default_catalog)
    legacy_catalog = client.get("/materials?include_unverified=true").json()
    assert any(m["source"] == "legacy catalog; unverified" for m in legacy_catalog)


def test_unverified_legacy_material_cannot_be_used_for_calculation():
    legacy_catalog = client.get("/materials?include_unverified=true").json()
    legacy = next(m for m in legacy_catalog if m["source"] == "legacy catalog; unverified")
    response = client.post("/materials/calculate", json={"material_id": legacy["id"], "area_m2": 10})
    assert response.status_code == 409


def test_parser_space_thousands_vs_columns():
    from parser import inspect_estimate_text
    text = ("Демонтаж плитки м2 12 300 3600\nПлитка керамическая м2 12 1 200 14 400\n"
            "Клей мешок 6 650 3 900\nИтого: 21900")
    a = inspect_estimate_text(text)
    assert len(a["line_items"]) == 3
    assert a["arithmetic_issues"] == []
    assert a["parsed_line_totals_sum"] == 21900


def test_cors_allows_env_frontend(monkeypatch):
    import importlib, main
    monkeypatch.setenv("FRONTEND_URL", "https://x.vercel.app/")
    importlib.reload(main)
    from fastapi.testclient import TestClient
    r = TestClient(main.app).options("/health", headers={"Origin": "https://x.vercel.app", "Access-Control-Request-Method": "GET"})
    assert r.headers.get("access-control-allow-origin") == "https://x.vercel.app"
