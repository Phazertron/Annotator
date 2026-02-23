"""Main window: central orchestrator wiring all components."""
from __future__ import annotations

import os
from typing import Optional

from PyQt5.QtWidgets import (
    QMainWindow, QDockWidget, QToolBar, QAction, QActionGroup,
    QMessageBox, QUndoStack, QWidget, QVBoxLayout, QStackedWidget,
    QFileDialog, QProgressBar, QLabel, QScrollArea, QSizePolicy,
    QWhatsThis, QMenuBar, QMenu,
)
from PyQt5.QtGui import QPixmap, QKeySequence, QIcon, QColor, QPainter, QPen
from PyQt5.QtCore import Qt, QTimer

from annotator.models.schema import SchemaConfig
from annotator.models.annotation import Annotation, ImageAnnotations
from annotator.canvas.graphics_scene import AnnotationGraphicsScene
from annotator.canvas.graphics_view import AnnotationGraphicsView
from annotator.panels.image_browser import ImageBrowserPanel
from annotator.panels.annotation_tree import AnnotationTreePanel
from annotator.panels.tool_options import ToolOptionsPanel
from annotator.panels.schema_panel import SchemaPanel
from annotator.panels.schema_editor import SchemaEditorWidget
from annotator.panels.statistics_panel import StatisticsPanel
from annotator.io.sidecar import SidecarIO
from annotator.io.backup import BackupManager
from annotator.io.export import export_coco, export_yolo
from annotator.tools.select_tool import SelectTool
from annotator.tools.box_tool import BoxDrawTool
from annotator.tools.point_tool import PointPlaceTool
from annotator.commands.annotation_commands import (
    AddAnnotationCommand, RemoveAnnotationCommand, MoveAnnotationCommand,
    ResizeAnnotationCommand,
)
from annotator.theme import apply_theme, load_prefs, save_prefs


