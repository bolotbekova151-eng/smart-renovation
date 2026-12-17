from pathlib import Path
import math
import os
from fastapi import FastAPI,File,Form,HTTPException,UploadFile,Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from db import get_conn,init_db
from parser import PDFParseError,extract_text_from_pdf,inspect_estimate_text
from planner import build_plan
import chat
from recognizer import RecognitionError,RecognitionUnavailable,pdf_to_images,recognize
from pricecheck import analysis_from_lines,build_report
from schemas import ChatRequest,CheckLinesRequest,CheckTextRequest,EstimateRequest,MaterialCalculationRequest
app=FastAPI(title="Smart Renovation API",version="2.0.0",description="Планирование полного или частичного ремонта, список покупок и проверка сметы.")
app.add_middleware(CORSMiddleware,allow_origins=["http://localhost:5173","http://127.0.0.1:5173",*[o.strip().rstrip("/") for o in os.environ.get("FRONTEND_URL","").split(",") if o.strip()]],allow_credentials=True,allow_methods=["GET","POST","OPTIONS"],allow_headers=["*"])

@app.exception_handler(HTTPException)
async def http_error_handler(request: Request, exc: HTTPException):
    message = exc.detail if isinstance(exc.detail, str) else "Запрос не может быть обработан"
    details = exc.detail if not isinstance(exc.detail, str) else None
    return JSONResponse(status_code=exc.status_code, content={"error": {"code": "http_error", "message": message, "details": details}})

@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content=jsonable_encoder({"error": {"code": "validation_error", "message": "Проверьте введённые данные", "details": exc.errors()}}))

init_db()
MAX_PDF_BYTES=10*1024*1024
@app.get("/", response_model=dict)
def root(): return {"name":"Smart Renovation API","version":app.version,"docs":"/docs","health":"/health"}
@app.get("/health", response_model=dict)
def health():
    with get_conn() as c: c.execute("SELECT 1").fetchone()
    return {"status":"ok","database":"sqlite","api_version":app.version}
@app.get("/rooms", response_model=list[dict])
def rooms(): return [{"code":k,"name":v} for k,v in [("living_room","Гостиная"),("bedroom","Спальня"),("kitchen","Кухня"),("bathroom","Ванная"),("hallway","Коридор"),("other","Другое")]]
@app.get("/surfaces", response_model=list[dict])
def surfaces(): return [{"code":"wall","name":"Стена","unit":"м²"},{"code":"floor","name":"Пол","unit":"м²"},{"code":"ceiling","name":"Потолок","unit":"м²"}]
@app.get("/sections", response_model=list[dict])
def sections():
    with get_conn() as c: rows=c.execute("SELECT code,name FROM sections ORDER BY rowid").fetchall()
    return [dict(r) for r in rows]
@app.get("/materials", response_model=list[dict])
def materials(surface:str|None=None,category:str|None=None,include_unverified:bool=False):
    # По умолчанию показываем только демонстрационные и проверенные записи.
    # Старый импортированный каталог доступен лишь по явному запросу.
    q="SELECT id,name,category,compatible_surface,unit,price_kgs,coverage_per_unit,waste_percent,source,price_date,is_placeholder FROM materials WHERE 1=1"; p=[]
    if not include_unverified:
        q += " AND (source IS NULL OR source != 'legacy catalog; unverified')"
    if surface:
        if surface not in ("wall","floor","ceiling"): raise HTTPException(422,"surface должен быть wall, floor или ceiling")
        q+=" AND (compatible_surface IS NULL OR compatible_surface=?)"; p.append(surface)
    if category: q+=" AND category=?"; p.append(category)
    q+=" ORDER BY category,name"
    with get_conn() as c: rows=c.execute(q,p).fetchall()
    return [{**dict(r),"is_placeholder":bool(r["is_placeholder"])} for r in rows]
