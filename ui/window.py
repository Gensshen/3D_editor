"""Главное окно приложения: 3D-вид + панель управления."""

import os
import itertools

import numpy as np
import vtk
import pyvista as pv

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QListWidget, QListWidgetItem, QAbstractItemView, QFileDialog, QMessageBox,
    QDialog, QGroupBox, QSplitter, QFrame,
)

from pyvistaqt import QtInteractor

from modeler.core import ModelObject, load_file, save_object, next_color, solid_to_object
from modeler import ops
from ui.dialogs import (
    TransformDialog, BoxDialog, ThreadDialog, GearDialog, HoleDialog,
    trimesh_to_polydata,
)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("3D-редактор — параметрическое моделирование")
        self.resize(1280, 780)

        self.objects = []          # список ModelObject
        self._uid_counter = itertools.count()
        self._updating = False
        self._selected_uid = None  # uid выделенного объекта (для подсветки в 3D)
        self._hole_mode = False    # режим «сделать отверстие»

        self._build_ui()
        self._build_menu()

    # ------------------------------------------------------------------ UI

    def _build_ui(self):
        splitter = QSplitter(Qt.Horizontal)
        self.setCentralWidget(splitter)

        # -- левая панель
        panel = QWidget()
        panel.setMinimumWidth(300)
        panel.setMaximumWidth(430)
        left = QVBoxLayout(panel)

        left.addWidget(QLabel("<b>Объекты</b>  <span style='color:#888'>(клик по модели — выделить)</span>"))
        self.list_widget = QListWidget()
        self.list_widget.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list_widget.itemChanged.connect(self._on_item_changed)
        self.list_widget.itemSelectionChanged.connect(self._on_list_selection)
        left.addWidget(self.list_widget, 1)

        file_row = QHBoxLayout()
        btn_open = QPushButton("Открыть…")
        btn_save = QPushButton("Сохранить…")
        btn_delete = QPushButton("Удалить")
        btn_open.clicked.connect(self.open_file)
        btn_save.clicked.connect(self.save_selected)
        btn_delete.clicked.connect(self.delete_selected)
        file_row.addWidget(btn_open)
        file_row.addWidget(btn_save)
        file_row.addWidget(btn_delete)
        left.addLayout(file_row)

        tr_group = QGroupBox("Трансформации")
        tr_layout = QVBoxLayout(tr_group)
        btn_transform = QPushButton("Переместить / повернуть / масштаб…")
        btn_transform.clicked.connect(self.open_transform)
        tr_layout.addWidget(btn_transform)
        left.addWidget(tr_group)

        bool_group = QGroupBox("Булевы операции (выберите 2 объекта)")
        bool_layout = QVBoxLayout(bool_group)
        btn_union = QPushButton("Объединить (A + B)")
        btn_diff = QPushButton("Вычесть (A − B)")
        btn_inter = QPushButton("Пересечение (A ∩ B)")
        btn_union.clicked.connect(lambda: self.boolean_op("union"))
        btn_diff.clicked.connect(lambda: self.boolean_op("difference"))
        btn_inter.clicked.connect(lambda: self.boolean_op("intersection"))
        bool_layout.addWidget(btn_union)
        bool_layout.addWidget(btn_diff)
        bool_layout.addWidget(btn_inter)
        left.addWidget(bool_group)

        tools_group = QGroupBox("Инструменты (по клику на деталь)")
        tools_layout = QVBoxLayout(tools_group)
        btn_hole = QPushButton("Отверстие…")
        btn_hole.clicked.connect(self.start_hole)
        tools_layout.addWidget(btn_hole)
        left.addWidget(tools_group)

        gen_group = QGroupBox("Генераторы (с живым предпросмотром)")
        gen_layout = QVBoxLayout(gen_group)
        btn_box = QPushButton("Коробочка…")
        btn_thread = QPushButton("Резьба…")
        btn_gear = QPushButton("Шестерня…")
        btn_box.clicked.connect(self.generate_box)
        btn_thread.clicked.connect(self.generate_thread)
        btn_gear.clicked.connect(self.generate_gear)
        gen_layout.addWidget(btn_box)
        gen_layout.addWidget(btn_thread)
        gen_layout.addWidget(btn_gear)
        left.addWidget(gen_group)

        left.addStretch(0)
        splitter.addWidget(panel)

        # -- 3D-вид
        view_frame = QFrame()
        view_layout = QVBoxLayout(view_frame)
        view_layout.setContentsMargins(0, 0, 0, 0)
        self.plotter = QtInteractor(view_frame)
        self.plotter.background_color = "#2b2d31"
        self._setup_viewport()
        view_layout.addWidget(self.plotter)
        splitter.addWidget(view_frame)

        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)

        self.statusBar().showMessage("Готово. Откройте модель или создайте новую.")

    def _setup_viewport(self):
        """Светлая CAD-тема: сетка, пол, освещение, тени и клик-выделение."""
        self.plotter.background_color = "#e9edf2"
        self.plotter.add_axes(line_width=2)

        # освещение (даже без теней модель объёмная)
        try:
            self.plotter.add_light(pv.Light(position=(8, 12, 18),
                                            focal_point=(0, 0, 0),
                                            light_type="scene", intensity=1.0))
            self.plotter.add_light(pv.Light(position=(-8, -4, -6),
                                            light_type="scene", intensity=0.4))
        except Exception:
            pass

        try:
            self.plotter.enable_shadows()
        except Exception:
            pass

        # клик = выделение (перетаскивание = вращение), вручную через VTK
        self._press_xy = None
        try:
            self.plotter.iren.add_observer("LeftButtonPressEvent", self._on_lb_press)
            self.plotter.iren.add_observer("LeftButtonReleaseEvent", self._on_lb_release)
        except Exception:
            pass

    def _build_menu(self):
        file_menu = self.menuBar().addMenu("Файл")
        file_menu.addAction("Открыть…", self.open_file)
        file_menu.addAction("Сохранить выбранное…", self.save_selected)
        file_menu.addSeparator()
        file_menu.addAction("Выход", self.close)

        help_menu = self.menuBar().addMenu("Справка")
        help_menu.addAction("О программе", self.show_about)

    # ------------------------------------------------------------- рендер

    def _render(self):
        cam = self.plotter.camera_position
        self.plotter.clear()
        self.plotter.add_axes(line_width=2)
        for obj in self.objects:
            if not obj.visible or len(obj.mesh.vertices) == 0:
                continue
            pd = trimesh_to_polydata(obj.mesh)
            selected = (obj._uid == self._selected_uid)
            self.plotter.add_mesh(pd, color=obj.color, name=str(obj._uid),
                                  smooth_shading=False, show_edges=False)
            # чистый контур по резким рёбрам (а не по всей триангуляции)
            edges = pd.extract_feature_edges(
                feature_angle=30, boundary_edges=True, feature_edges=True,
                manifold_edges=False, non_manifold_edges=False, clear_data=True)
            if edges.n_cells > 0:
                edge_actor = self.plotter.add_mesh(
                    edges,
                    color=("#ff6a00" if selected else "#4a5058"),
                    line_width=(3.5 if selected else 1.5),
                    name=(f"sel_{obj._uid}" if selected else f"e_{obj._uid}"),
                    pickable=False)
                # сдвигаем линии к камере, чтобы вертикальные рёбра не сливались с поверхностью
                try:
                    edge_actor.mapper.SetResolveCoincidentTopologyToLineOffset()
                except Exception:
                    pass
        self._add_grid()
        self.plotter.reset_camera()
        if cam is not None:
            try:
                self.plotter.camera_position = cam
            except Exception:
                pass
        self.plotter.render()

    def _add_grid(self):
        """Тонкая сетка с шагом 10 мм (основные линии каждые 50 мм)."""
        cell = 10.0
        try:
            b = self.plotter.bounds
            cx, cy = (b[0] + b[1]) / 2, (b[2] + b[3]) / 2
            half = max((b[1] - b[0]) / 2, (b[3] - b[2]) / 2) * 1.4 + 30
            half = max(half, 60.0)
            z = b[4] - 0.5
        except Exception:
            cx, cy, half, z = 0.0, 0.0, 100.0, -0.5
        minor, major = [], []
        n = int(half // cell)
        for i in range(-n, n + 1):
            c = i * cell
            target = major if i % 5 == 0 else minor
            target += [[cx - half, cy + c, z], [cx + half, cy + c, z],
                       [cx + c, cy - half, z], [cx + c, cy + half, z]]
        if minor:
            self.plotter.add_lines(np.array(minor), color="#d8dce1", width=1)
        if major:
            self.plotter.add_lines(np.array(major), color="#9aa1ab", width=1.5)

    def _refresh_list(self):
        self._updating = True
        self.list_widget.clear()
        for obj in self.objects:
            item = QListWidgetItem(obj.name)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if obj.visible else Qt.Unchecked)
            item.setData(Qt.UserRole, obj)
            self.list_widget.addItem(item)
        self._updating = False

    def _on_item_changed(self, item):
        if self._updating:
            return
        obj = item.data(Qt.UserRole)
        if obj is not None:
            obj.visible = (item.checkState() == Qt.Checked)
            self._render()

    def _on_list_selection(self):
        """Синхронизация выделения списка с подсветкой в 3D-виде."""
        if self._updating:
            return
        items = self.list_widget.selectedItems()
        obj = items[0].data(Qt.UserRole) if items else None
        self._selected_uid = obj._uid if obj is not None else None
        self._render()

    def _on_lb_press(self, obj, event):
        try:
            self._press_xy = self.plotter.iren.get_event_position()
        except Exception:
            self._press_xy = None

    def _on_lb_release(self, obj, event):
        if self._press_xy is None:
            return
        try:
            x, y = self.plotter.iren.get_event_position()
        except Exception:
            self._press_xy = None
            return
        dx = x - self._press_xy[0]
        dy = y - self._press_xy[1]
        self._press_xy = None
        if dx * dx + dy * dy > 36:
            return  # было перетаскивание (вращение), а не клик
        self._pick_at(x, y)

    def _pick_at(self, x, y):
        """Пик объекта в точке экрана (x, y): выделение или операция (отверстие)."""
        try:
            renderer = self.plotter.iren.get_poked_renderer()
        except Exception:
            return
        if renderer is None:
            return
        picker = vtk.vtkCellPicker()
        picker.Pick(int(x), int(y), 0, renderer)
        actor = picker.GetActor()
        if actor is None:
            self._hole_mode = False
            self.list_widget.clearSelection()
            return
        for name, a in self.plotter.actors.items():
            if a is actor:
                if self._hole_mode:
                    self._hole_mode = False
                    obj = self._obj_by_name(name)
                    if obj is not None:
                        self._do_hole(obj, picker.GetPickPosition(), picker.GetPickNormal())
                    return
                self._select_by_name(name)
                return
        self._hole_mode = False
        self.list_widget.clearSelection()

    def _obj_by_name(self, name):
        try:
            uid = int(name)
        except (ValueError, TypeError):
            return None
        for obj in self.objects:
            if obj._uid == uid:
                return obj
        return None

    def start_hole(self):
        self._hole_mode = True
        self._set_status("Кликните на деталь, где нужно отверстие (клик в пустоту — отмена)")

    def _do_hole(self, obj, point, normal):
        dlg = HoleDialog(self)
        if dlg.exec() != QDialog.Accepted:
            return
        try:
            ops.drill_hole(obj, point, normal, dlg.diameter.value(), dlg.depth.value(),
                           through=dlg.through.isChecked())
            self._render()
            self._set_status(f"Отверстие Ø{dlg.diameter.value():.1f} мм сделано")
        except Exception as e:
            self._set_status(f"Не удалось сделать отверстие: {e}", ok=False)

    def _select_by_name(self, name):
        try:
            uid = int(name)
        except (ValueError, TypeError):
            self.list_widget.clearSelection()
            return
        self.list_widget.clearSelection()
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            obj = item.data(Qt.UserRole)
            if obj is not None and obj._uid == uid:
                item.setSelected(True)
                self.list_widget.setCurrentItem(item)
                break

    # ------------------------------------------------------------- объекты

    def add_objects(self, new_objects):
        for obj in new_objects:
            obj.color = next_color(len(self.objects))
            obj._uid = next(self._uid_counter)
            self.objects.append(obj)
        self._refresh_list()
        self._render()

    def _add_solids(self, solids):
        self.add_objects([solid_to_object(name, solid) for name, solid in solids])

    def _selected(self):
        items = self.list_widget.selectedItems()
        return [it.data(Qt.UserRole) for it in items if it.data(Qt.UserRole) is not None]

    def _set_status(self, text, ok=True):
        self.statusBar().showMessage(text)
        if not ok:
            QMessageBox.warning(self, "Внимание", text)

    # ------------------------------------------------------------- файлы

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Открыть модель", "",
            "3D-модели (*.stl *.step *.stp *.3mf);;Все файлы (*.*)")
        if not path:
            return
        try:
            objs = load_file(path)
            self.add_objects(objs)
            self._set_status(f"Загружено: {os.path.basename(path)} ({len(objs)} шт.)")
        except Exception as e:
            self._set_status(f"Не удалось открыть файл: {e}", ok=False)

    def save_selected(self):
        sel = self._selected()
        if len(sel) != 1:
            self._set_status("Выберите ровно один объект для сохранения", ok=False)
            return
        obj = sel[0]
        path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить модель", obj.name + ".stl",
            "STL (*.stl);;STEP (*.step);;3MF (*.3mf)")
        if not path:
            return
        try:
            save_object(obj, path)
            self._set_status(f"Сохранено: {os.path.basename(path)}")
        except Exception as e:
            self._set_status(f"Не удалось сохранить: {e}", ok=False)

    def delete_selected(self):
        sel = self._selected()
        if not sel:
            return
        for obj in sel:
            if obj in self.objects:
                self.objects.remove(obj)
        self._refresh_list()
        self._render()
        self._set_status("Объекты удалены")

    # ------------------------------------------------------------- операции

    def open_transform(self):
        sel = self._selected()
        if not sel:
            self._set_status("Выберите объект(ы) для трансформации", ok=False)
            return
        dlg = TransformDialog(self)
        if dlg.exec() == QDialog.Accepted:
            for obj in sel:
                dlg.apply_to(obj)
            self._render()
            self._set_status("Трансформация применена")

    def boolean_op(self, op):
        sel = self._selected()
        if len(sel) != 2:
            self._set_status("Выберите ровно два объекта для булевой операции", ok=False)
            return
        a, b = sel[0], sel[1]
        try:
            result = ops.boolean(a, b, op)
            self.add_objects([result])
            self._set_status(f"Операция '{op}' выполнена: {result.name}")
        except Exception as e:
            self._set_status(f"Не удалось выполнить операцию: {e}", ok=False)

    # ------------------------------------------------------------- генераторы

    def generate_box(self):
        dlg = BoxDialog(self)
        if dlg.exec() == QDialog.Accepted:
            self._add_solids(dlg.result_solids())
            self._set_status("Коробочка создана")

    def generate_thread(self):
        dlg = ThreadDialog(self)
        if dlg.exec() == QDialog.Accepted:
            self._add_solids(dlg.result_solids())
            self._set_status("Резьба создана")

    def generate_gear(self):
        dlg = GearDialog(self)
        if dlg.exec() == QDialog.Accepted:
            self._add_solids(dlg.result_solids())
            self._set_status("Шестерня создана")

    def show_about(self):
        QMessageBox.information(
            self, "О программе",
            "Параметрический 3D-редактор.\n\n"
            "• Открытие и сохранение STL / STEP / 3MF\n"
            "• Трансформации и булевы операции\n"
            "• Генераторы: коробочки, резьбы, шестерни (с живым предпросмотром)\n\n"
            "Движок: build123d (OpenCASCADE) + trimesh/manifold3d.")