class MainWindow(QMainWindow):
    def __init__(self, schemas: list[SchemaConfig] | SchemaConfig, dataset_path: str):
        super().__init__()
        # Normalize to list for backwards compat
        if isinstance(schemas, SchemaConfig):
            schemas = [schemas]
        self.schemas = schemas
        self.schema_map: dict[str, SchemaConfig] = {s.schema_name: s for s in schemas}
        self.active_schema = schemas[0]
        # Alias for compatibility with tools that reference self.schema
        self.schema = self.active_schema

        self.dataset_path = dataset_path
        self.undo_stack = QUndoStack(self)

        self.current_image_path: Optional[str] = None
        self.current_image_name: Optional[str] = None
        # Per-schema annotation state
        self._all_annotations: dict[str, Optional[ImageAnnotations]] = {
            s.schema_name: None for s in schemas
        }
        self.current_pixmap: Optional[QPixmap] = None
        self._dirty: dict[str, bool] = {s.schema_name: False for s in schemas}
        self._active_parent_uid: Optional[str] = None
        self._lock_size = False
        self._base_size_factor = 1.0
        self._rotation: int = 0  # Display rotation in degrees (0, 90, 180, 270)

        schema_names = [s.schema_name for s in schemas]
        title = "Annotator - " + ", ".join(schema_names)
        self.setWindowTitle(title)
        self.resize(1400, 900)

        self._setup_central_widget()
        self._setup_panels()
        self._setup_menubar()
        self._setup_toolbar()
        self._setup_statusbar()
        self._setup_shortcuts()

        # Highlight initial active schema panel
        for sn, panel in self._schema_panels.items():
            panel.set_active(sn == self.active_schema.schema_name)

        # Backup system
        self._backup_mgr = BackupManager(self.dataset_path)
        self._backup_timer = QTimer(self)
        self._backup_timer.setInterval(60_000)  # 60 seconds
        self._backup_timer.timeout.connect(self._write_periodic_backup)
        self._backup_timer.start()

        # Check for crash recovery on startup
        QTimer.singleShot(500, self._check_recovery)

    # --- Active schema's annotations (property for command compatibility) ---

    @property
    def current_annotations(self) -> Optional[ImageAnnotations]:
        """Returns the active schema's annotations. Used by undo commands."""
        return self._all_annotations.get(self.active_schema.schema_name)

    # --- Setup ---

    def _setup_central_widget(self):
        self.scene = AnnotationGraphicsScene(schema=self.active_schema, parent=self)
        self.view = AnnotationGraphicsView(scene=self.scene, parent=self)
        self.view.zoom_changed.connect(self._on_zoom_changed)
        self.scene.annotation_resized.connect(self._on_annotation_resized)

        # Schema editor
        schemas_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "schemas"
        )
        self.schema_editor = SchemaEditorWidget(
            schemas=self.schemas, schemas_dir=schemas_dir, parent=self,
        )
        self.schema_editor.schema_saved.connect(self._on_schema_saved)
        self.schema_editor.schema_activated.connect(self._on_schema_toggled)
        self.schema_editor.schema_created.connect(self._on_schema_created)
        self.schema_editor.schema_deleted.connect(self._on_schema_deleted)

        # Statistics panel
        self.statistics_panel = StatisticsPanel(parent=self)
        self.statistics_panel.set_context(self.dataset_path, self.schemas)

        # Stacked widget: index 0 = annotate, index 1 = schema editor, index 2 = statistics
        self._central_stack = QStackedWidget()
        self._central_stack.addWidget(self.view)
        self._central_stack.addWidget(self.schema_editor)
        self._central_stack.addWidget(self.statistics_panel)
        self.setCentralWidget(self._central_stack)

    def _setup_panels(self):
        # --- Left top dock: schema panels (scrollable) ---
        self._schema_scroll = QScrollArea()
        self._schema_scroll.setWidgetResizable(True)
        self._schema_scroll.setFrameShape(QScrollArea.NoFrame)
        self._schema_scroll_content = QWidget()
        self._schema_scroll_layout = QVBoxLayout(self._schema_scroll_content)
        self._schema_scroll_layout.setContentsMargins(0, 0, 0, 0)

        self._schema_panels: dict[str, SchemaPanel] = {}
        for schema in self.schemas:
            panel = SchemaPanel(schema, parent=self._schema_scroll_content)
            panel.tool_selected.connect(self._on_schema_tool_selected)
            panel.mark_empty_requested.connect(self._on_mark_empty_for_schema)
            panel.schema_clicked.connect(self._on_schema_panel_clicked)
            self._schema_panels[schema.schema_name] = panel
            self._schema_scroll_layout.addWidget(panel)

        self._schema_scroll_layout.addStretch()
        self._schema_scroll.setWidget(self._schema_scroll_content)

        self._left_dock_top = QDockWidget("Schemas", self)
        self._left_dock_top.setWidget(self._schema_scroll)
        self._left_dock_top.setMinimumWidth(200)
        self._left_dock_top.setWhatsThis(
            "Schema panels — click a schema header to switch to it, "
            "or click a tool button to start annotating with that type. "
            "Press 1-9 to quick-select tools, Tab to cycle schemas."
        )
        self.addDockWidget(Qt.LeftDockWidgetArea, self._left_dock_top)

        # --- Left bottom dock: image browser ---
        schema_names = [s.schema_name for s in self.schemas]
        self.image_browser = ImageBrowserPanel(
            dataset_path=self.dataset_path,
            schema_names=schema_names,
            parent=self,
        )

        self._left_dock_bottom = QDockWidget("Images", self)
        self._left_dock_bottom.setWidget(self.image_browser)
        self._left_dock_bottom.setMinimumWidth(200)
        self._left_dock_bottom.setWhatsThis(
            "Image browser — lists all images in the dataset folder. "
            "Green = fully tagged, yellow = partially tagged. "
            "Use the search box to filter by filename. "
            "Ctrl+Left/Right to navigate, N for next untagged."
        )
        self.addDockWidget(Qt.LeftDockWidgetArea, self._left_dock_bottom)

        # Stack left docks vertically (resizable like the right side)
        self.splitDockWidget(self._left_dock_top, self._left_dock_bottom, Qt.Vertical)

        # --- Right top: annotation tree ---
        self.annotation_tree = AnnotationTreePanel(
            schema=self.active_schema, parent=self
        )
        self._right_dock_top = QDockWidget("Annotations", self)
        self._right_dock_top.setWidget(self.annotation_tree)
        self._right_dock_top.setMinimumWidth(250)
        self._right_dock_top.setWhatsThis(
            "Annotation tree — shows all annotations for the current image. "
            "Click an annotation to select it on the canvas. "
            "Use the eye checkboxes to toggle visibility. "
            "Drag annotations to reparent them."
        )
        self.addDockWidget(Qt.RightDockWidgetArea, self._right_dock_top)

        # --- Right bottom: tool options ---
        self.tool_options = ToolOptionsPanel(schema=self.active_schema, parent=self)
        self._right_dock_bottom = QDockWidget("Options", self)
        self._right_dock_bottom.setWidget(self.tool_options)
        self._right_dock_bottom.setWhatsThis(
            "Options panel — shows image flags, annotation flags and tags "
            "for the selected annotation, plus a keyboard shortcuts reference."
        )
        self.addDockWidget(Qt.RightDockWidgetArea, self._right_dock_bottom)

        # Stack right docks vertically
        self.splitDockWidget(self._right_dock_top, self._right_dock_bottom, Qt.Vertical)

        # Connect signals
        self.image_browser.image_selected.connect(self.on_image_selected)
        self.annotation_tree.annotation_selected.connect(self._on_tree_selection)
        self.annotation_tree.delete_requested.connect(self.on_delete_requested)
        self.tool_options.flag_changed.connect(self._on_flag_changed)
        self.tool_options.annotation_flag_changed.connect(self._on_annotation_flag_changed)
        self.tool_options.annotation_tag_changed.connect(self._on_annotation_tag_changed)
        self.annotation_tree.reparent_requested.connect(self._on_reparent_requested)
        self.annotation_tree.visibility_changed.connect(self._on_visibility_changed)

    def _setup_menubar(self):
        menubar = self.menuBar()

        # --- File menu ---
        file_menu = menubar.addMenu("File")

        save_act = file_menu.addAction("Save")
        save_act.triggered.connect(self.save_all)

        file_menu.addSeparator()

        export_menu = file_menu.addMenu("Export")
        export_coco_act = export_menu.addAction("Export COCO JSON...")
        export_coco_act.triggered.connect(self._export_coco)
        export_yolo_act = export_menu.addAction("Export YOLO TXT...")
        export_yolo_act.triggered.connect(self._export_yolo)

        file_menu.addSeparator()
        open_act = file_menu.addAction("Open Dataset...")
        open_act.triggered.connect(self._on_open_dataset)

        # --- Edit menu ---
        edit_menu = menubar.addMenu("Edit")

        batch_notarget_act = edit_menu.addAction("Batch Mark No Target...")
        batch_notarget_act.triggered.connect(self._batch_mark_no_target)

        batch_delete_act = edit_menu.addAction("Batch Delete Annotations of Type...")
        batch_delete_act.triggered.connect(self._batch_delete_type)

    def _setup_toolbar(self):
        toolbar = QToolBar("Tools", self)
        toolbar.setMovable(False)
        self.addToolBar(Qt.TopToolBarArea, toolbar)

        # Tab switching (anchored to the left, first items in toolbar)
        tab_group = QActionGroup(self)
        tab_group.setExclusive(True)

        self._annotate_tab = QAction("Annotate", self)
        self._annotate_tab.setCheckable(True)
        self._annotate_tab.setChecked(True)
        self._annotate_tab.setToolTip("Switch to annotation view")
        self._annotate_tab.triggered.connect(lambda: self._switch_tab(0))
        tab_group.addAction(self._annotate_tab)
        toolbar.addAction(self._annotate_tab)

        self._editor_tab = QAction("Schema Editor", self)
        self._editor_tab.setCheckable(True)
        self._editor_tab.setToolTip("Switch to schema editor")
        self._editor_tab.triggered.connect(lambda: self._switch_tab(1))
        tab_group.addAction(self._editor_tab)
        toolbar.addAction(self._editor_tab)

        self._stats_tab = QAction("Statistics", self)
        self._stats_tab.setCheckable(True)
        self._stats_tab.setToolTip("View dataset statistics and annotation progress")
        self._stats_tab.triggered.connect(lambda: self._switch_tab(2))
        tab_group.addAction(self._stats_tab)
        toolbar.addAction(self._stats_tab)

        toolbar.addSeparator()

        # Select tool
        select_action = QAction(self._load_system_icon("select"), "Select", self)
        select_action.setCheckable(True)
        select_action.setChecked(True)
        select_action.setShortcut("V")
        select_action.setToolTip("Select / Move (V)")
        select_action.triggered.connect(lambda: self._activate_select_tool())
        toolbar.addAction(select_action)
        self._select_action = select_action

        toolbar.addSeparator()

        # Fit view button
        fit_action = QAction(self._load_system_icon("fit"), "Fit View", self)
        fit_action.setShortcut("F")
        fit_action.setToolTip("Fit image to view (F)")
        fit_action.triggered.connect(self.view.fit_image)
        toolbar.addAction(fit_action)

        # Rotate buttons
        rotate_left_action = QAction(self._load_system_icon("rotate_left"), "Rotate Left", self)
        rotate_left_action.setShortcut("Ctrl+Shift+R")
        rotate_left_action.setToolTip("Rotate image 90° left (Ctrl+Shift+R)")
        rotate_left_action.triggered.connect(lambda: self._rotate_image(-90))
        toolbar.addAction(rotate_left_action)

        rotate_right_action = QAction(self._load_system_icon("rotate_right"), "Rotate Right", self)
        rotate_right_action.setShortcut("Ctrl+R")
        rotate_right_action.setToolTip("Rotate image 90° right (Ctrl+R)")
        rotate_right_action.triggered.connect(lambda: self._rotate_image(90))
        toolbar.addAction(rotate_right_action)

        # Save button
        self._save_action = QAction(self._load_system_icon("save"), "Save", self)
        self._save_action.setShortcut(QKeySequence.Save)
        self._save_action.setToolTip("Save annotations (Ctrl+S)")
        self._save_action.setEnabled(False)
        self._save_action.triggered.connect(self.save_all)
        toolbar.addAction(self._save_action)

        # Open Dataset button
        open_action = QAction(self._load_system_icon("open"), "Open Dataset", self)
        open_action.setToolTip("Open a different dataset folder")
        open_action.triggered.connect(self._on_open_dataset)
        toolbar.addAction(open_action)

        toolbar.addSeparator()

        # Dark Mode toggle
        self._dark_mode_action = QAction(self._load_system_icon("dark_mode"), "Dark Mode", self)
        self._dark_mode_action.setCheckable(True)
        prefs = load_prefs()
        self._dark_mode_action.setChecked(prefs.get("dark_mode", False))
        self._dark_mode_action.setToolTip("Toggle dark theme")
        self._dark_mode_action.triggered.connect(self._on_dark_mode_toggled)
        toolbar.addAction(self._dark_mode_action)

        toolbar.addSeparator()

        # Annotation size controls
        size_up_action = QAction(self._load_system_icon("size_up"), "+", self)
        size_up_action.setShortcut("]")
        size_up_action.setToolTip("Increase annotation display size (])")
        size_up_action.triggered.connect(self._on_size_up)
        toolbar.addAction(size_up_action)

        size_down_action = QAction(self._load_system_icon("size_down"), "-", self)
        size_down_action.setShortcut("[")
        size_down_action.setToolTip("Decrease annotation display size ([)")
        size_down_action.triggered.connect(self._on_size_down)
        toolbar.addAction(size_down_action)

        self._lock_size_action = QAction(self._load_system_icon("lock_size"), "Lock", self)
        self._lock_size_action.setCheckable(True)
        self._lock_size_action.setChecked(False)
        self._lock_size_action.setToolTip("Lock: annotations scale with zoom")
        self._lock_size_action.triggered.connect(self._on_lock_size_toggled)
        toolbar.addAction(self._lock_size_action)

        toolbar.addSeparator()

        # WhatsThis help button
        help_action = QAction("?", self)
        help_action.setToolTip("What's This? — click then hover on any element for help")
        help_action.triggered.connect(QWhatsThis.enterWhatsThisMode)
        toolbar.addAction(help_action)

    def _load_system_icon(self, name: str) -> QIcon:
        """Load icon from icons/system/{name}.png if it exists."""
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        icon_path = os.path.join(base_dir, "icons", "system", f"{name}.png")
        if os.path.exists(icon_path):
            return QIcon(icon_path)
        return QIcon()

    def _setup_statusbar(self):
        sb = self.statusBar()
        self._path_label = QLabel(f"Dataset: {self.dataset_path}")
        sb.addPermanentWidget(self._path_label)
        self._progress_bar = QProgressBar()
        self._progress_bar.setMaximumWidth(150)
        self._progress_bar.setVisible(False)
        sb.addPermanentWidget(self._progress_bar)

    def _setup_shortcuts(self):
        undo_action = self.undo_stack.createUndoAction(self, "Undo")
        undo_action.setShortcut(QKeySequence.Undo)
        redo_action = self.undo_stack.createRedoAction(self, "Redo")
        redo_action.setShortcut(QKeySequence.Redo)
        self.addAction(undo_action)
        self.addAction(redo_action)

        # Tool quick-select: 1-9 activates Nth annotation type in active schema
        for i in range(9):
            act = QAction(self)
            act.setShortcut(str(i + 1))
            idx = i  # capture
            act.triggered.connect(lambda checked, n=idx: self._activate_tool_by_index(n))
            self.addAction(act)

        # Tab: cycle to next schema
        tab_act = QAction(self)
        tab_act.setShortcut("Tab")
        tab_act.triggered.connect(self._cycle_schema)
        self.addAction(tab_act)

        # Ctrl+Right / Ctrl+Left: next / prev image
        next_img = QAction(self)
        next_img.setShortcut("Ctrl+Right")
        next_img.triggered.connect(self._next_image)
        self.addAction(next_img)

        prev_img = QAction(self)
        prev_img.setShortcut("Ctrl+Left")
        prev_img.triggered.connect(self._prev_image)
        self.addAction(prev_img)

        # Space: toggle No Target on active schema
        space_act = QAction(self)
        space_act.setShortcut("Space")
        space_act.triggered.connect(
            lambda: self._on_mark_empty_for_schema(self.active_schema.schema_name)
        )
        self.addAction(space_act)

        # N: jump to next untagged image
        next_untag = QAction(self)
        next_untag.setShortcut("N")
        next_untag.triggered.connect(self._next_untagged_image)
        self.addAction(next_untag)

        # Start with select tool active
        self._activate_select_tool()

    def _activate_tool_by_index(self, index: int):
        """Activate the Nth root annotation type tool in the active schema."""
        # Collect only root types (not children)
        root_types = [t for t in self.active_schema.annotation_types if t.parent is None]
        if index >= len(root_types):
            return
        type_def = root_types[index]
        sn = self.active_schema.schema_name
        # Update panel button state (visual feedback)
        panel = self._schema_panels.get(sn)
        if panel:
            for tid, btn in panel._tool_buttons.items():
                btn.setChecked(tid == type_def.id)
        # Uncheck select tool and activate annotation tool directly
        self._select_action.setChecked(False)
        self._activate_annotation_tool(type_def.id)

    def _cycle_schema(self):
        """Cycle to the next schema."""
        if len(self.schemas) < 2:
            return
        names = [s.schema_name for s in self.schemas]
        idx = names.index(self.active_schema.schema_name)
        next_idx = (idx + 1) % len(names)
        self._switch_to_schema(names[next_idx])

    def _next_image(self):
        """Select the next image in the browser list."""
        lw = self.image_browser.list_widget
        row = lw.currentRow()
        if row < lw.count() - 1:
            lw.setCurrentRow(row + 1)

    def _prev_image(self):
        """Select the previous image in the browser list."""
        lw = self.image_browser.list_widget
        row = lw.currentRow()
        if row > 0:
            lw.setCurrentRow(row - 1)

    def _next_untagged_image(self):
        """Jump to the next untagged image after the current one."""
        model = self.image_browser.model
        entries = model.entries
        # Find current index in the full entry list
        current_idx = -1
        for i, e in enumerate(entries):
            if e.filename == self.current_image_name:
                current_idx = i
                break
        # Search forward then wrap
        for offset in range(1, len(entries) + 1):
            idx = (current_idx + offset) % len(entries)
            if not entries[idx].has_sidecar:
                self.image_browser.select_image(entries[idx].filename)
                return

    # --- Dataset switching ---

    def _on_open_dataset(self):
        new_path = QFileDialog.getExistingDirectory(
            self, "Select Dataset Folder", self.dataset_path
        )
        if not new_path:
            return
        # Save current work first
        if any(self._dirty.values()) and self.current_image_path:
            self.save_all()

        self.dataset_path = new_path
        self._path_label.setText(f"Dataset: {new_path}")

        # Show progress while loading image list
        self._progress_bar.setVisible(True)
        self._progress_bar.setRange(0, 0)  # indeterminate

        # Reset state
        self.current_image_path = None
        self.current_image_name = None
        self.current_pixmap = None
        for sn in self._all_annotations:
            self._all_annotations[sn] = None
            self._dirty[sn] = False
        self.scene.clear_annotations()
        self._rebuild_tree()
        self.undo_stack.clear()

        # Reload image browser with new path
        schema_names = [s.schema_name for s in self.schemas]
        self.image_browser.model.dataset_path = new_path
        self.image_browser.model.refresh()
        self.image_browser.refresh()

        self._progress_bar.setVisible(False)
        self.statusBar().showMessage(f"Opened dataset: {new_path}", 3000)

    # --- Schema switching ---

    def _switch_to_schema(self, schema_name: str):
        """Switch the active schema, rebuild scene and tree."""
        if schema_name == self.active_schema.schema_name:
            return
        schema = self.schema_map.get(schema_name)
        if not schema:
            return

        self.active_schema = schema
        self.schema = schema  # compatibility alias

        # Update scene and panels
        self.scene.set_schema(schema)
        self.annotation_tree.set_schema(schema)
        self.tool_options.set_schema(schema)

        # Rebuild canvas from this schema's annotations
        ann = self.current_annotations
        if ann:
            self.scene.rebuild_from_model(ann)
            self._rebuild_tree()
            self.tool_options.set_flags(ann.flags)
        else:
            self.scene.clear_annotations()
            self._rebuild_tree()
            self.tool_options.set_flags({})

        # Update schema panel active states
        for sn, panel in self._schema_panels.items():
            panel.set_active(sn == schema_name)

        # Reset parent selection
        self._active_parent_uid = None
        self._update_schema_panel_state()
        self.tool_options.clear_annotation_flags()
        self.tool_options.clear_annotation_tags()

        self.statusBar().showMessage(f"Active schema: {schema_name}", 2000)

    def _on_schema_panel_clicked(self, schema_name: str):
        """User clicked the schema panel header (not a tool button)."""
        if schema_name != self.active_schema.schema_name:
            self._switch_to_schema(schema_name)
            self._activate_select_tool()

    def _on_schema_tool_selected(self, schema_name: str, type_id: str):
        """User clicked a tool button in a schema panel."""
        if schema_name != self.active_schema.schema_name:
            # Switching schemas: switch and activate select tool
            self._switch_to_schema(schema_name)
            self._activate_select_tool()
            return

        # Same schema: activate the annotation tool
        # Deselect tools in other schema panels
        for sn, panel in self._schema_panels.items():
            if sn != schema_name:
                panel.deselect_all()

        # Uncheck the select button
        self._select_action.setChecked(False)

        # Activate the annotation tool
        self._activate_annotation_tool(type_id)

    def _on_mark_empty_for_schema(self, schema_name: str):
        """Toggle no_target flag for a specific schema (preserves annotations)."""
        if not self.current_image_path or not self.current_image_name:
            self.statusBar().showMessage("No image loaded", 3000)
            return

        schema = self.schema_map.get(schema_name)
        if not schema:
            return

        ann = self._all_annotations.get(schema_name)
        if not ann:
            ann = ImageAnnotations(
                image_filename=self.current_image_name,
                schema_name=schema_name,
                schema_version=schema.schema_version,
                flags={f.id: f.default for f in schema.image_flags},
            )
            self._all_annotations[schema_name] = ann

        # Toggle no_target
        was_empty = ann.flags.get("no_target", False)
        ann.flags["no_target"] = not was_empty
        self._dirty[schema_name] = True

        # If this is the active schema, rebuild the view
        if schema_name == self.active_schema.schema_name:
            self._rebuild_for_no_target(ann)
            self._active_parent_uid = None
            self._update_schema_panel_state()
            self.tool_options.clear_annotation_flags()
            self.tool_options.clear_annotation_tags()

        # Auto-save
        self.save_all()

        if not was_empty:
            self.statusBar().showMessage(
                f"Marked as no-target ({schema_name}): {self.current_image_name}", 3000
            )
        else:
            self.statusBar().showMessage(
                f"Unmarked ({schema_name}): annotations restored", 3000
            )

    def _rebuild_for_no_target(self, ann: ImageAnnotations):
        """Rebuild scene showing/hiding annotations based on no_target flag."""
        no_target = ann.flags.get("no_target", False)
        self.scene.rebuild_from_model(ann)
        if no_target:
            for item in self.scene._annotation_items.values():
                item.setVisible(False)
        self._rebuild_tree()
        self.tool_options.set_flags(ann.flags)

    # --- Tool activation ---

    def _activate_select_tool(self):
        # Deselect all schema panel tools
        for panel in self._schema_panels.values():
            panel.deselect_all()
        self._select_action.setChecked(True)
        tool = SelectTool(self)
        self.view.set_tool(tool)
        self.tool_options.set_tool_text("Select")

    def _activate_annotation_tool(self, type_id: str):
        type_def = self.active_schema.get_type(type_id)
        if type_def.type == "box":
            parent_uid = self._active_parent_uid if type_def.parent else None
            tool = BoxDrawTool(self, type_id, parent_uid=parent_uid)
        elif type_def.type == "point":
            parent_uid = self._active_parent_uid if type_def.parent else None
            tool = PointPlaceTool(self, type_id, parent_uid=parent_uid)
        else:
            return
        self.view.set_tool(tool)
        self.tool_options.set_tool_text(type_def.label)

    def set_active_parent(self, uid: Optional[str]):
        self._active_parent_uid = uid
        self._update_schema_panel_state()
        ann = self.current_annotations
        if uid and ann:
            annotation = ann.find_by_uid(uid)
            if annotation:
                type_def = self.active_schema.get_type(annotation.type_id)
                self.tool_options.set_parent_text(f"{type_def.label} ({annotation.uid[:8]})")
                self.tool_options.set_annotation_flags(annotation.uid, annotation.type_id, annotation.flags)
                self.tool_options.set_annotation_tags(annotation.uid, annotation.type_id, annotation.tags)
                return
        self.tool_options.set_parent_text("None")
        self.tool_options.clear_annotation_flags()
        self.tool_options.clear_annotation_tags()

    def _update_schema_panel_state(self):
        """Update child tool enable/disable state in the active schema panel."""
        disabled_children: set[str] = set()
        ann = self.current_annotations
        if self._active_parent_uid and ann:
            parent_ann = ann.find_by_uid(self._active_parent_uid)
            if parent_ann:
                disabled_children = self.active_schema.get_disabled_children(
                    parent_ann.type_id, parent_ann.tags
                )

        panel = self._schema_panels.get(self.active_schema.schema_name)
        if panel:
            panel.set_active_parent(self._active_parent_uid, disabled_children)

    # --- Image loading ---

    def on_image_selected(self, image_filename: str):
        # Auto-save if any schema is dirty
        if any(self._dirty.values()) and self.current_image_path:
            self.save_all()

        image_path = os.path.join(self.dataset_path, image_filename)
        if not os.path.exists(image_path):
            return

        self.current_image_path = image_path
        self.current_image_name = image_filename

        # Load image (unrotated original)
        pixmap = QPixmap(image_path)
        if pixmap.isNull():
            self.statusBar().showMessage(f"Failed to load: {image_filename}", 3000)
            return
        self.current_pixmap = pixmap

        # Load annotations for ALL schemas
        for schema in self.schemas:
            sn = schema.schema_name
            loaded = SidecarIO.load(image_path, sn)
            if loaded:
                self._all_annotations[sn] = loaded
            else:
                self._all_annotations[sn] = ImageAnnotations(
                    image_filename=image_filename,
                    schema_name=sn,
                    schema_version=schema.schema_version,
                    flags={f.id: f.default for f in schema.image_flags},
                )
            self._dirty[sn] = False

        # Restore rotation from saved flags (check any schema)
        self._rotation = 0
        for sn in self._all_annotations:
            ann = self._all_annotations[sn]
            if ann and "_rotation" in ann.flags:
                self._rotation = int(ann.flags["_rotation"])
                break

        # Always set the original unrotated pixmap on the scene
        self.scene.set_image(pixmap)

        # Rebuild scene from active schema's annotations
        active_ann = self.current_annotations
        if active_ann is None:
            self.scene.clear_annotations()
            self._rebuild_tree()
        elif active_ann.flags.get("no_target", False):
            self._rebuild_for_no_target(active_ann)
        else:
            self.scene.rebuild_from_model(active_ann)
            self._rebuild_tree()

        # Update flags panel
        self.tool_options.set_flags(active_ann.flags if active_ann else {})
        self.tool_options.clear_annotation_flags()
        self.tool_options.clear_annotation_tags()

        # Reset state
        self.undo_stack.clear()
        self._active_parent_uid = None
        self._update_schema_panel_state()

        # Apply rotation (view transform) and fit
        self.view.set_rotation(self._rotation)

        self.setWindowTitle(
            f"Annotator - {self.active_schema.schema_name} - {image_filename}"
        )
        self.statusBar().showMessage(f"Loaded: {image_filename}", 3000)

    # --- Annotation operations (called by tools) ---

    def on_annotation_added(self, annotation: Annotation):
        if not self.current_annotations:
            return

        # Auto-clear no_target when user adds an annotation
        if self.current_annotations.flags.get("no_target", False):
            self.current_annotations.flags["no_target"] = False
            self.tool_options.set_flags(self.current_annotations.flags)

        cmd = AddAnnotationCommand(self, annotation)
        self.undo_stack.push(cmd)

        # Auto-select newly created parent-capable annotations
        type_def = self.active_schema.get_type(annotation.type_id)
        if type_def.children:
            self.set_active_parent(annotation.uid)
            item = self.scene.get_item(annotation.uid)
            if item:
                self.scene.clearSelection()
                item.setSelected(True)

    def on_annotation_moved(self, uid: str, old_x: float, old_y: float,
                            new_x: float, new_y: float):
        cmd = MoveAnnotationCommand(self, uid, old_x, old_y, new_x, new_y)
        self.undo_stack.push(cmd)

    def _on_annotation_resized(self, uid: str,
                               old_x: float, old_y: float, old_w: float, old_h: float,
                               new_x: float, new_y: float, new_w: float, new_h: float):
        if not self.current_annotations:
            return
        cmd = ResizeAnnotationCommand(
            self, uid, old_x, old_y, old_w, old_h, new_x, new_y, new_w, new_h
        )
        self.undo_stack.push(cmd)

    def on_delete_requested(self, uid: str):
        if not self.current_annotations:
            return
        cmd = RemoveAnnotationCommand(self, uid)
        self.undo_stack.push(cmd)

    # --- Tree selection sync ---

    def _on_tree_selection(self, uid: str):
        self.scene.clearSelection()
        item = self.scene.get_item(uid)
        if item:
            item.setSelected(True)
            self.view.centerOn(item)

        ann = self.current_annotations
        if ann:
            annotation = ann.find_by_uid(uid)
            if annotation:
                type_def = self.active_schema.get_type(annotation.type_id)
                if type_def.children:
                    self.set_active_parent(uid)
                elif annotation.parent_uid:
                    self.set_active_parent(annotation.parent_uid)

    def _on_flag_changed(self, flag_id: str, value: bool):
        ann = self.current_annotations
        if ann:
            ann.flags[flag_id] = value
            self._mark_dirty()

    def _on_annotation_flag_changed(self, ann_uid: str, flag_id: str, value: bool):
        ann = self.current_annotations
        if not ann:
            return
        annotation = ann.find_by_uid(ann_uid)
        if annotation:
            annotation.flags[flag_id] = value
            self._mark_dirty()

            # If a disables_color_sampling flag was turned ON, clear sampled
            # colors from existing child annotations and refresh their items
            if value:
                type_def = self.active_schema.get_type(annotation.type_id)
                for fdef in type_def.annotation_flags:
                    if fdef.id == flag_id and fdef.disables_color_sampling:
                        for child in ann.get_children(ann_uid):
                            if child.sampled_color:
                                child.sampled_color = None
                                item = self.scene.get_item(child.uid)
                                if item:
                                    item.update()
                        break

            self._rebuild_tree()

    def _on_annotation_tag_changed(self, ann_uid: str, group_id: str, selected: str):
        ann = self.current_annotations
        if not ann:
            return
        annotation = ann.find_by_uid(ann_uid)
        if annotation:
            annotation.tags[group_id] = selected
            self._mark_dirty()
            self._update_schema_panel_state()
            self._rebuild_tree()

    # --- Zoom / display scale ---

    def _on_zoom_changed(self, zoom_factor: float):
        if not self._lock_size:
            self._update_annotation_display(zoom_factor)

    def _on_size_up(self):
        self._base_size_factor *= 1.25
        self._update_annotation_display(self.view._zoom_factor)

    def _on_size_down(self):
        self._base_size_factor = max(0.2, self._base_size_factor / 1.25)
        self._update_annotation_display(self.view._zoom_factor)

    def _on_lock_size_toggled(self, checked: bool):
        self._lock_size = checked
        if checked:
            for item in self.scene._annotation_items.values():
                item.update_display_scale(1.0)
        else:
            self._update_annotation_display(self.view._zoom_factor)

    def _update_annotation_display(self, zoom_factor: float):
        effective_scale = self._base_size_factor / max(zoom_factor, 0.01)
        for item in self.scene._annotation_items.values():
            item.update_display_scale(effective_scale)

    # --- Rotation ---

    def _rotate_image(self, delta: int):
        """Rotate the displayed image by delta degrees (±90)."""
        if not self.current_pixmap:
            return
        self._rotation = (self._rotation + delta) % 360
        self.view.set_rotation(self._rotation)
        # Store rotation in all schemas' flags so it persists
        for sn in self._all_annotations:
            ann = self._all_annotations[sn]
            if ann:
                ann.flags["_rotation"] = self._rotation
                self._dirty[sn] = True
        self._save_action.setEnabled(True)

    # --- Visibility ---

    def _on_visibility_changed(self, uid: str, visible: bool):
        item = self.scene.get_item(uid)
        if item:
            item.setVisible(visible)

    # --- Reparent ---

    def _on_reparent_requested(self, child_uid: str, new_parent_uid: str):
        ann = self.current_annotations
        if not ann:
            return
        child = ann.find_by_uid(child_uid)
        new_parent = ann.find_by_uid(new_parent_uid)
        if not child or not new_parent:
            return
        child_type = self.active_schema.get_type(child.type_id)
        if child_type.parent != new_parent.type_id:
            self.statusBar().showMessage(
                f"Cannot move {child_type.label} under "
                f"{self.active_schema.get_type(new_parent.type_id).label}", 3000
            )
            return
        if child.parent_uid == new_parent_uid:
            return
        child.parent_uid = new_parent_uid
        self._mark_dirty()
        self.scene.rebuild_from_model(ann)
        self._rebuild_tree()
        self.statusBar().showMessage(
            f"Moved {child_type.label} to "
            f"{self.active_schema.get_type(new_parent.type_id).label} ({new_parent_uid[:8]})", 3000
        )

    # --- Dark Mode ---

    def _on_dark_mode_toggled(self, checked: bool):
        from PyQt5.QtWidgets import QApplication
        apply_theme(QApplication.instance(), checked)
        prefs = load_prefs()
        prefs["dark_mode"] = checked
        save_prefs(prefs)

    # --- Tab switching ---

    def _switch_tab(self, index: int):
        """Switch between annotation view (0), schema editor (1), statistics (2)."""
        self._central_stack.setCurrentIndex(index)
        not_annotating = index != 0
        # Grey out side panels when not in annotation view
        for dock in (self._left_dock_top, self._left_dock_bottom, self._right_dock_top, self._right_dock_bottom):
            dock.widget().setEnabled(not not_annotating)
        # When returning to annotate, re-apply tool cursor and zoom anchor
        if index == 0:
            self.view.setTransformationAnchor(self.view.AnchorUnderMouse)
            tool = self.view._active_tool
            if tool:
                tool.activate()  # re-applies cursor
        # Refresh stats on switch to statistics tab
        if index == 2:
            self.statistics_panel.set_context(self.dataset_path, self.schemas)
            self.statistics_panel.refresh()

    # --- Schema editor callbacks ---

    def _on_schema_saved(self, schema_name: str):
        """Reload the edited schema from disk and refresh all panels."""
        schema = self.schema_map.get(schema_name)
        if not schema:
            return
        path = os.path.join(schema.schema_dir, f"{schema_name}.json")
        if not os.path.exists(path):
            return
        new_schema = SchemaConfig.load(path)

        # Replace in all data structures
        idx = next((i for i, s in enumerate(self.schemas) if s.schema_name == schema_name), None)
        if idx is not None:
            self.schemas[idx] = new_schema
        self.schema_map[schema_name] = new_schema

        if self.active_schema.schema_name == schema_name:
            self.active_schema = new_schema
            self.schema = new_schema
            self.scene.set_schema(new_schema)
            self.tool_options.set_schema(new_schema)
            self.annotation_tree.set_schema(new_schema)

        # Rebuild schema panel for this schema
        old_panel = self._schema_panels.get(schema_name)
        if old_panel:
            layout = self._schema_scroll_layout
            idx_in_layout = layout.indexOf(old_panel)
            layout.removeWidget(old_panel)
            old_panel.setParent(None)

            new_panel = SchemaPanel(new_schema, parent=self._schema_scroll_content)
            new_panel.tool_selected.connect(self._on_schema_tool_selected)
            new_panel.mark_empty_requested.connect(self._on_mark_empty_for_schema)
            new_panel.schema_clicked.connect(self._on_schema_panel_clicked)
            layout.insertWidget(idx_in_layout, new_panel)
            self._schema_panels[schema_name] = new_panel
            new_panel.set_active(schema_name == self.active_schema.schema_name)

        # Rebuild scene/tree if active
        ann = self._all_annotations.get(schema_name)
        if ann and schema_name == self.active_schema.schema_name:
            self.scene.rebuild_from_model(ann)
            self._rebuild_tree()
            self.tool_options.set_flags(ann.flags)

        self.statusBar().showMessage(f"Schema '{schema_name}' reloaded", 3000)

    def _on_schema_toggled(self, schema_name: str, active: bool):
        """Show/hide a schema panel and its annotations."""
        panel = self._schema_panels.get(schema_name)
        if panel:
            panel.setVisible(active)
        if not active and schema_name == self.active_schema.schema_name:
            # Switch to another visible schema
            for s in self.schemas:
                other_panel = self._schema_panels.get(s.schema_name)
                if s.schema_name != schema_name and other_panel and other_panel.isVisible():
                    self._switch_to_schema(s.schema_name)
                    break
        self._rebuild_tree()
        self.image_browser.refresh()

    def _on_schema_created(self, schema_path: str):
        """Load a newly created schema and add it to the app."""
        new_schema = SchemaConfig.load(schema_path)
        self.schemas.append(new_schema)
        self.schema_map[new_schema.schema_name] = new_schema
        self._dirty[new_schema.schema_name] = False

        # Initialize annotations for this schema if an image is loaded
        sn = new_schema.schema_name
        if self.current_image_name:
            self._all_annotations[sn] = ImageAnnotations(
                image_filename=self.current_image_name,
                schema_name=sn,
                schema_version=new_schema.schema_version,
                flags={f.id: f.default for f in new_schema.image_flags},
            )
        else:
            self._all_annotations[sn] = None

        # Create schema panel in the left dock scroll area
        parent_widget = self._schema_scroll_content
        parent_layout = self._schema_scroll_layout
        new_panel = SchemaPanel(new_schema, parent=parent_widget)
        new_panel.tool_selected.connect(self._on_schema_tool_selected)
        new_panel.mark_empty_requested.connect(self._on_mark_empty_for_schema)
        new_panel.schema_clicked.connect(self._on_schema_panel_clicked)
        # Insert before the stretch
        insert_idx = parent_layout.count() - 1
        parent_layout.insertWidget(insert_idx, new_panel)
        self._schema_panels[new_schema.schema_name] = new_panel

        # Update image browser schema list
        self.image_browser.model.schema_names = [s.schema_name for s in self.schemas]
        self.image_browser.model.refresh()
        self.image_browser.refresh()

        self._rebuild_tree()
        self.statusBar().showMessage(f"Schema '{new_schema.schema_name}' created", 3000)

    def _on_schema_deleted(self, schema_name: str):
        """Remove a deleted schema from the app."""
        # Remove panel
        panel = self._schema_panels.pop(schema_name, None)
        if panel:
            panel.setParent(None)

        # Remove from data structures
        self.schemas = [s for s in self.schemas if s.schema_name != schema_name]
        self.schema_map.pop(schema_name, None)
        self._all_annotations.pop(schema_name, None)
        self._dirty.pop(schema_name, None)

        # If we deleted the active schema, switch
        if self.active_schema.schema_name == schema_name and self.schemas:
            self._switch_to_schema(self.schemas[0].schema_name)

        # Update image browser
        self.image_browser.model.schema_names = [s.schema_name for s in self.schemas]
        self.image_browser.model.refresh()
        self.image_browser.refresh()

        self._rebuild_tree()
        self.statusBar().showMessage(f"Schema '{schema_name}' removed", 3000)

    # --- Save ---

    def save_all(self):
        """Save sidecar files only for dirty schemas."""
        if not self.current_image_path:
            return
        saved_files = []
        for schema in self.schemas:
            sn = schema.schema_name
            if not self._dirty.get(sn, False):
                continue
            ann = self._all_annotations.get(sn)
            if ann:
                if sn == self.active_schema.schema_name:
                    ann.flags.update(self.tool_options.get_flags())
                # If no annotations and not marked no_target, delete the sidecar
                no_target = ann.flags.get("no_target", False)
                if not ann.annotations and not no_target:
                    SidecarIO.delete(self.current_image_path, sn)
                else:
                    SidecarIO.save(self.current_image_path, ann, sn)
                self._dirty[sn] = False
                # Clear backup after successful save
                if self.current_image_name:
                    self._backup_mgr.clear_backup(self.current_image_name, sn)
                sidecar = SidecarIO.sidecar_path(self.current_image_path, sn)
                saved_files.append(os.path.basename(sidecar))
        self._save_action.setEnabled(any(self._dirty.values()))
        self.image_browser.refresh()
        if saved_files:
            self.statusBar().showMessage(f"Saved: {', '.join(saved_files)}", 3000)

    # Keep old name as alias for compatibility
    save_current = save_all

    def _rebuild_tree(self):
        """Rebuild the annotation tree showing all schemas."""
        self.annotation_tree.rebuild_all(
            self._all_annotations, self.schema_map,
            self.active_schema.schema_name,
        )

    def _mark_dirty(self):
        self._dirty[self.active_schema.schema_name] = True
        self._save_action.setEnabled(True)

    # --- Keyboard ---

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Delete:
            selected = self.scene.selectedItems()
            if selected and hasattr(selected[0], "annotation"):
                self.on_delete_requested(selected[0].annotation.uid)
                return
        super().keyPressEvent(event)

    # --- Export ---

    def _choose_schema_for_export(self) -> Optional[SchemaConfig]:
        """If multiple schemas, prompt user to pick one. Returns None on cancel."""
        if len(self.schemas) == 1:
            return self.schemas[0]
        from PyQt5.QtWidgets import QInputDialog
        names = [s.schema_name for s in self.schemas]
        name, ok = QInputDialog.getItem(
            self, "Select Schema", "Export annotations from:", names, 0, False
        )
        if not ok:
            return None
        return self.schema_map.get(name)

    def _export_coco(self):
        schema = self._choose_schema_for_export()
        if not schema:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export COCO JSON", f"{schema.schema_name}_coco.json",
            "JSON Files (*.json)"
        )
        if not path:
            return
        self._progress_bar.setVisible(True)
        self._progress_bar.setRange(0, 100)

        def progress(cur, total):
            if total > 0:
                self._progress_bar.setValue(int(cur / total * 100))

        count = export_coco(self.dataset_path, schema, path, progress)
        self._progress_bar.setVisible(False)
        self.statusBar().showMessage(
            f"Exported {count} images to COCO JSON: {os.path.basename(path)}", 5000
        )

    def _export_yolo(self):
        schema = self._choose_schema_for_export()
        if not schema:
            return
        out_dir = QFileDialog.getExistingDirectory(
            self, "Select YOLO Output Directory"
        )
        if not out_dir:
            return
        self._progress_bar.setVisible(True)
        self._progress_bar.setRange(0, 100)

        def progress(cur, total):
            if total > 0:
                self._progress_bar.setValue(int(cur / total * 100))

        count = export_yolo(self.dataset_path, schema, out_dir, progress)
        self._progress_bar.setVisible(False)
        self.statusBar().showMessage(
            f"Exported {count} images to YOLO format in: {out_dir}", 5000
        )

    # --- Batch Operations ---

    def _batch_mark_no_target(self):
        """Mark all untagged images as no_target for a selected schema."""
        schema = self._choose_schema_for_export()
        if not schema:
            return
        sn = schema.schema_name
        # Count untagged
        entries = self.image_browser.model.entries
        untagged = [e for e in entries if not e.sidecar_status.get(sn, False)]
        if not untagged:
            QMessageBox.information(self, "Batch Mark", "All images already have sidecars.")
            return
        reply = QMessageBox.question(
            self, "Batch Mark No Target",
            f"Mark {len(untagged)} untagged images as 'No Target' for schema '{sn}'?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        for entry in untagged:
            img_path = os.path.join(self.dataset_path, entry.filename)
            ann = ImageAnnotations(
                image_filename=entry.filename,
                schema_name=sn,
                schema_version=schema.schema_version,
                flags={"no_target": True},
            )
            SidecarIO.save(img_path, ann, sn)
        self.image_browser.model.refresh()
        self.image_browser.refresh()
        self.statusBar().showMessage(
            f"Marked {len(untagged)} images as no-target for '{sn}'", 5000
        )

    def _batch_delete_type(self):
        """Delete all annotations of a specific type across the dataset."""
        schema = self._choose_schema_for_export()
        if not schema:
            return
        from PyQt5.QtWidgets import QInputDialog
        type_ids = [td.id for td in schema.annotation_types]
        type_id, ok = QInputDialog.getItem(
            self, "Select Annotation Type",
            "Delete all annotations of type:", type_ids, 0, False
        )
        if not ok:
            return
        sn = schema.schema_name
        reply = QMessageBox.warning(
            self, "Batch Delete",
            f"Delete ALL '{type_id}' annotations across the entire dataset "
            f"for schema '{sn}'?\n\nThis cannot be undone!",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        modified = 0
        entries = self.image_browser.model.entries
        for entry in entries:
            img_path = os.path.join(self.dataset_path, entry.filename)
            ann = SidecarIO.load(img_path, sn)
            if not ann:
                continue
            original_count = len(ann.annotations)
            ann.annotations = [
                a for a in ann.annotations
                if a.type_id != type_id
            ]
            if len(ann.annotations) < original_count:
                SidecarIO.save(img_path, ann, sn)
                modified += 1
        # Reload current image if loaded
        if self.current_image_name:
            self.on_image_selected(self.current_image_name)
        self.image_browser.model.refresh()
        self.image_browser.refresh()
        self.statusBar().showMessage(
            f"Removed '{type_id}' from {modified} images", 5000
        )

    def closeEvent(self, event):
        if any(self._dirty.values()) and self.current_image_path:
            reply = QMessageBox.question(
                self, "Unsaved Changes",
                "Save current annotations before closing?",
                QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
            )
            if reply == QMessageBox.Save:
                self.save_all()
            elif reply == QMessageBox.Cancel:
                event.ignore()
                return
        # Clean exit: remove all backups
        self._backup_mgr.clear_all()
        event.accept()

    # --- Backup / Recovery ---

    def _write_periodic_backup(self):
        """Called by timer: write backups for any dirty annotations."""
        if not self.current_image_name:
            return
        for sn, dirty in self._dirty.items():
            if dirty:
                ann = self._all_annotations.get(sn)
                if ann:
                    self._backup_mgr.write_backup(self.current_image_name, ann, sn)

    def _check_recovery(self):
        """On startup, check for orphaned backup files and offer to restore."""
        schema_names = [s.schema_name for s in self.schemas]
        orphaned = self._backup_mgr.check_for_backups(schema_names)
        if not orphaned:
            return
        count = len(orphaned)
        images = set(img for img, _ in orphaned)
        reply = QMessageBox.question(
            self, "Recover Unsaved Work",
            f"Found {count} backup(s) from a previous session "
            f"({len(images)} image(s)).\n\n"
            "Would you like to restore them as saved annotations?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            restored = 0
            for img_file, sn in orphaned:
                ann = self._backup_mgr.restore_backup(img_file, sn)
                if ann:
                    img_path = os.path.join(self.dataset_path, img_file)
                    SidecarIO.save(img_path, ann, sn)
                    restored += 1
                self._backup_mgr.clear_backup(img_file, sn)
            self.image_browser.model.refresh()
            self.image_browser.refresh()
            self.statusBar().showMessage(
                f"Restored {restored} backup(s)", 5000
            )
        else:
            # Discard backups
            self._backup_mgr.clear_all()
