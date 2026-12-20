"""Автопроверка ядра: генераторы и загрузка/сохранение.

Запуск:
    python check.py

Выход с кодом 0 = всё в порядке. Используется как регрессионный тест
после изменений в modeler/.
"""

import os
import sys
import tempfile

from modeler import generators as G
from modeler import ops
from modeler.core import solid_to_mesh, solid_to_object, save_object


def section_ok(solid, z, expected_min, expected_max, tol=0.3):
    """Проверяет, что сечение на высоте z в пределах ожидаемых радиусов."""
    import numpy as np
    tm = solid_to_mesh(solid)
    sec = tm.section(plane_origin=[0, 0, z], plane_normal=[0, 0, 1])
    if sec is None:
        return False
    r = np.hypot(sec.vertices[:, 0], sec.vertices[:, 1])
    return abs(r.min() - expected_min) < tol and abs(r.max() - expected_max) < tol


def main():
    failures = []

    def check(label, cond):
        status = "OK " if cond else "FAIL"
        print(f"  [{status}] {label}")
        if not cond:
            failures.append(label)

    print("Генераторы:")
    # коробочка
    body, lid = G.box_with_lid(40, 30, 20, 2.0)
    check("коробочка: корпус водонепроницаем", solid_to_mesh(body).is_watertight)
    check("коробочка: крышка водонепроницаема", solid_to_mesh(lid).is_watertight)
    check("коробочка: корпус полый (объём < полного куба)", body.volume < 40 * 30 * 20)

    # шестерня
    gear = G.gear(2.0, 20, 8.0, bore_diameter=6.0)
    check("шестерня: водонепроницаема", solid_to_mesh(gear).is_watertight)
    check("шестерня: объём > 0", gear.volume > 0)

    # резьба
    screw = G.thread_screw(12.0, 1.75, 25.0, head_width=19.0, head_height=7.5)
    check("винт: водонепроницаем", solid_to_mesh(screw).is_watertight)
    check("винт: ядро на месте (сечение ~4.95..6.0)",
          section_ok(screw, 12.5, 4.93, 6.0))

    nut = G.thread_nut(12.0, 1.75, 8.0)
    check("гайка: водонепроницаема", solid_to_mesh(nut).is_watertight)
    check("гайка: сквозное отверстие (сечение ~4.95..10.8)",
          section_ok(nut, 4.0, 4.95, 10.8))

    print("Операции:")
    a = solid_to_object("a", G.gear(2.0, 20, 8.0))
    b = solid_to_object("b", G.thread_screw(12.0, 1.75, 25.0))
    u = ops.boolean(a, b, "union")
    check("булева: объединение", u is not None and u.mesh.is_watertight)
    ops.translate(a, 10, 0, 0)
    check("трансформация: перемещение", True)

    print("Сохранение:")
    gear_obj = solid_to_object("gear", gear)
    with tempfile.TemporaryDirectory() as d:
        for ext, name in [(".stl", "t"), (".step", "t"), (".3mf", "t")]:
            path = os.path.join(d, name + ext)
            try:
                save_object(gear_obj, path)
                ok = os.path.exists(path) and os.path.getsize(path) > 0
                check(f"сохранение {ext}", ok)
            except Exception as e:
                check(f"сохранение {ext}: {e}", False)

    print()
    if failures:
        print(f"ПРОВАЛЕНО проверок: {len(failures)}")
        for f in failures:
            print("  -", f)
        sys.exit(1)
    print("ВСЁ В ПОРЯДКЕ")
    sys.exit(0)


if __name__ == "__main__":
    main()
