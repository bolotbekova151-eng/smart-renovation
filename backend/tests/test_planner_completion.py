from types import SimpleNamespace

from planner import build_plan


def surface(name, condition="unfinished", material_id=1):
    return SimpleNamespace(surface=name, condition=condition, material_id=material_id)


def test_plan_orders_ceiling_wall_floor_independent_of_request_order():
    plan = build_plan("partial", [surface("floor"), surface("wall"), surface("ceiling")])
    finishes = [stage["surface"] for stage in plan if stage["code"].endswith("_finish")]
    assert finishes == ["ceiling", "wall", "floor"]
    assert [stage["order"] for stage in plan] == list(range(1, len(plan) + 1))


def test_ready_partial_surface_without_material_has_no_work():
    plan = build_plan("partial", [surface("wall", "ready", None)])
    assert plan == []


def test_ready_surface_with_selected_material_gets_finish_without_preparation():
    plan = build_plan("partial", [surface("wall", "ready", 3)])
    assert [stage["code"] for stage in plan] == ["wall_finish"]


def test_partial_plan_only_contains_selected_surface():
    plan = build_plan("partial", [surface("floor")])
    assert all(stage["surface"] in (None, "floor") for stage in plan)
    assert not any(stage["code"] in ("wall_finish", "ceiling_finish") for stage in plan)


def test_engineering_work_is_before_finishing():
    plan = build_plan("partial", [surface("wall")], needs_electrical=True, needs_plumbing=True)
    codes = [stage["code"] for stage in plan]
    assert codes.index("electrical") < codes.index("wall_finish")
    assert codes.index("plumbing") < codes.index("wall_finish")


def test_stage_has_explainable_contract():
    plan = build_plan("partial", [surface("wall")])
    assert plan
    assert {"order", "code", "title", "description", "surface", "actions", "materials"} <= set(plan[0])