DISCRETE_UNITS=("мешок","упаковка","рулон","шт.","штука")  # продаются только целыми штуками
def _ceil(x): return math.ceil(round(x,9))  # round защищает от ошибок float: 4.0000000001 -> 4
def calc(c,mid,area,waste=None,perimeter=None,surface=None):
    """Расчёт одного материала.
    needed_quantity   — сколько нужно по норме расхода с запасом;
    purchase_quantity — сколько реально купить (с учётом размера упаковки).
    status: ok | needs_input | no_consumption_data | no_price"""
    r=c.execute("SELECT * FROM materials WHERE id=?",(mid,)).fetchone()
    if r is None: raise HTTPException(404,f"Материал с id={mid} не найден")
    if r["source"] == "legacy catalog; unverified":
        raise HTTPException(409,"Этот материал из старого каталога не проверен и не может использоваться в расчёте.")
    if surface and r["compatible_surface"] and r["compatible_surface"]!=surface:
        raise HTTPException(422,f"Материал «{r['name']}» предназначен для поверхности «{r['compatible_surface']}», а не «{surface}».")
    w=waste if waste is not None else (r["waste_percent"] or 0)
    basis=r["quantity_basis"] or "area"
    base=perimeter if basis=="perimeter" else area   # от чего считаем: площадь или периметр
    pack=r["pack_size"] or (1 if r["unit"] in DISCRETE_UNITS else None)
    item={"material_id":r["id"],"name":r["name"],"unit":r["unit"],"status":"ok","quantity_basis":basis,"basis_value":base,
          "needed_quantity":None,"pack_size":pack,"packs_to_buy":None,"purchase_quantity":None,"waste_percent":w,
          "price_per_unit_kgs":r["price_kgs"],"estimated_total_kgs":None,"is_placeholder":bool(r["is_placeholder"]),
          "source":r["source"],"price_date":r["price_date"],"note":None}
    if base is None:
        item.update(status="needs_input",note="Для расчёта нужен периметр комнаты: укажите perimeter_m у поверхности floor. Количество не рассчитано, чтобы не выдавать неверное число.")
        return item
    if not r["coverage_per_unit"] or r["coverage_per_unit"]<=0:
        item.update(status="no_consumption_data",note="Не задан расход материала на единицу."); return item
    needed=base/r["coverage_per_unit"]*(1+w/100)
    if pack:
        packs=_ceil(needed/pack); purchase=round(packs*pack,2); item["packs_to_buy"]=packs
    else:
        purchase=math.ceil(round(needed*100,6))/100   # продаётся на вес/объём/метраж — округляем до сотых
    item.update(needed_quantity=round(needed,2),purchase_quantity=purchase)
    if r["price_kgs"] is None: item.update(status="no_price",note="Для материала не задана цена.")
    else: item["estimated_total_kgs"]=round(purchase*r["price_kgs"],2)
    if basis=="perimeter": item["note"]="Двери и проёмы не вычитаются: количество указано с небольшим запасом."
    return item
@app.post("/materials/calculate", response_model=dict)
def calculate(req:MaterialCalculationRequest):
    with get_conn() as c: return calc(c,req.material_id,req.area_m2,req.waste_percent,req.perimeter_m,req.surface)

@app.get("/materials/recommendations", response_model=dict)
def material_recommendations(material_id:int):
    with get_conn() as c:
        parent=c.execute("SELECT id,name FROM materials WHERE id=?",(material_id,)).fetchone()
        if parent is None: raise HTTPException(404,"Материал не найден")
        checked=c.execute("SELECT source FROM materials WHERE id=?",(material_id,)).fetchone()
        if checked and checked["source"] == "legacy catalog; unverified":
            raise HTTPException(409,"Материал из старого непроверенного каталога недоступен.")
        rows=c.execute("""SELECT m.id,m.name,m.unit,m.price_kgs,m.coverage_per_unit,m.waste_percent,
            m.source,m.price_date,m.is_placeholder
            FROM material_dependencies d JOIN materials m ON m.id=d.child_material_id
            WHERE d.parent_material_id=? ORDER BY m.name""",(material_id,)).fetchall()
    return {"selected_material":dict(parent),"recommended_materials":[{**dict(r),"is_placeholder":bool(r["is_placeholder"])} for r in rows]}

@app.get("/labor-rates", response_model=list[dict])
def labor_rates():
    with get_conn() as c:
        rows=c.execute("SELECT work_code,unit,min_price,max_price,source,price_date,is_placeholder FROM labor_rates ORDER BY work_code").fetchall()
    return [{**dict(r),"is_placeholder":bool(r["is_placeholder"])} for r in rows]
