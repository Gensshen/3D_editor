"""Диалоги: трансформации и генераторы с живым 3D-предпросмотром."""

import numpy as np
import pyvista as pv

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog, QWidget, QHBoxLayout, QVBoxLayout, QFormLayout, QLabel, QGroupBox,
    QDoubleSpinBox, QCheckBox, QComboBox, QPushButton, QDialogButtonBox,
)

from pyvistaqt import QtInteractor

from modeler import ops, generators
from modeler.core import solid_to_mesh


def trimesh_to_polydata(tm):
    """trimesh.Trimesh -> pyvista.PolyData."""
    faces = np.hstack([np.full((len(tm.faces), 1), 3), tm.faces])
    return pv.PolyData(np.asarray(tm.vertices, dtype=np.float64), faces)


# ---------------------------------------------------------------------------
# Трансформация (без предпросмотра)
# ---------------------------------------------------------------------------

class TransformDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Трансформация")
        layout = QVBoxLayout(self)

        def spin(value=0.0, dec=3, step=1.0, lo=-10000, hi=10000):
            s = QDoubleSpinBox()
            s.setRange(lo, hi); s.setDecimals(dec); s.setSingleStep(step); s.setValue(value)
            return s

        self.dx, self.dy, self.dz = spin(), spin(), spin()
        layout.addWidget(_group("Перемещение (мм)", [("X:", self.dx), ("Y:", self.dy), ("Z:", self.dz)]))

        self.rx, self.ry, self.rz = spin(step=5.0), spin(step=5.0), spin(step=5.0)
        layout.addWidget(_group("Поворот (градусы)", [("X:", self.rx), ("Y:", self.ry), ("Z:", self.rz)]))

        self.scale_val = spin(value=1.0, step=0.1, lo=0.001)
        self.scale_val.setDecimals(4)
        layout.addWidget(_group("Масштаб (одинаковый по осям)", [("Коэффициент:", self.scale_val)]))

        self.mirror_axis = QComboBox()
        self.mirror_axis.addItems(["Нет", "X", "Y", "Z"])
        layout.addWidget(_group("Зеркальное отражение", [("Ось:", self.mirror_axis)]))

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def apply_to(self, obj):
        ops.translate(obj, self.dx.value(), self.dy.value(), self.dz.value())
        ops.rotate(obj, self.rx.value(), self.ry.value(), self.rz.value())
        ops.scale(obj, self.scale_val.value(), self.scale_val.value(), self.scale_val.value())
        axis = self.mirror_axis.currentText().lower()
        if axis != "нет":
            ops.mirror(obj, axis)


def _group(title, rows):
    box = QGroupBox(title)
    form = QFormLayout(box)
    for label, widget in rows:
        form.addRow(label, widget)
    return box


# ---------------------------------------------------------------------------
# Генераторы с живым предпросмотром
# ---------------------------------------------------------------------------

class PreviewDialog(QDialog):
    """Базовый класс: форма слева + живой 3D-предпросмотр справа."""

    COLORS = ["#4C9AFF", "#36B37E", "#FF7452", "#FFC400", "#B45EFF"]

    def __init__(self, parent=None, title="Генератор"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(880, 540)

        self._built = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(160)
        self._timer.timeout.connect(self._update_preview)

        root = QHBoxLayout(self)
        self.form = QWidget()
        self.form_layout = QFormLayout(self.form)
        root.addWidget(self.form, 0)

        self.preview = QtInteractor(self)
        self.preview.background_color = "#2b2d31"
        root.addWidget(self.preview, 1)

    # -- вспомогательные ---
    def spin(self, value, dec=2, step=1.0, lo=0.1, hi=1000):
        s = QDoubleSpinBox()
        s.setRange(lo, hi); s.setDecimals(dec); s.setSingleStep(step); s.setValue(value)
        return s

    def _set_form(self, rows):
        """Заполняет форму полями и кнопкой «Добавить»."""
        while self.form_layout.rowCount() > 0:
            self.form_layout.removeRow(0)
        for label, widget in rows:
            self.form_layout.addRow(label, widget)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.Ok).setText("Добавить")
        self.form_layout.addRow(buttons)

    def _connect_widgets(self):
        for w in self.form.findChildren(QDoubleSpinBox):
            w.valueChanged.connect(self._schedule)
        for w in self.form.findChildren(QComboBox):
            w.currentIndexChanged.connect(self._schedule)
        for w in self.form.findChildren(QCheckBox):
            w.stateChanged.connect(self._schedule)

    def _schedule(self):
        self._timer.start()

    def showEvent(self, event):
        super().showEvent(event)
        self._update_preview()

    # -- подкласс реализует: возвращает список (имя, solid) --
    def make_solids(self):
        raise NotImplementedError

    def result_solids(self):
        return self.make_solids()

    # -- обновление предпросмотра --
    def _update_preview(self):
        try:
            solids = self.make_solids()
        except Exception:
            return
        cam = self.preview.camera_position
        self.preview.clear()
        self.preview.add_axes()
        for i, (name, solid) in enumerate(solids):
            pd = trimesh_to_polydata(solid_to_mesh(solid))
            self.preview.add_mesh(pd, color=self.COLORS[i % len(self.COLORS)],
                                  smooth_shading=True)
        try:
            self.preview.add_floor(color="#4a4d52", line_width=1, pad=10,
                                   reset_camera=False, opacity=1.0)
        except Exception:
            pass
        if not self._built:
            self.preview.reset_camera()
            self._built = True
        else:
            try:
                self.preview.camera_position = cam
            except Exception:
                self.preview.reset_camera()
        self.preview.render()


