from typing import Literal
import math
from pydantic import BaseModel,Field,ConfigDict,model_validator
class SurfaceInput(BaseModel):
    model_config=ConfigDict(str_strip_whitespace=True, extra="forbid")
    surface: Literal["wall","floor","ceiling"]
    area_m2: float=Field(gt=0,le=10000)
    condition: Literal["unfinished","needs_repair","ready"]="unfinished"
    material_id: int|None=Field(default=None,gt=0)
    waste_percent: float|None=Field(default=None,ge=0,le=50)
    # Периметр комнаты (м) — нужен только для материалов, которые считаются по длине (плинтус).
    perimeter_m: float|None=Field(default=None,gt=0,le=1000)
    @model_validator(mode="after")
    def check_perimeter(self):
        if self.perimeter_m is None: return self
        if self.surface!="floor": raise ValueError("perimeter_m можно указывать только для поверхности floor")
        # Периметр любой комнаты не меньше периметра квадрата той же площади.
        if self.perimeter_m < 4*math.sqrt(self.area_m2)*0.99: raise ValueError("perimeter_m слишком мал для такой площади пола: проверьте размеры")
        return self
class EstimateRequest(BaseModel):
    model_config=ConfigDict(str_strip_whitespace=True, extra="forbid")
    scenario: Literal["full_room","partial"]
    room_type: Literal["living_room","bedroom","kitchen","bathroom","hallway","other"]
    surfaces: list[SurfaceInput]=Field(min_length=1)
    needs_electrical: bool=False
    needs_plumbing: bool=False
    include_delivery: bool=False
    include_waste_removal: bool=False

    @model_validator(mode="after")
    def validate_unique_surfaces(self):
        selected = [item.surface for item in self.surfaces]
        if len(selected) != len(set(selected)):
            raise ValueError("Каждую поверхность можно указать только один раз")
        return self

class MaterialCalculationRequest(BaseModel):
    material_id: int=Field(gt=0)
    area_m2: float=Field(gt=0,le=10000)
    waste_percent: float|None=Field(default=None,ge=0,le=50)
    surface: Literal["wall","floor","ceiling"]|None=None  # если указана — проверяем, что материал подходит
    perimeter_m: float|None=Field(default=None,gt=0,le=1000)  # для материалов, считаемых по длине

    @model_validator(mode="after")
    def validate_perimeter(self):
        if self.perimeter_m is not None and self.surface not in (None, "floor"):
            raise ValueError("perimeter_m можно указывать только для поверхности floor")
        if self.perimeter_m is not None and self.perimeter_m < 4 * math.sqrt(self.area_m2) * 0.99:
            raise ValueError("perimeter_m слишком мал для указанной площади")
        return self



class LineIn(BaseModel):
    model_config=ConfigDict(str_strip_whitespace=True, extra="forbid")
    description: str=Field(min_length=1,max_length=180)
    unit: str|None=Field(default=None,max_length=20)
    quantity: float=Field(gt=0,le=1_000_000)
    unit_price: float=Field(ge=0,le=100_000_000)
    line_total: float|None=Field(default=None,ge=0,le=1_000_000_000)


class CheckLinesRequest(BaseModel):
    model_config=ConfigDict(extra="forbid")
    lines: list[LineIn]=Field(min_length=1,max_length=300)
    declared_total_kgs: float|None=Field(default=None,ge=0)


class CheckTextRequest(BaseModel):
    model_config=ConfigDict(extra="forbid")
    text: str=Field(min_length=10,max_length=50_000)


class ChatTurn(BaseModel):
    model_config=ConfigDict(extra="forbid")
    role: Literal["user","assistant"]
    text: str=Field(min_length=1,max_length=1500)


class ChatRequest(BaseModel):
    model_config=ConfigDict(extra="forbid")
    question: str=Field(min_length=2,max_length=500)
    context: dict|None=None
    history: list[ChatTurn]=Field(default_factory=list,max_length=12)
