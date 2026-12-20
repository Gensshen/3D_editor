"""Ядро приложения: модель объекта и загрузка/сохранение файлов.

Каждый объект хранится в двух видах:
- mesh (trimesh.Trimesh) — всегда есть, используется для отображения
  и для операций с сетками (STL/3MF).
- solid (build123d Shape) — есть, если модель загружена из STEP или создана
  генератором; используется для точных булевых операций и экспорта в STEP.
"""

import os
import numpy as np
import trimesh
import build123d as bd

# Палитра цветов для новых объектов (по кругу).
_PALETTE = [
    "#4C9AFF", "#36B37E", "#FF7452", "#998DD9", "#FFC400",
    "#00B8D9", "#F15B5B", "#57C785", "#B45EFF", "#FF8A00",
]


class ModelObject:
    def __init__(self, name, mesh, solid=None, color=None):
        self.name = name
        self.mesh = mesh            # trimesh.Trimesh
        self.solid = solid          # build123d Shape или None
        self.visible = True
        self.color = color
        self._uid = None            # уникальный id для отображения (ставит UI)

    @property
    def has_solid(self):
        return self.solid is not None


def next_color(index):
    return _PALETTE[index % len(_PALETTE)]


def solid_to_mesh(solid, tolerance=0.1):
    """Превращает build123d-тело в trimesh-сетку (с починкой ориентации)."""
    verts, tris = solid.tessellate(tolerance)
    pts = np.array([[v.X, v.Y, v.Z] for v in verts], dtype=np.float64)
    faces = np.array([list(t) for t in tris], dtype=np.int64)
    return trimesh.Trimesh(vertices=pts, faces=faces, process=True)


def solid_to_object(name, solid, color=None, tolerance=0.1):
    """Создаёт ModelObject из build123d-тела (для генераторов и STEP)."""
    return ModelObject(name, solid_to_mesh(solid, tolerance), solid=solid, color=color)


def repair_mesh(tm):
    """Пытается сделать негерметичную сетку герметичной (через manifold3d).

    Возвращает новую сетку, либо исходную, если починка не нужна или не удалась.
    """
    if tm.is_watertight:
        return tm
    try:
        import manifold3d as mf
        mesh = mf.Mesh(
            vert_properties=np.ascontiguousarray(tm.vertices, dtype=np.float64),
            tri_verts=np.ascontiguousarray(tm.faces, dtype=np.int32))
        man = mf.Manifold(mesh)
        out = man.to_mesh()
        verts = np.asarray(out.vert_properties, dtype=np.float64)
        tris = np.asarray(out.tri_verts, dtype=np.int32)
        repaired = trimesh.Trimesh(vertices=verts, faces=tris, process=False)
        if repaired.is_watertight:
            return repaired
    except Exception:
        pass
    return tm


def load_file(path):
    """Загружает файл (STEP/STL/3MF). Возвращает список ModelObject."""
    ext = os.path.splitext(path)[1].lower()
    base = os.path.splitext(os.path.basename(path))[0]
    objects = []

    if ext in (".step", ".stp"):
        solid = bd.import_step(path)
        objects.append(solid_to_object(base, solid))

    elif ext == ".stl":
        tm = trimesh.load(path, force="mesh", process=True)
        if tm is None or len(tm.vertices) == 0:
            raise ValueError("Файл пустой или не читается как сетка")
        objects.append(ModelObject(base, repair_mesh(tm)))

    elif ext == ".3mf":
        loaded = trimesh.load(path, process=True)
        if isinstance(loaded, trimesh.Scene):
            # 3MF может содержать несколько деталей — загружаем все
            for gname, geom in loaded.geometry.items():
                if isinstance(geom, trimesh.Trimesh) and len(geom.vertices) > 0:
                    objects.append(ModelObject(f"{base}_{gname}", repair_mesh(geom)))
        elif isinstance(loaded, trimesh.Trimesh) and len(loaded.vertices) > 0:
            objects.append(ModelObject(base, repair_mesh(loaded)))
        else:
            raise ValueError("Не удалось прочитать 3MF")

    else:
        raise ValueError(f"Неподдерживаемый формат: {ext or 'без расширения'}")

    if not objects:
        raise ValueError("Файл не содержит геометрии")
    return objects


def save_object(obj, path):
    """Сохраняет объект в файл. Формат определяется по расширению."""
    ext = os.path.splitext(path)[1].lower()

    if ext in (".step", ".stp"):
        if obj.solid is None:
            raise ValueError(
                "STEP можно сохранить только для моделей из STEP или генераторов.\n"
                "Для сеток (STL/3MF) сохраняйте в STL или 3MF."
            )
        bd.export_step(obj.solid, path)

    elif ext == ".stl":
        obj.mesh.export(path)

    elif ext == ".3mf":
        obj.mesh.export(path)

    else:
        raise ValueError(f"Неподдерживаемый формат сохранения: {ext or 'без расширения'}")