class BoxDialog(PreviewDialog):
    def __init__(self, parent=None):
        super().__init__(parent, "Генератор: коробочка")
        self.length = self.spin(40)
        self.width = self.spin(30)
        self.height = self.spin(20)
        self.wall = self.spin(2.0)
        self.lid_height = self.spin(5.0)
        self.with_lid = QCheckBox("С крышкой")
        self.with_lid.setChecked(True)
        self._set_form([
            ("Длина (мм):", self.length),
            ("Ширина (мм):", self.width),
            ("Высота (мм):", self.height),
            ("Толщина стенки (мм):", self.wall),
            ("", self.with_lid),
            ("Высота крышки (мм):", self.lid_height),
        ])
        self._connect_widgets()

    def make_solids(self):
        parts = generators.box_with_lid(
            self.length.value(), self.width.value(), self.height.value(),
            self.wall.value(), with_lid=self.with_lid.isChecked(),
            lid_height=self.lid_height.value())
        names = ["Коробка_корпус", "Коробка_крышка"]
        return list(zip(names[:len(parts)], parts))


class ThreadDialog(PreviewDialog):
    def __init__(self, parent=None):
        super().__init__(parent, "Генератор: резьба")
        self.kind = QComboBox()
        self.kind.addItems(["Винт (наружная)", "Гайка (внутренняя)"])
        self.diameter = self.spin(12.0)
        self.pitch = self.spin(1.75)
        self.length = self.spin(25.0)
        self.head_width = self.spin(19.0, lo=0.0)
        self.head_height = self.spin(7.5)
        self._set_form([
            ("Тип:", self.kind),
            ("Диаметр (мм):", self.diameter),
            ("Шаг резьбы (мм):", self.pitch),
            ("Длина/высота (мм):", self.length),
            ("Головка «под ключ» (мм, 0 = без):", self.head_width),
            ("Высота головки (мм):", self.head_height),
        ])
        self._connect_widgets()

    def make_solids(self):
        if self.kind.currentIndex() == 0:
            hw = self.head_width.value()
            solid = generators.thread_screw(
                self.diameter.value(), self.pitch.value(), self.length.value(),
                head_width=hw if hw > 0 else None,
                head_height=self.head_height.value() if hw > 0 else None)
            return [("Винт_M%d" % round(self.diameter.value()), solid)]
        solid = generators.thread_nut(
            self.diameter.value(), self.pitch.value(), self.length.value())
        return [("Гайка_M%d" % round(self.diameter.value()), solid)]


class GearDialog(PreviewDialog):
    def __init__(self, parent=None):
        super().__init__(parent, "Генератор: шестерня")
        self.module = self.spin(2.0)
        self.teeth = self.spin(20, dec=0, step=1.0, lo=4, hi=200)
        self.thickness = self.spin(8.0)
        self.bore = self.spin(6.0, lo=0.0)
        self._set_form([
            ("Модуль (мм):", self.module),
            ("Число зубьев:", self.teeth),
            ("Толщина (мм):", self.thickness),
            ("Отверстие Ø (мм, 0 = без):", self.bore),
        ])
        self._connect_widgets()

    def make_solids(self):
        solid = generators.gear(
            self.module.value(), int(self.teeth.value()),
            self.thickness.value(), bore_diameter=self.bore.value())
        return [("Шестерня_%dz_m%.2g" % (int(self.teeth.value()), self.module.value()), solid)]


# ---------------------------------------------------------------------------
# Отверстие
# ---------------------------------------------------------------------------

class HoleDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Отверстие")
        form = QFormLayout(self)

        def spin(value, dec=2, step=1.0, lo=0.1, hi=1000):
            s = QDoubleSpinBox()
            s.setRange(lo, hi); s.setDecimals(dec); s.setSingleStep(step); s.setValue(value)
            return s

        self.diameter = spin(5.0)
        self.depth = spin(10.0)
        self.through = QCheckBox("Насквозь (через всю деталь)")
        self.through.setChecked(True)

        form.addRow("Диаметр (мм):", self.diameter)
        form.addRow("Глубина (мм):", self.depth)
        form.addRow("", self.through)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.Ok).setText("Сделать")
        form.addRow(buttons)
