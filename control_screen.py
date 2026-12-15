import json
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QLabel, QFileDialog, QGraphicsView, QGraphicsScene, QGraphicsPixmapItem,
    QSlider, QLineEdit, QApplication, QButtonGroup, QColorDialog, QSpinBox,
    QGraphicsRectItem
)
from PyQt6.QtGui import QPixmap, QMouseEvent, QTransform, QIntValidator, QPainter, QColor, QPen
from PyQt6.QtCore import Qt, QPointF, QRectF, pyqtSignal
from PyQt6.QtSvgWidgets import QGraphicsSvgItem

from drawings import create_drawing_item

import sys
from pathlib import Path

def get_settings_path() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent / "map_settings.json"
    return Path("map_settings.json")


class ControlScreen(QMainWindow):
    map_loaded = pyqtSignal(str, float)
    view_state_changed = pyqtSignal(QPointF, float, float)
    drawings_changed = pyqtSignal(list)
    preview_changed = pyqtSignal(object)
    calibrate_grid_requested = pyqtSignal(float)
    closing = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Control Screen")
        self.setGeometry(100, 100, 1000, 800)

        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)

        self.scene = QGraphicsScene(self)
        self.scene.setSceneRect(-100000, -100000, 200000, 200000)
        self.view = QGraphicsView(self.scene)
        self.view.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self.view.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.view.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        main_layout.addWidget(self.view)

        self.map_item = None
        self.original_pixmap = None
        self.current_map_path = None

        self.zoom_factor = 1.0
        self.current_rotation = 0

        self.map_history = self._load_history()

        self._pan = False
        self._pan_start_point = QPointF()

        # Drawing state
        self.active_tool = "pan"
        self.border_color = QColor("#ff4444")
        self.fill_color = QColor("#ff4444")
        self.fill_opacity = 25  # 0% = clear, 100% = solid
        self.draw_width = 4
        self.drawings = []
        self.drawing_items = []
        self._active_drawing_data = None
        self._preview_item = None
        self._calibrating_start = None
        self._calibration_item = None
        self.selected_index = None
        self._selection_outline = None

        # --- Row 1: Map & Scale Controls ---
        controls_layout = QHBoxLayout()
        main_layout.addLayout(controls_layout)

        self.load_map_button = QPushButton("Load Map")
        self.load_map_button.clicked.connect(self._load_map)
        controls_layout.addWidget(self.load_map_button)

        self.recenter_map_button = QPushButton("Re-Center Maps")
        self.recenter_map_button.clicked.connect(self._recenter_map)
        self.recenter_map_button.setEnabled(False)
        controls_layout.addWidget(self.recenter_map_button)

        self.rotate_map_button = QPushButton("Rotate 90°")
        self.rotate_map_button.clicked.connect(self._rotate_map)
        self.rotate_map_button.setEnabled(False)
        controls_layout.addWidget(self.rotate_map_button)

        scale_label = QLabel("Map Scale:")
        controls_layout.addWidget(scale_label)

        self.minus_button = QPushButton("-")
        self.minus_button.setFixedWidth(30)
        self.minus_button.setObjectName("scaleMinusButton")
        self.minus_button.clicked.connect(self._decrease_player_scale)
        controls_layout.addWidget(self.minus_button)

        self.scale_slider = QSlider(Qt.Orientation.Horizontal)
        self.scale_slider.setRange(10, 5000)
        self.scale_slider.setValue(100)
        self.scale_slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.scale_slider.valueChanged.connect(self._on_player_scale_slider_changed)
        controls_layout.addWidget(self.scale_slider)

        self.plus_button = QPushButton("+")
        self.plus_button.setFixedWidth(30)
        self.plus_button.setObjectName("scalePlusButton")
        self.plus_button.clicked.connect(self._increase_player_scale)
        controls_layout.addWidget(self.plus_button)

        self.scale_input = QLineEdit("100")
        self.scale_input.setFixedWidth(60)
        self.scale_input.setValidator(QIntValidator(10, 5000))
        self.scale_input.editingFinished.connect(self._on_player_scale_input_finished)
        controls_layout.addWidget(self.scale_input)
        controls_layout.addWidget(QLabel("%"))

        # --- Row 2: Drawing & AoE Controls ---
        draw_layout = QHBoxLayout()
        main_layout.addLayout(draw_layout)

        self.tool_group = QButtonGroup(self)
        self.tool_group.setExclusive(True)

        tools = [
            ("Pan", "pan"),
            ("Select", "select"),
            ("Free Draw", "freehand"),
            ("Circle", "circle"),
            ("Rect", "rect"),
            ("Cone", "cone"),
            ("Line", "line"),
            ("Calibrate", "calibrate"),
        ]
        for label, tool_id in tools:
            btn = QPushButton(label)
            btn.setCheckable(True)
            if tool_id == "pan":
                btn.setChecked(True)
            btn.clicked.connect(lambda checked, t=tool_id: self._set_tool(t))
            self.tool_group.addButton(btn)
            draw_layout.addWidget(btn)

        self.border_color_button = QPushButton("Border")
        self.border_color_button.clicked.connect(self._pick_border_color)
        draw_layout.addWidget(self.border_color_button)

        self.fill_color_button = QPushButton("Fill")
        self.fill_color_button.clicked.connect(self._pick_fill_color)
        draw_layout.addWidget(self.fill_color_button)

        self._update_color_button_styles()

        draw_layout.addWidget(QLabel("Fill %:"))
        self.opacity_spin = QSpinBox()
        self.opacity_spin.setRange(0, 100)
        self.opacity_spin.setSingleStep(10)
        self.opacity_spin.setSuffix("%")
        self.opacity_spin.setValue(self.fill_opacity)
        self.opacity_spin.valueChanged.connect(self._on_opacity_changed)
        draw_layout.addWidget(self.opacity_spin)

        draw_layout.addWidget(QLabel("Width:"))
        self.width_spin = QSpinBox()
        self.width_spin.setRange(0, 50)
        self.width_spin.setValue(self.draw_width)
        self.width_spin.valueChanged.connect(self._on_width_changed)
        draw_layout.addWidget(self.width_spin)

        self.undo_button = QPushButton("Undo")
        self.undo_button.clicked.connect(self._undo_drawing)
        draw_layout.addWidget(self.undo_button)

        self.delete_selected_button = QPushButton("Delete Selected")
        self.delete_selected_button.setEnabled(False)
        self.delete_selected_button.clicked.connect(self._delete_selected_drawing)
        draw_layout.addWidget(self.delete_selected_button)

        self.clear_drawings_button = QPushButton("Clear Drawings")
        self.clear_drawings_button.clicked.connect(self._clear_drawings)
        draw_layout.addWidget(self.clear_drawings_button)

        self.view.mousePressEvent = self._view_mouse_press_event
        self.view.mouseMoveEvent = self._view_mouse_move_event
        self.view.mouseReleaseEvent = self._view_mouse_release_event
        self.view.wheelEvent = self._view_wheel_event

    def _set_tool(self, tool_id: str):
        self.active_tool = tool_id
        if tool_id != "select":
            self._select_drawing(None)
        if tool_id in ("pan", "select"):
            self.view.setCursor(Qt.CursorShape.ArrowCursor)
        else:
            self.view.setCursor(Qt.CursorShape.CrossCursor)

    def _select_drawing(self, index):
        if self._selection_outline and self._selection_outline.scene():
            self.scene.removeItem(self._selection_outline)
        self._selection_outline = None
        self.selected_index = index

        if index is None or not (0 <= index < len(self.drawing_items)):
            self.selected_index = None
            self.delete_selected_button.setEnabled(False)
            return

        self.delete_selected_button.setEnabled(True)
        item = self.drawing_items[index]
        data = self.drawings[index]

        # Highlight the selected shape on the GM screen only
        pen = QPen(QColor("#00ffcc"), 2, Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        self._selection_outline = QGraphicsRectItem(item.boundingRect().adjusted(-4, -4, 4, 4), self.map_item)
        self._selection_outline.setPen(pen)

        # Load the selected shape's properties into the toolbar
        self.border_color = QColor(data.get("border_color", "#ff4444"))
        self.fill_color = QColor(data.get("fill_color", self.border_color.name()))
        self.fill_opacity = data.get("fill_opacity", 25)
        self.draw_width = data.get("width", 4)
        self._update_color_button_styles()

        self.opacity_spin.blockSignals(True)
        self.opacity_spin.setValue(self.fill_opacity)
        self.opacity_spin.blockSignals(False)

        self.width_spin.blockSignals(True)
        self.width_spin.setValue(self.draw_width)
        self.width_spin.blockSignals(False)

    def _refresh_selected_drawing(self):
        if self.selected_index is None or self.map_item is None:
            return
        idx = self.selected_index
        old_item = self.drawing_items[idx]
        if old_item.scene():
            self.scene.removeItem(old_item)

        new_item = create_drawing_item(self.drawings[idx], parent=self.map_item)
        if idx + 1 < len(self.drawing_items):
            new_item.stackBefore(self.drawing_items[idx + 1])
        self.drawing_items[idx] = new_item

        # Refresh highlight box and sync to player screen
        self._select_drawing(idx)
        self.drawings_changed.emit(self.drawings)

    def _delete_selected_drawing(self):
        if self.selected_index is None:
            return
        idx = self.selected_index
        self.drawings.pop(idx)
        item = self.drawing_items.pop(idx)
        if item.scene():
            self.scene.removeItem(item)
        self._select_drawing(None)
        self.drawings_changed.emit(self.drawings)

    def _pick_border_color(self):
        color = QColorDialog.getColor(self.border_color, self, "Select Border Color")
        if color.isValid():
            self.border_color = color
            self._update_color_button_styles()
            if self.selected_index is not None:
                self.drawings[self.selected_index]["border_color"] = color.name()
                self._refresh_selected_drawing()

    def _pick_fill_color(self):
        color = QColorDialog.getColor(self.fill_color, self, "Select Fill Color")
        if color.isValid():
            self.fill_color = color
            self._update_color_button_styles()
            if self.selected_index is not None:
                self.drawings[self.selected_index]["fill_color"] = color.name()
                self._refresh_selected_drawing()

    def _on_opacity_changed(self, value: int):
        self.fill_opacity = value
        if self.selected_index is not None:
            self.drawings[self.selected_index]["fill_opacity"] = value
            self._refresh_selected_drawing()

    def _on_width_changed(self, value: int):
        self.draw_width = value
        if self.selected_index is not None:
            self.drawings[self.selected_index]["width"] = value
            self._refresh_selected_drawing()

    def _update_color_button_styles(self):
        for btn, color in (
            (self.border_color_button, self.border_color),
            (self.fill_color_button, self.fill_color),
        ):
            text_color = "#000000" if color.lightness() > 140 else "#ffffff"
            btn.setStyleSheet(f"background-color: {color.name()}; color: {text_color};")

    def _update_color_button_style(self):
        self.color_button.setStyleSheet(
            f"background-color: {self.draw_color.name()}; color: #ffffff;"
        )

    def _undo_drawing(self):
        if not self.drawings:
            return
        self._select_drawing(None)
        self.drawings.pop()
        item = self.drawing_items.pop()
        if item.scene():
            self.scene.removeItem(item)
        self.drawings_changed.emit(self.drawings)

    def _clear_drawings(self):
        self._select_drawing(None)
        for item in self.drawing_items:
            if item.scene():
                self.scene.removeItem(item)
        self.drawings.clear()
        self.drawing_items.clear()
        self.drawings_changed.emit(self.drawings)

    def _load_history(self):
        try:
            with open("map_settings.json", "r") as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return {}

    def _save_history(self):
        with open("map_settings.json", "w") as f:
            json.dump(self.map_history, f, indent=4)

    def _save_current_map_state(self):
        if self.current_map_path and self.map_item:
            self.map_history[self.current_map_path] = {
                "pos": [self.map_item.pos().x(), self.map_item.pos().y()],
                "zoom_factor": self.zoom_factor,
                "rotation": self.current_rotation
            }

    def _load_map(self):
        file_dialog = QFileDialog(self)
        file_dialog.setNameFilter("Images (*.png *.jpg *.jpeg *.bmp *.svg)")
        if file_dialog.exec():
            self._save_current_map_state()
            file_path = file_dialog.selectedFiles()[0]
            self.current_map_path = file_path

            state = self.map_history.get(self.current_map_path)
            self.current_rotation = state.get("rotation", 0) if state else 0

            self._display_map(file_path, state)
            self.recenter_map_button.setEnabled(True)
            self.rotate_map_button.setEnabled(True)

    def _get_base_scale(self):
        if not self.map_item:
            return 1.0
        rect = self.map_item.boundingRect()
        if rect.width() <= 0 or rect.height() <= 0:
            return 1.0
        return min(self.view.viewport().width() / rect.width(), self.view.viewport().height() / rect.height())

    def _display_map(self, file_path: str, state=None):
        self.scene.clear()
        self.drawings.clear()
        self.drawing_items.clear()
        self._preview_item = None
        self._active_drawing_data = None
        self.selected_index = None
        self._selection_outline = None
        self.delete_selected_button.setEnabled(False)

        is_svg = file_path.lower().endswith('.svg')
        if is_svg:
            self.map_item = QGraphicsSvgItem(file_path)
            self.original_pixmap = None
        else:
            pixmap = QPixmap(file_path)
            if pixmap.isNull():
                print("Failed to load image.")
                self.map_item = None
                self.original_pixmap = None
                return
            self.map_item = QGraphicsPixmapItem(pixmap)
            self.original_pixmap = pixmap

        self.scene.addItem(self.map_item)
        self.map_item.setTransformOriginPoint(self.map_item.boundingRect().center())
        self.view.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)

        if state:
            self.map_item.setPos(QPointF(state["pos"][0], state["pos"][1]))
            self.zoom_factor = state.get("zoom_factor", 1.0)
            self.current_rotation = state.get("rotation", 0)

            val = int(self.zoom_factor * 100)
            self.scale_slider.blockSignals(True)
            self.scale_slider.setValue(val)
            self.scale_slider.blockSignals(False)
            self.scale_input.setText(str(val))
        else:
            self.map_item.setPos(-self.map_item.boundingRect().center())
            self.zoom_factor = 1.0

        self._apply_view_transform()

        if not state:
            self.scale_slider.setValue(int(self.zoom_factor * 100))

        self.map_item.setRotation(self.current_rotation)

        self.map_loaded.emit(file_path, self.current_rotation)
        self._emit_map_view_state()

    def _rotate_map(self):
        if self.map_item is None:
            return
        self.current_rotation = (self.current_rotation + 90) % 360
        self.map_item.setRotation(self.current_rotation)
        self._emit_map_view_state()

    def _recenter_map(self):
        if self.map_item is None:
            return
        self.map_item.setPos(-self.map_item.boundingRect().center())
        self.view.centerOn(0, 0)
        self._emit_map_view_state()

    def _map_event_to_local(self, event: QMouseEvent) -> QPointF:
        scene_pos = self.view.mapToScene(event.position().toPoint())
        return self.map_item.mapFromScene(scene_pos)

    def _update_preview_item(self):
        if self._preview_item and self._preview_item.scene():
            self.scene.removeItem(self._preview_item)
        self._preview_item = create_drawing_item(self._active_drawing_data, parent=self.map_item)
        self.preview_changed.emit(self._active_drawing_data)

    def _update_calibration_box(self, start: QPointF, end: QPointF):
        if self._calibration_item and self._calibration_item.scene():
            self.scene.removeItem(self._calibration_item)
        rect = QRectF(start, end).normalized()
        pen = QPen(QColor("#00ffcc"), 2, Qt.PenStyle.DashLine)
        pen.setCosmetic(True)  # Keeps the dashed line crisp at any zoom level
        self._calibration_item = QGraphicsRectItem(rect, self.map_item)
        self._calibration_item.setPen(pen)

    def _view_mouse_press_event(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton and self.map_item:
            if self.active_tool == "pan":
                self._pan = True
                self._pan_start_point = self.view.mapToScene(event.position().toPoint())
                self.view.setCursor(Qt.CursorShape.ClosedHandCursor)
            elif self.active_tool == "calibrate":
                self._calibrating_start = self._map_event_to_local(event)
                self._update_calibration_box(self._calibrating_start, self._calibrating_start)
            elif self.active_tool == "select":
                scene_pos = self.view.mapToScene(event.position().toPoint())
                # Small hit box in scene space so thin lines/freehand strokes are easy to click
                scale = max(self.view.transform().m11(), 0.01)
                tol = 6.0 / scale
                hit_rect = QRectF(scene_pos.x() - tol, scene_pos.y() - tol, tol * 2, tol * 2)

                matched_index = None
                for item in self.scene.items(hit_rect):
                    if item in self.drawing_items:
                        matched_index = self.drawing_items.index(item)
                        break
                self._select_drawing(matched_index)
            else:
                local_pos = self._map_event_to_local(event)
                pt = [local_pos.x(), local_pos.y()]
                if self.active_tool == "freehand":
                    self._active_drawing_data = {
                        "type": "freehand",
                        "border_color": self.border_color.name(),
                        "width": self.draw_width,
                        "points": [pt],
                    }
                else:
                    self._active_drawing_data = {
                        "type": self.active_tool,
                        "border_color": self.border_color.name(),
                        "fill_color": self.fill_color.name(),
                        "fill_opacity": self.fill_opacity,
                        "width": self.draw_width,
                        "start": pt,
                        "end": pt,
                    }
                self._update_preview_item()
        super(QGraphicsView, self.view).mousePressEvent(event)

    def _view_mouse_move_event(self, event: QMouseEvent):
        if self._pan and self.map_item:
            current_mouse_pos_scene = self.view.mapToScene(event.position().toPoint())
            delta_scene = current_mouse_pos_scene - self._pan_start_point
            self.map_item.setPos(self.map_item.pos() + delta_scene)
            self._pan_start_point = current_mouse_pos_scene
            self._emit_map_view_state()
        elif self._calibrating_start is not None and self.map_item:
            local_pos = self._map_event_to_local(event)
            self._update_calibration_box(self._calibrating_start, local_pos)
        elif self._active_drawing_data and self.map_item:
            local_pos = self._map_event_to_local(event)
            pt = [local_pos.x(), local_pos.y()]
            if self._active_drawing_data["type"] == "freehand":
                self._active_drawing_data["points"].append(pt)
            else:
                self._active_drawing_data["end"] = pt
            self._update_preview_item()
        super(QGraphicsView, self.view).mouseMoveEvent(event)

    def _view_mouse_release_event(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            if self._pan:
                self._pan = False
                self.view.setCursor(Qt.CursorShape.ArrowCursor)
                self._emit_map_view_state()
            elif self._calibrating_start is not None and self.map_item:
                local_end = self._map_event_to_local(event)
                rect = QRectF(self._calibrating_start, local_end).normalized()

                if self._calibration_item and self._calibration_item.scene():
                    self.scene.removeItem(self._calibration_item)
                self._calibration_item = None
                self._calibrating_start = None

                # Average width and height so slightly off-square drags still work cleanly
                square_local_size = (rect.width() + rect.height()) / 2.0
                if square_local_size > 2.0:
                    self.calibrate_grid_requested.emit(square_local_size)
            elif self._active_drawing_data and self.map_item:
                self.drawings.append(self._active_drawing_data)
                if self._preview_item:
                    self.drawing_items.append(self._preview_item)
                self._preview_item = None
                self._active_drawing_data = None
                self.preview_changed.emit(None)
                self.drawings_changed.emit(self.drawings)
        super(QGraphicsView, self.view).mouseReleaseEvent(event)

    def apply_calibrated_zoom(self, zoom_factor: float):
        val = int(round(zoom_factor * 100))
        clamped = max(self.scale_slider.minimum(), min(self.scale_slider.maximum(), val))
        self.scale_slider.setValue(clamped)

    def _view_wheel_event(self, event):
        zoom_factor = 1.15
        current_value = self.scale_slider.value()
        if event.angleDelta().y() > 0:
            new_value = int(current_value * zoom_factor)
        else:
            new_value = int(current_value / zoom_factor)
        self.scale_slider.setValue(max(self.scale_slider.minimum(), min(self.scale_slider.maximum(), new_value)))

    def _apply_view_transform(self):
        if not self.map_item:
            return
        base = self._get_base_scale()
        total_scale = base * self.zoom_factor
        self.view.setTransform(QTransform().scale(total_scale, total_scale))
        self.view.centerOn(0, 0)

    def _on_player_scale_slider_changed(self, value):
        self.zoom_factor = value / 100.0
        self.scale_input.setText(str(value))
        self._apply_view_transform()
        self._emit_map_view_state()

    def _on_player_scale_input_finished(self):
        try:
            value = int(self.scale_input.text())
            if 10 <= value <= 5000:
                self.scale_slider.setValue(value)
            else:
                self.scale_input.setText(str(self.scale_slider.value()))
        except ValueError:
            self.scale_input.setText(str(self.scale_slider.value()))

    def _increase_player_scale(self):
        step = 10 if QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier else 1
        current_value = self.scale_slider.value()
        new_value = min(self.scale_slider.maximum(), current_value + step)
        self.scale_slider.setValue(new_value)

    def _decrease_player_scale(self):
        step = 10 if QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier else 1
        current_value = self.scale_slider.value()
        new_value = max(self.scale_slider.minimum(), current_value - step)
        self.scale_slider.setValue(new_value)

    def _emit_map_view_state(self):
        if self.map_item:
            self.view_state_changed.emit(self.map_item.pos(), self.zoom_factor, self.current_rotation)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.map_item:
            self._apply_view_transform()

    def closeEvent(self, event):
        self._save_current_map_state()
        self._save_history()
        self.closing.emit()
        super().closeEvent(event)

    def keyPressEvent(self, event):
        if (
                event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace)
                and self.selected_index is not None
                and not isinstance(self.focusWidget(), (QLineEdit, QSpinBox))
        ):
            self._delete_selected_drawing()
            return
        super().keyPressEvent(event)