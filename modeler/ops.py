"""Операции над объектами: трансформации и булевы операции."""

import math
import numpy as np
import trimesh
import build123d as bd

from trimesh.transformations import (
    rotation_matrix,
    reflection_matrix,
    concatenate_matrices,
)

from .core import ModelObject, solid_to_object


# ---------------------------------------------------------------------------
# Трансформации (изменяют объект на месте)
# ---------------------------------------------------------------------------

def translate(obj, dx, dy, dz):
    """Перемещение по осям X/Y/Z (мм)."""
    obj.mesh.apply_translation([dx, dy, dz])
    if obj.solid is not None:
        obj.solid = obj.solid.moved(bd.Pos(dx, dy, dz))


def rotate(obj, rx, ry, rz):
    """Поворот вокруг осей X/Y/Z (градусы, порядок X затем Y затем Z)."""
    rxv, ryv, rzv = map(math.radians, (rx, ry, rz))
    Rx = rotation_matrix(rxv, [1, 0, 0])
    Ry = rotation_matrix(ryv, [0, 1, 0])
    Rz = rotation_matrix(rzv, [0, 0, 1])
    R = concatenate_matrices(Rz, Ry, Rx)  # внешние (мировые) оси: X, затем Y, затем Z
    obj.mesh.apply_transform(R)
    if obj.solid is not None:
        if rx:
            obj.solid = obj.solid.rotate(bd.Axis.X, rx)
        if ry:
            obj.solid = obj.solid.rotate(bd.Axis.Y, ry)
        if rz:
            obj.solid = obj.solid.rotate(bd.Axis.Z, rz)


def scale(obj, sx, sy, sz):
    """Масштаб. Для тел (STEP/генераторы) поддерживается только равномерный."""
    if abs(sx - sy) < 1e-9 and abs(sy - sz) < 1e-9:
        obj.mesh.apply_scale(sx)
        if obj.solid is not None:
            obj.solid = obj.solid.scale(sx)
    else:
        # Неравномерный масштаб — только для сетки.
        obj.mesh.vertices = obj.mesh.vertices * np.array([sx, sy, sz], dtype=np.float64)
        obj.solid = None  # точную STEP-модель после неравномерного масштаба не сохранить


def mirror(obj, axis):
    """Зеркальное отражение. axis: 'x', 'y' или 'z'."""
    if axis == "x":
        M = reflection_matrix([0, 0, 0], [1, 0, 0])
        plane = bd.Plane.YZ
    elif axis == "y":
        M = reflection_matrix([0, 0, 0], [0, 1, 0])
        plane = bd.Plane.XZ
    elif axis == "z":
        M = reflection_matrix([0, 0, 0], [0, 0, 1])
        plane = bd.Plane.XY
    else:
        raise ValueError(f"Некорректная ось: {axis}")

    obj.mesh.apply_transform(M)
    if obj.solid is not None:
        obj.solid = obj.solid.mirror(plane)


# ---------------------------------------------------------------------------
# Булевы операции (создают новый объект)
# ---------------------------------------------------------------------------

def boolean(a, b, op):
    """Булева операция двух объектов. op: 'union' | 'difference' | 'intersection'.

    Если оба объекта из STEP/генераторов — операция точная (на телах).
    Иначе — на сетках через движок manifold.
    """
    if a.solid is not None and b.solid is not None:
        if op == "union":
            solid = a.solid + b.solid
        elif op == "difference":
            solid = a.solid - b.solid
        elif op == "intersection":
            solid = a.solid & b.solid
        else:
            raise ValueError(f"Некорректная операция: {op}")
        if solid.volume <= 0:
            raise ValueError("Результат пустой (детали, возможно, не пересекаются)")
        name = f"{op}_{a.name}_{b.name}"
        return solid_to_object(name, solid)

    ma, mb = a.mesh.copy(), b.mesh.copy()
    try:
        if op == "union":
            result = trimesh.boolean.union([ma, mb], engine="manifold")
        elif op == "difference":
            result = trimesh.boolean.difference([ma, mb], engine="manifold")
        elif op == "intersection":
            result = trimesh.boolean.intersection([ma, mb], engine="manifold")
        else:
            raise ValueError(f"Некорректная операция: {op}")
    except Exception as e:
        raise ValueError(f"Булева операция не удалась: {e}")

    if result is None or len(result.vertices) == 0:
        raise ValueError("Результат пустой (детали, возможно, не пересекаются)")
    name = f"{op}_{a.name}_{b.name}"
    return ModelObject(name, result)
