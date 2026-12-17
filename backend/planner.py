"""Simple, ordered renovation plan generation."""

SURFACE_LABELS = {"wall": "стен", "floor": "пола", "ceiling": "потолка"}
FINISH_ORDER = {"ceiling": 0, "wall": 1, "floor": 2}
FINISH_CODES = {"wall": "wall_finish", "floor": "floor_finish", "ceiling": "ceiling_finish"}


def build_plan(scenario, surfaces, needs_electrical=False, needs_plumbing=False,
               include_delivery=False, include_waste_removal=False):
    """Build relevant stages in a predictable order from SurfaceInput objects."""
    ordered = sorted(surfaces, key=lambda item: FINISH_ORDER[item.surface])
    stages = []

    def add(code, title, description, surface=None, actions=None, materials=None):
        stages.append({
            "order": len(stages) + 1,
            "code": code,
            "title": title,
            "description": description,
            "surface": surface,
            "actions": actions or [],
            "materials": materials or [],
        })

    needs_preparation = scenario == "full_room" or any(
        item.condition in ("unfinished", "needs_repair") for item in ordered
    )
    if needs_preparation:
        add(
            "preparation",
            "Подготовка помещения" if scenario == "full_room" else "Подготовка выбранных поверхностей",
            "Освободить рабочую зону, защитить то, что не ремонтируется, и подготовить выбранные основания.",
            actions=["Освободить и защитить рабочую зону", "Удалить непрочные или повреждённые покрытия там, где это необходимо"],
        )

    if needs_electrical:
        add("electrical", "Электромонтажные работы",
            "Выполнить необходимые электрические работы до чистовой отделки. Техническое решение должен проверить специалист.",
            actions=["Уточнить расположение розеток и выключателей", "Выполнить и проверить электромонтажные работы"])
    if needs_plumbing:
        add("plumbing", "Сантехнические работы",
            "Выполнить необходимые работы с водоснабжением и канализацией до закрытия поверхностей.",
            actions=["Проверить точки подключения", "Выполнить монтаж и проверить герметичность"])

    for item in ordered:
        if item.condition == "ready":
            continue
        surface = item.surface
        label = SURFACE_LABELS[surface]
        if item.condition == "unfinished":
            code, title = f"{surface}_preparation", f"Подготовка {label}"
            description = f"Подготовить основание {label} к выбранной отделке."
            actions = ["Очистить поверхность", "Проверить ровность и устранить заметные дефекты", "Нанести подходящий грунт, если он требуется"]
        else:
            code, title = f"{surface}_repair", f"Ремонт повреждений {label}"
            description = f"Устранить локальные повреждения {label} перед чистовой отделкой."
            actions = ["Удалить непрочные участки", "Заделать трещины и неровности", "Подготовить основание к отделке"]
        add(code, title, description, surface=surface, actions=actions)

    for item in ordered:
        # A ready surface needs no work unless the user explicitly selected
        # a new finish material for it.
        if item.condition == "ready" and item.material_id is None:
            continue
        surface = item.surface
        actions = {
            "wall": ["Нанести выбранное покрытие на стены", "Дать покрытию высохнуть согласно инструкции производителя"],
            "ceiling": ["Выполнить выбранную отделку потолка", "Проверить ровность и качество покрытия"],
            "floor": ["Подготовить основание к укладке покрытия", "Уложить выбранное напольное покрытие", "Установить плинтус, если он предусмотрен"],
        }[surface]
        materials = ([{"material_id": item.material_id, "role": "main_material"}]
                     if item.material_id else [])
        add(FINISH_CODES[surface], f"Отделка {SURFACE_LABELS[surface]}",
            f"Выполнить выбранную чистовую отделку {SURFACE_LABELS[surface]}.",
            surface=surface, actions=actions, materials=materials)

    if scenario == "full_room" or any(item.condition != "ready" for item in ordered):
        add("final_work", "Завершающие работы",
            "Проверить качество выполненных работ, убрать рабочую зону и устранить мелкие недочёты.",
            actions=["Проверить стыки и качество покрытия", "Убрать строительные остатки", "Проверить результат"])
    if include_delivery:
        add("delivery", "Доставка материалов", "Организовать доставку выбранных материалов.",
            actions=["Сверить список покупок", "Проверить комплектность доставки"])
    if include_waste_removal:
        add("waste_removal", "Вывоз строительного мусора", "Собрать и вывезти строительный мусор.",
            actions=["Упаковать строительные отходы", "Организовать вывоз"])
    return stages