LABOR_CODE={"wall":"wall_finish","floor":"floor_finish","ceiling":"ceiling_finish"}
def summarize_costs(purchases,labor_items,unpriced):
    """Сводка стоимости: материалы / работы / не включено / итог min–max."""
    ok=[x for x in purchases if x["status"]=="ok"]
    verified=round(sum(x["estimated_total_kgs"] for x in ok if not x["is_placeholder"]),2)
    demo=round(sum(x["estimated_total_kgs"] for x in ok if x["is_placeholder"]),2)
    materials=round(verified+demo,2)
    lmin=round(sum(x["min_kgs"] for x in labor_items),2); lmax=round(sum(x["max_kgs"] for x in labor_items),2)
    any_demo=any(x["is_placeholder"] for x in ok) or any(x["is_placeholder"] for x in labor_items)
    return {"currency":"KGS",
        "materials":{"verified_kgs":verified,"demo_kgs":demo,"total_kgs":materials},
        "labor":{"min_kgs":lmin,"max_kgs":lmax,"is_placeholder":any(x["is_placeholder"] for x in labor_items),"items":labor_items},
        "unpriced_items":unpriced,
        "total":{"min_kgs":round(materials+lmin,2),"max_kgs":round(materials+lmax,2),"is_complete":not unpriced},
        "price_mode":"DEMO_ONLY" if any_demo else ("VERIFIED" if (ok or labor_items) else "NO_PRICES")}
@app.post("/estimate", response_model=dict)
def estimate(req:EstimateRequest):
    plan=build_plan(req.scenario,req.surfaces,req.needs_electrical,req.needs_plumbing,req.include_delivery,req.include_waste_removal)
    purchases=[]; warnings=[]; unpriced=[]; labor_items=[]
    with get_conn() as c:
        for s in req.surfaces:
            if s.material_id is None:
                warnings.append(f"Для поверхности «{s.surface}» материал ещё не выбран: стоимость материалов не включена.")
                unpriced.append(f"Поверхность «{s.surface}»: материал не выбран"); continue
            item=calc(c,s.material_id,s.area_m2,s.waste_percent,s.perimeter_m,s.surface)
            item.update({"surface":s.surface,"area_m2":s.area_m2,"role":"main_material"}); purchases.append(item)
            deps=c.execute("SELECT m.id FROM material_dependencies d JOIN materials m ON m.id=d.child_material_id WHERE d.parent_material_id=? ORDER BY m.name",(s.material_id,)).fetchall()
            for dep in deps:
                di=calc(c,dep["id"],s.area_m2,None,s.perimeter_m,s.surface)
                di.update({"surface":s.surface,"area_m2":s.area_m2,"role":"recommended_accessory"}); purchases.append(di)
        # Работы зависят от площади, а не от выбранного материала, поэтому считаются для каждой поверхности.
        for s in req.surfaces:
            code=LABOR_CODE[s.surface]
            rate=c.execute("SELECT min_price,max_price,unit,is_placeholder FROM labor_rates WHERE work_code=?",(code,)).fetchone()
            if rate is None:
                warnings.append(f"Нет ставки работ для поверхности «{s.surface}»: работы не включены в итог."); unpriced.append(f"Работы: {s.surface}"); continue
            labor_items.append({"surface":s.surface,"work_code":code,"area_m2":s.area_m2,"unit":rate["unit"],
                "min_kgs":round(s.area_m2*rate["min_price"],2),"max_kgs":round(s.area_m2*rate["max_price"],2),"is_placeholder":bool(rate["is_placeholder"])})
    for x in purchases:
        if x["status"]!="ok":
            unpriced.append(f"{x['name']} ({x['surface']})")
            warnings.append(f"«{x['name']}»: {x['note']}")
    # Enrich surface-specific plan stages with the exact purchase-list entries
    # returned by the same estimate calculation (no duplicate price logic).
    for stage in plan:
        if stage.get("code") in ("wall_finish", "floor_finish", "ceiling_finish"):
            stage["materials"] = [
                {"material_id": item["material_id"], "name": item["name"],
                 "quantity": item["purchase_quantity"], "unit": item["unit"],
                 "status": item["status"], "role": item["role"]}
                for item in purchases if item["surface"] == stage["surface"]
            ]
    costs=summarize_costs(purchases,labor_items,unpriced)
    costs["not_included"]=["delivery","waste_removal"]+(["electrical"] if req.needs_electrical else [])+(["plumbing"] if req.needs_plumbing else [])
    if costs["price_mode"]=="DEMO_ONLY":
        warnings.append("Цены и ставки демонстрационные (DEMO_ONLY), не являются подтверждёнными рыночными ценами.")
    warnings.append("В итог не входят: доставка, вывоз мусора"+(", электрика" if req.needs_electrical else "")+(", сантехника" if req.needs_plumbing else "")+" — для них пока нет тарифов.")
    return {"scenario":req.scenario,"room_type":req.room_type,"surfaces":[s.model_dump() for s in req.surfaces],"plan":plan,"purchase_list":purchases,"costs":costs,"warnings":warnings,"is_preliminary":True,"price_mode":costs["price_mode"]}
