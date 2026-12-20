"""Генераторы базовых форм: коробочки, резьбы, шестерни.

Все функции возвращают build123d-тела (точные, с поддержкой STEP).
"""

import math
import build123d as bd


# ---------------------------------------------------------------------------
# Коробочка (с крышкой или без)
# ---------------------------------------------------------------------------

def box_with_lid(length, width, height, wall, with_lid=True, lid_height=5.0,
                 clearance=0.4):
    """Коробочка с тонкими стенками.

    Возвращает список тел: [корпус] или [корпус, крышка].
    Крышка возвращается уже установленной сверху на корпус.
    """
    outer = bd.Box(length, width, height)
    # Внутренняя полость: дно толщиной wall, стенки wall, верх открыт.
    cavity = bd.Box(length - 2 * wall, width - 2 * wall, height - wall)
    cavity = cavity.moved(bd.Pos(0, 0, wall / 2.0))
    body = outer - cavity
    parts = [body]

    if with_lid:
        top_z = height / 2.0                      # верх корпуса
        # Крышка чуть шире корпуса — образует видимый «капюшон» с выступом.
        overhang = 1.5
        plate = bd.Box(length + 2 * overhang, width + 2 * overhang, lid_height)
        plate = plate.moved(bd.Pos(0, 0, top_z + lid_height / 2.0))

        lip_w = length - 2 * wall - clearance
        lip_d = width - 2 * wall - clearance
        lip_depth = lid_height + 8.0              # на сколько крышка заходит внутрь
        lip = bd.Box(lip_w, lip_d, lip_depth)
        lip = lip.moved(bd.Pos(0, 0, top_z + lid_height - lip_depth / 2.0))

        lid = plate + lip
        parts.append(lid)

    return parts


# ---------------------------------------------------------------------------
# Шестерня (эвольвентный профиль)
# ---------------------------------------------------------------------------

def _gear_outline_points(module, teeth, pressure_angle=20.0, n_flank=14, n_root=3):
    """Точки контура эвольвентной шестерни (в плоскости XY)."""
    pa = math.radians(pressure_angle)
    R = module * teeth / 2.0               # делительный радиус
    Rb = max(R * math.cos(pa), 1e-6)       # основной радиус
    Ra = R + module                        # радиус вершин
    Rf = R - 1.25 * module                 # радиус впадин

    t_a = math.sqrt(max((Ra / Rb) ** 2 - 1.0, 0.0))
    t_p = math.sqrt(max((R / Rb) ** 2 - 1.0, 0.0))

    def phi(t):
        return t - math.atan(t)            # полярный угол эвольвенты

    phi_p, phi_a = phi(t_p), phi(t_a)
    half_tooth = math.pi / (2.0 * teeth)   # половина угловой толщины зуба
    step = 2.0 * math.pi / teeth

    pts = []
    for i in range(teeth):
        center = i * step
        rot = center - half_tooth - phi_p
        # правый фланк: от основания к вершине
        for k in range(n_flank + 1):
            t = t_a * k / n_flank
            r = Rb * math.sqrt(1.0 + t * t)
            ang = rot + phi(t)
            pts.append((r * math.cos(ang), r * math.sin(ang)))
        # левый фланк: от вершины к основанию (зеркально)
        for k in range(n_flank, -1, -1):
            t = t_a * k / n_flank
            r = Rb * math.sqrt(1.0 + t * t)
            ang = center + half_tooth + phi_p - phi(t)
            pts.append((r * math.cos(ang), r * math.sin(ang)))
        # впадина (по окружности впадин) к следующему зубу
        a_left = center + half_tooth + phi_p
        a_next = center + step - half_tooth - phi_p
        for k in range(1, n_root + 1):
            ang = a_left + (a_next - a_left) * k / (n_root + 1)
            pts.append((Rf * math.cos(ang), Rf * math.sin(ang)))

    return pts


def gear(module, teeth, thickness, pressure_angle=20.0, bore_diameter=0.0):
    """Эвольвентная цилиндрическая шестерня.

    module — модуль (мм), teeth — число зубьев, thickness — толщина (мм),
    bore_diameter — диаметр отверстия под вал (0 = без отверстия).
    """
    pts = _gear_outline_points(module, teeth, pressure_angle)
    with bd.BuildPart() as part:
        with bd.BuildSketch() as sk:
            bd.Polygon(*pts)
        bd.extrude(amount=thickness)
    solid = part.part

    if bore_diameter > 0:
        hole = bd.Cylinder(radius=bore_diameter / 2.0, height=thickness + 2.0)
        solid = solid - hole

    return solid