@app.post("/check-estimate", response_model=dict)
async def check_estimate(file:UploadFile=File(...),room_type:str|None=Form(None),area_m2:float|None=Form(None)):
    name=file.filename or ""
    if Path(name).suffix.lower()!=".pdf" or file.content_type not in ("application/pdf","application/octet-stream",None): raise HTTPException(415,"Поддерживается только PDF-файл")
    data=await file.read(MAX_PDF_BYTES+1)
    if len(data)>MAX_PDF_BYTES: raise HTTPException(413,"Размер PDF не должен превышать 10 МБ")
    try: text=extract_text_from_pdf(data)
    except PDFParseError as e: raise HTTPException(422,str(e)) from e
    analysis=inspect_estimate_text(text)
    return {"status":"processed","filename":name,"room_type":room_type,"area_m2":area_m2,"raw_text":text,"analysis":analysis,"report":build_report(analysis),"limitations":["Проверка предварительная: извлекаются текстовые позиции, разделы и числа.","Цены сравниваются со справочником ориентиров; условные ориентиры помечены как демонстрационные.","OCR сканов не подключён: для фото используйте ввод строк вручную (/check-lines).","Отсутствие раздела в смете не доказывает, что работа необходима."]}
IMAGE_TYPES={".jpg",".jpeg",".png",".webp"}
@app.post("/recognize-estimate", response_model=dict)
def recognize_estimate(file:UploadFile=File(...)):
    """Фото или скан сметы -> строки для проверки пользователем. Дальше: POST /check-lines."""
    suffix=Path(file.filename or "").suffix.lower()
    if suffix!=".pdf" and suffix not in IMAGE_TYPES: raise HTTPException(415,"Поддерживаются JPG, PNG, WEBP и PDF")
    data=file.file.read(MAX_PDF_BYTES+1)
    if len(data)>MAX_PDF_BYTES: raise HTTPException(413,"Размер файла не должен превышать 10 МБ")
    try: return recognize(pdf_to_images(data) if suffix==".pdf" else [data])
    except RecognitionUnavailable as e: raise HTTPException(503,str(e)) from e
    except RecognitionError as e: raise HTTPException(422,str(e)) from e
@app.post("/chat", response_model=dict)
def chat_endpoint(req:ChatRequest,request:Request):
    """Вопросы по результатам проверки сметы; отвечает только по переданному отчёту."""
    ip=request.client.host if request.client else "unknown"
    if not chat.check_rate(ip): raise HTTPException(429,"Слишком много вопросов. Подождите минуту.")
    try: text=chat.answer(req.question,req.context,[t.model_dump() for t in req.history])
    except RecognitionUnavailable as e: raise HTTPException(503,str(e)) from e
    return {"answer":text,"note":"Ответ ИИ ориентировочный и не заменяет консультацию специалиста."}
@app.post("/check-lines", response_model=dict)
def check_lines(req:CheckLinesRequest):
    """Проверка строк сметы, введённых или исправленных пользователем (в том числе после внешнего OCR)."""
    analysis=analysis_from_lines([l.model_dump() for l in req.lines],req.declared_total_kgs)
    return {"status":"processed","analysis":analysis,"report":build_report(analysis)}
@app.post("/check-text", response_model=dict)
def check_text(req:CheckTextRequest):
    """Проверка сметы из вставленного текста (например, скопированного с фото через распознавание в телефоне или из мессенджера)."""
    analysis=inspect_estimate_text(req.text)
    return {"status":"processed","filename":"вставленный текст","raw_text":req.text,"analysis":analysis,"report":build_report(analysis)}
@app.get("/price-refs", response_model=list[dict])
def price_refs():
    with get_conn() as c: rows=c.execute("SELECT code,name,kind,unit,min_price,max_price,source,source_url,price_date,is_placeholder,note FROM price_refs ORDER BY kind,name").fetchall()
    return [{**dict(r),"is_placeholder":bool(r["is_placeholder"])} for r in rows]