# ---------------------------------------------------------------------------
# Резьба (наружная метрическая, упрощённая)
# ---------------------------------------------------------------------------

def _hex_prism(width_across_flats, height):
    """Шестигранная призма (для головки винта/гайки). Идёт от Z=0 вверх."""
    r = width_across_flats / (2.0 * math.cos(math.pi / 6.0))
    with bd.BuildPart() as part:
        with bd.BuildSketch() as sk:
            bd.RegularPolygon(radius=r, side_count=6)
        bd.extrude(amount=height)
    return part.part


def thread_screw(major_diameter, pitch, length, head_width=None, head_height=None):
    """Винт с метрической резьбой (упрощённый треугольный профиль).

    major_diameter — наружный диаметр (мм), pitch — шаг (мм), length — длина (мм).
    head_width — размер шестигранной головки «под ключ» (мм, None = без головки).
    head_height — высота головки (мм).
    """
    r_major = major_diameter / 2.0
    depth = 0.6 * pitch
    r_core = r_major - depth
    ridge_depth = depth + 0.2   # резьба слегка заходит в ядро — чистое объединение

    # Касательная к винтовой линии в начальной точке (θ=0).
    tz = pitch / (2.0 * math.pi)
    tangent = bd.Vector(0, r_major, tz)
    # Плоскость сечения: ось X — радиально наружу, нормаль — по касательной.
    plane = bd.Plane(origin=(r_major, 0, 0), x_dir=(1, 0, 0), z_dir=tangent)

    with bd.BuildPart() as part:
        # Ядро: от Z=0 до Z=length (совпадает с резьбой).
        bd.Cylinder(radius=r_core, height=length,
                    align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
        with bd.BuildLine() as ln:
            bd.Helix(radius=r_major, pitch=pitch, height=length)
        with bd.BuildSketch(plane) as sk:
            # Треугольный профиль резьбы: вершина на наружном радиусе.
            bd.Polygon((0, 0), (-ridge_depth, 0.4 * pitch), (-ridge_depth, -0.4 * pitch))
        bd.sweep(is_frenet=True)

    solid = part.part
    if head_width and head_height:
        head = _hex_prism(head_width, head_height)
        # небольшой нахлёст с телом — чтобы объединение было герметичным
        solid = solid + head.moved(bd.Pos(0, 0, length - 0.5))

    return solid


def thread_nut(major_diameter, pitch, height, outer_diameter=None):
    """Гайка с внутренней резьбой (упрощённо).

    major_diameter — номинальный диаметр резьбы (диаметр винта), pitch — шаг,
    height — высота гайки, outer_diameter — наружный диаметр гайки.
    """
    r_major = major_diameter / 2.0
    depth = 0.6 * pitch
    r_minor = r_major - depth      # радиус сверлёного отверстия (впадина резьбы)

    if outer_diameter is None:
        outer_diameter = major_diameter * 1.8
    r_body = outer_diameter / 2.0

    tz = pitch / (2.0 * math.pi)
    tangent = bd.Vector(0, r_major, tz)
    plane = bd.Plane(origin=(r_major, 0, 0), x_dir=(1, 0, 0), z_dir=tangent)

    with bd.BuildPart() as part:
        bd.Cylinder(radius=r_body, height=height,
                    align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
        # Сквозное отверстие под винт.
        bd.Cylinder(radius=r_minor, height=height,
                    align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
                    mode=bd.Mode.SUBTRACT)
        with bd.BuildLine() as ln:
            bd.Helix(radius=r_major, pitch=pitch, height=height)
        with bd.BuildSketch(plane) as sk:
            # Резьбовая канавка: вершина на наружном радиусе резьбы.
            bd.Polygon((0, 0), (-depth, 0.4 * pitch), (-depth, -0.4 * pitch))
        bd.sweep(mode=bd.Mode.SUBTRACT, is_frenet=True)

    return part.part
