"""Statistics tab: dataset annotation progress, quality metrics, and plots."""
from __future__ import annotations

import math
import os
from collections import defaultdict
from pathlib import Path
from typing import Optional

import numpy as np
import pyqtgraph as pg

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QProgressBar, QGroupBox,
    QPushButton, QScrollArea, QTableWidget, QTableWidgetItem,
    QHeaderView, QTabWidget, QGridLayout,
)
from PyQt5.QtGui import QColor, QFont
from PyQt5.QtCore import Qt

from annotator.models.schema import SchemaConfig
from annotator.models.annotation import Annotation
from annotator.models.image_list import SUPPORTED_EXTENSIONS
from annotator.io.sidecar import SidecarIO

# pyqtgraph global config
pg.setConfigOptions(antialias=True, background="w", foreground="k")

# COCO-style size thresholds (area in pixels²)
SMALL_THRESHOLD = 32 * 32
MEDIUM_THRESHOLD = 96 * 96


def _shannon_diversity(counts: list[int]) -> float:
    """Shannon diversity index: H = -sum(pi * ln(pi))."""
    total = sum(counts)
    if total == 0:
        return 0.0
    h = 0.0
    for c in counts:
        if c > 0:
            p = c / total
            h -= p * math.log(p)
    return h


def _gini_coefficient(counts: list[int]) -> float:
    """Gini coefficient: 0 = perfectly balanced, 1 = max imbalance."""
    n = len(counts)
    if n == 0 or sum(counts) == 0:
        return 0.0
    sorted_counts = sorted(counts)
    total = sum(sorted_counts)
    cum = 0.0
    gini_sum = 0.0
    for i, c in enumerate(sorted_counts):
        cum += c
        gini_sum += cum
    return 1.0 - 2.0 * gini_sum / (n * total) + 1.0 / n


def _iou(a: Annotation, b: Annotation) -> float:
    """Intersection over Union between two box annotations."""
    x1 = max(a.x, b.x)
    y1 = max(a.y, b.y)
    x2 = min(a.x + a.w, b.x + b.w)
    y2 = min(a.y + a.h, b.y + b.h)
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    area_a = a.w * a.h
    area_b = b.w * b.h
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


class StatisticsPanel(QWidget):
    """Comprehensive dataset statistics with plots."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._dataset_path: Optional[str] = None
        self._schemas: list[SchemaConfig] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)

        # Top bar: title + refresh
        top = QHBoxLayout()
        title = QLabel("Dataset Statistics")
        title.setStyleSheet("font-size: 16px; font-weight: bold;")
        top.addWidget(title)
        top.addStretch()
        refresh_btn = QPushButton("Refresh")
        refresh_btn.setToolTip("Rescan all sidecar files and recalculate statistics")
        refresh_btn.clicked.connect(self.refresh)
        top.addWidget(refresh_btn)
        outer.addLayout(top)

        self._summary_label = QLabel("No dataset loaded.")
        outer.addWidget(self._summary_label)

        # Tab widget for sections
        self._tabs = QTabWidget()
        outer.addWidget(self._tabs)

        # --- Tab 1: Overview ---
        self._overview_scroll = QScrollArea()
        self._overview_scroll.setWidgetResizable(True)
        self._overview_content = QWidget()
        self._overview_layout = QVBoxLayout(self._overview_content)
        self._overview_layout.setAlignment(Qt.AlignTop)
        self._overview_scroll.setWidget(self._overview_content)
        self._tabs.addTab(self._overview_scroll, "Overview")

        # --- Tab 2: Geometry ---
        self._geo_scroll = QScrollArea()
        self._geo_scroll.setWidgetResizable(True)
        self._geo_content = QWidget()
        self._geo_layout = QVBoxLayout(self._geo_content)
        self._geo_layout.setAlignment(Qt.AlignTop)
        self._geo_scroll.setWidget(self._geo_content)
        self._tabs.addTab(self._geo_scroll, "Box Geometry")

        # --- Tab 3: Spatial ---
        self._spatial_scroll = QScrollArea()
        self._spatial_scroll.setWidgetResizable(True)
        self._spatial_content = QWidget()
        self._spatial_layout = QVBoxLayout(self._spatial_content)
        self._spatial_layout.setAlignment(Qt.AlignTop)
        self._spatial_scroll.setWidget(self._spatial_content)
        self._tabs.addTab(self._spatial_scroll, "Spatial Distribution")

        # --- Tab 4: Quality ---
        self._quality_scroll = QScrollArea()
        self._quality_scroll.setWidgetResizable(True)
        self._quality_content = QWidget()
        self._quality_layout = QVBoxLayout(self._quality_content)
        self._quality_layout.setAlignment(Qt.AlignTop)
        self._quality_scroll.setWidget(self._quality_content)
        self._tabs.addTab(self._quality_scroll, "Quality Metrics")

        # Track widgets for cleanup
        self._dynamic_widgets: list[QWidget] = []

    def set_context(self, dataset_path: str, schemas: list[SchemaConfig]):
        self._dataset_path = dataset_path
        self._schemas = schemas

    def _clear_dynamic(self):
        """Remove all dynamically created widgets from previous refresh."""
        for w in self._dynamic_widgets:
            w.setParent(None)
            w.deleteLater()
        self._dynamic_widgets.clear()

    def _add_widget(self, layout: QVBoxLayout, widget: QWidget):
        layout.addWidget(widget)
        self._dynamic_widgets.append(widget)

    def _add_label(self, layout: QVBoxLayout, text: str, bold: bool = False) -> QLabel:
        lbl = QLabel(text)
        if bold:
            f = lbl.font()
            f.setBold(True)
            lbl.setFont(f)
        self._add_widget(layout, lbl)
        return lbl

    def _add_plot(self, layout: QVBoxLayout, title: str,
                  height: int = 250) -> pg.PlotWidget:
        pw = pg.PlotWidget(title=title)
        pw.setMinimumHeight(height)
        pw.setMaximumHeight(height)
        pw.showGrid(x=False, y=True, alpha=0.3)
        self._add_widget(layout, pw)
        return pw

    def refresh(self):
        """Rescan all sidecars and compute all statistics."""
        self._clear_dynamic()

        if not self._dataset_path or not os.path.isdir(self._dataset_path):
            self._summary_label.setText("No dataset loaded.")
            return

        # --- Collect raw data ---
        image_files = sorted(
            f for f in os.listdir(self._dataset_path)
            if Path(f).suffix.lower() in SUPPORTED_EXTENSIONS
        )
        total_images = len(image_files)
        if total_images == 0:
            self._summary_label.setText("No images found in dataset.")
            return

        # Per-schema data collection
        all_data: dict[str, dict] = {}
        for schema in self._schemas:
            sn = schema.schema_name
            sd = {
                "tagged": 0, "no_target": 0, "annotated": 0, "empty": 0,
                "type_counts": {t.id: 0 for t in schema.annotation_types},
                "per_image_counts": [],  # annotations per image
                "box_areas": [], "box_aspects": [],
                "box_centers_x": [], "box_centers_y": [],
                "edge_touching": 0, "total_boxes": 0,
                "overlap_images": 0, "images_with_boxes": 0,
                "all_ious": [],
                "img_widths": [], "img_heights": [],
            }
            all_data[sn] = sd

            for img_file in image_files:
                img_path = os.path.join(self._dataset_path, img_file)
                ann = SidecarIO.load(img_path, sn)
                if not ann:
                    sd["per_image_counts"].append(0)
                    continue

                sd["tagged"] += 1
                if ann.flags.get("no_target", False):
                    sd["no_target"] += 1
                    sd["per_image_counts"].append(0)
                    continue
                elif ann.annotations:
                    sd["annotated"] += 1
                else:
                    sd["empty"] += 1

                sd["per_image_counts"].append(len(ann.annotations))

                for a in ann.annotations:
                    if a.type_id in sd["type_counts"]:
                        sd["type_counts"][a.type_id] += 1

                # Collect box geometry
                boxes = [a for a in ann.annotations
                         if schema.get_type(a.type_id).type == "box"]
                if boxes:
                    sd["images_with_boxes"] += 1
                    # Get image dims (estimate from box positions or use PIL)
                    try:
                        from PIL import Image as PILImage
                        with PILImage.open(img_path) as pimg:
                            iw, ih = pimg.size
                    except Exception:
                        iw, ih = 1, 1
                    sd["img_widths"].append(iw)
                    sd["img_heights"].append(ih)

                    for b in boxes:
                        area = b.w * b.h
                        sd["box_areas"].append(area)
                        sd["box_aspects"].append(b.w / b.h if b.h > 0 else 1.0)
                        # Normalized center position
                        if iw > 0 and ih > 0:
                            sd["box_centers_x"].append((b.x + b.w / 2) / iw)
                            sd["box_centers_y"].append((b.y + b.h / 2) / ih)
                        sd["total_boxes"] += 1
                        # Edge touching
                        if (b.x <= 1 or b.y <= 1 or
                                b.x + b.w >= iw - 1 or b.y + b.h >= ih - 1):
                            sd["edge_touching"] += 1

                    # Overlap (IoU between all pairs)
                    has_overlap = False
                    for i in range(len(boxes)):
                        for j in range(i + 1, len(boxes)):
                            iou_val = _iou(boxes[i], boxes[j])
                            if iou_val > 0:
                                sd["all_ious"].append(iou_val)
                                has_overlap = True
                    if has_overlap:
                        sd["overlap_images"] += 1

        self._summary_label.setText(
            f"Dataset: {self._dataset_path}   |   {total_images} images   |   "
            f"{len(self._schemas)} schema(s)"
        )

        # --- Populate tabs ---
        self._fill_overview(all_data, total_images)
        self._fill_geometry(all_data)
        self._fill_spatial(all_data)
        self._fill_quality(all_data, total_images)

    # =====================================================================
    # Tab 1: Overview
    # =====================================================================
    def _fill_overview(self, all_data: dict, total_images: int):
        lay = self._overview_layout

        for schema in self._schemas:
            sn = schema.schema_name
            sd = all_data[sn]

            self._add_label(lay, f"Schema: {sn}", bold=True)

            # Progress bar
            pb = QProgressBar()
            pb.setRange(0, max(total_images, 1))
            pb.setValue(sd["tagged"])
            pb.setFormat(f'{sd["tagged"]}/{total_images} tagged (%p%)')
            self._add_widget(lay, pb)

            self._add_label(lay,
                f'  Annotated: {sd["annotated"]}  |  '
                f'No-target: {sd["no_target"]}  |  '
                f'Empty: {sd["empty"]}  |  '
                f'Untagged: {total_images - sd["tagged"]}'
            )

            # Annotations per image stats
            counts = sd["per_image_counts"]
            tagged_counts = [c for c in counts if c > 0]
            if tagged_counts:
                avg = sum(tagged_counts) / len(tagged_counts)
                self._add_label(lay,
                    f"  Annotations/image (tagged only): "
                    f"avg={avg:.1f}, min={min(tagged_counts)}, "
                    f"max={max(tagged_counts)}, median={sorted(tagged_counts)[len(tagged_counts)//2]}"
                )

            # Type counts bar chart
            type_ids = [t.id for t in schema.annotation_types]
            type_labels = [t.label for t in schema.annotation_types]
            type_vals = [sd["type_counts"].get(tid, 0) for tid in type_ids]

            if any(v > 0 for v in type_vals):
                pw = self._add_plot(lay, f"Annotation Type Counts — {sn}", 220)
                x = np.arange(len(type_ids))
                colors = [QColor(t.color) for t in schema.annotation_types]
                bg = pg.BarGraphItem(x=x, height=type_vals, width=0.6,
                                     brushes=colors)
                pw.addItem(bg)
                ax = pw.getAxis("bottom")
                ax.setTicks([list(zip(x, type_labels))])
                pw.setLabel("left", "Count")

            self._add_label(lay, "")  # spacer

    # =====================================================================
    # Tab 2: Box Geometry
    # =====================================================================
    def _fill_geometry(self, all_data: dict):
        lay = self._geo_layout

        for schema in self._schemas:
            sn = schema.schema_name
            sd = all_data[sn]
            areas = sd["box_areas"]
            aspects = sd["box_aspects"]

            if not areas:
                self._add_label(lay, f"Schema '{sn}': No box annotations found.")
                continue

            self._add_label(lay, f"Schema: {sn}", bold=True)

            # --- Size Distribution ---
            areas_np = np.array(areas)
            small = int(np.sum(areas_np < SMALL_THRESHOLD))
            medium = int(np.sum((areas_np >= SMALL_THRESHOLD) & (areas_np < MEDIUM_THRESHOLD)))
            large = int(np.sum(areas_np >= MEDIUM_THRESHOLD))

            self._add_label(lay,
                f"  Box sizes — small (<{SMALL_THRESHOLD}px²): {small}  |  "
                f"medium: {medium}  |  large (>{MEDIUM_THRESHOLD}px²): {large}"
            )
            self._add_label(lay,
                f"  Area stats — avg={areas_np.mean():.0f}px², "
                f"median={np.median(areas_np):.0f}px², "
                f"std={areas_np.std():.0f}px²"
            )

            # Size histogram
            pw = self._add_plot(lay, f"Box Area Distribution — {sn}", 220)
            sqrt_areas = np.sqrt(areas_np)  # Show sqrt for better readability
            hist, bin_edges = np.histogram(sqrt_areas, bins=30)
            pw.plot(bin_edges, hist, stepMode="center",
                    fillLevel=0, fillOutline=True,
                    brush=pg.mkBrush(70, 130, 180, 120),
                    pen=pg.mkPen(70, 130, 180, width=2))
            pw.setLabel("bottom", "√Area (pixels)")
            pw.setLabel("left", "Count")

            # Size category pie-like bar
            pw2 = self._add_plot(lay, f"Size Categories — {sn}", 150)
            cats = ["Small", "Medium", "Large"]
            cat_vals = [small, medium, large]
            cat_colors = [QColor("#FF6B6B"), QColor("#FFD93D"), QColor("#6BCB77")]
            bg2 = pg.BarGraphItem(x=np.arange(3), height=cat_vals, width=0.6,
                                  brushes=cat_colors)
            pw2.addItem(bg2)
            pw2.getAxis("bottom").setTicks([list(zip(range(3), cats))])
            pw2.setLabel("left", "Count")

            # --- Aspect Ratio Distribution ---
            self._add_label(lay, "")
            aspects_np = np.array(aspects)
            self._add_label(lay,
                f"  Aspect ratios (w/h) — avg={aspects_np.mean():.2f}, "
                f"median={np.median(aspects_np):.2f}, "
                f"std={aspects_np.std():.2f}"
            )

            pw3 = self._add_plot(lay, f"Aspect Ratio Distribution — {sn}", 220)
            # Clip to reasonable range for display
            clipped = np.clip(aspects_np, 0.1, 10.0)
            hist_ar, bin_ar = np.histogram(clipped, bins=30)
            pw3.plot(bin_ar, hist_ar, stepMode="center",
                     fillLevel=0, fillOutline=True,
                     brush=pg.mkBrush(180, 100, 200, 120),
                     pen=pg.mkPen(180, 100, 200, width=2))
            pw3.setLabel("bottom", "Width / Height")
            pw3.setLabel("left", "Count")
            # Mark the square ratio line
            pw3.addLine(x=1.0, pen=pg.mkPen("r", width=1, style=Qt.DashLine))

            self._add_label(lay, "")

    # =====================================================================
    # Tab 3: Spatial Distribution
    # =====================================================================
    def _fill_spatial(self, all_data: dict):
        lay = self._spatial_layout

        for schema in self._schemas:
            sn = schema.schema_name
            sd = all_data[sn]
            cx = sd["box_centers_x"]
            cy = sd["box_centers_y"]

            if not cx:
                self._add_label(lay, f"Schema '{sn}': No box annotations found.")
                continue

            self._add_label(lay, f"Schema: {sn}", bold=True)

            # --- Heatmap of object center positions ---
            grid_size = 10
            heatmap = np.zeros((grid_size, grid_size))
            for x, y in zip(cx, cy):
                gx = min(int(x * grid_size), grid_size - 1)
                gy = min(int(y * grid_size), grid_size - 1)
                heatmap[gy, gx] += 1

            # Use pyqtgraph ImageView for heatmap
            pw = pg.PlotWidget(title=f"Object Center Heatmap — {sn}")
            pw.setMinimumHeight(300)
            pw.setMaximumHeight(300)
            pw.setAspectLocked(True)
            img_item = pg.ImageItem()
            # Transpose so x is horizontal
            img_item.setImage(heatmap.T, levels=(0, heatmap.max() or 1))
            # Apply colormap
            cmap = pg.colormap.get("CET-L9")  # warm colormap
            img_item.setColorMap(cmap)
            pw.addItem(img_item)
            pw.setLabel("bottom", "X position (normalized)")
            pw.setLabel("left", "Y position (normalized)")
            # Add colorbar (insert_in needs PlotItem, not PlotWidget)
            bar = pg.ColorBarItem(values=(0, heatmap.max() or 1), colorMap=cmap)
            bar.setImageItem(img_item, insert_in=pw.getPlotItem())
            self._add_widget(lay, pw)

            # Center bias metric
            cx_np, cy_np = np.array(cx), np.array(cy)
            center_dist = np.sqrt((cx_np - 0.5)**2 + (cy_np - 0.5)**2)
            avg_dist = center_dist.mean()
            # Perfect uniform distribution has avg dist ~0.38 from center
            bias_label = "center-heavy" if avg_dist < 0.30 else (
                "well-distributed" if avg_dist < 0.42 else "edge-heavy"
            )
            self._add_label(lay,
                f"  Average distance from image center: {avg_dist:.3f} "
                f"({bias_label})"
            )

            # --- Edge/Boundary touching ---
            total_b = sd["total_boxes"]
            edge = sd["edge_touching"]
            pct = (edge / total_b * 100) if total_b > 0 else 0
            self._add_label(lay,
                f"  Edge-touching boxes: {edge}/{total_b} ({pct:.1f}%) — "
                f"indicates truncated/partially visible objects"
            )

            # --- Overlap analysis ---
            overlap_imgs = sd["overlap_images"]
            imgs_with = sd["images_with_boxes"]
            overlap_pct = (overlap_imgs / imgs_with * 100) if imgs_with > 0 else 0
            self._add_label(lay,
                f"  Images with overlapping boxes: {overlap_imgs}/{imgs_with} "
                f"({overlap_pct:.1f}%)"
            )
            if sd["all_ious"]:
                ious = np.array(sd["all_ious"])
                self._add_label(lay,
                    f"  IoU of overlapping pairs — avg={ious.mean():.3f}, "
                    f"max={ious.max():.3f}"
                )

            self._add_label(lay, "")

    # =====================================================================
    # Tab 4: Quality Metrics
    # =====================================================================
    def _fill_quality(self, all_data: dict, total_images: int):
        lay = self._quality_layout

        self._add_label(lay, "Dataset Quality Assessment", bold=True)
        self._add_label(lay, "")

        for schema in self._schemas:
            sn = schema.schema_name
            sd = all_data[sn]

            self._add_label(lay, f"Schema: {sn}", bold=True)

            # --- Class balance ---
            type_ids = [t.id for t in schema.annotation_types]
            type_labels = [t.label for t in schema.annotation_types]
            counts = [sd["type_counts"].get(tid, 0) for tid in type_ids]
            nonzero_counts = [c for c in counts if c > 0]

            if nonzero_counts:
                shannon = _shannon_diversity(nonzero_counts)
                max_shannon = math.log(len(nonzero_counts)) if len(nonzero_counts) > 1 else 1.0
                evenness = shannon / max_shannon if max_shannon > 0 else 1.0
                gini = _gini_coefficient(counts)
                imbalance = max(counts) / min(nonzero_counts) if nonzero_counts else 0

                self._add_label(lay, "  Class Balance:")
                self._add_label(lay,
                    f"    Shannon Diversity Index: {shannon:.3f} "
                    f"(max possible: {max_shannon:.3f})"
                )
                self._add_label(lay,
                    f"    Evenness (Shannon/max): {evenness:.3f} "
                    f"{'— well balanced' if evenness > 0.8 else '— consider rebalancing' if evenness > 0.5 else '— highly imbalanced'}"
                )
                self._add_label(lay,
                    f"    Gini Coefficient: {gini:.3f} "
                    f"(0=perfect balance, 1=max imbalance)"
                )
                self._add_label(lay,
                    f"    Imbalance Ratio (max/min): {imbalance:.1f}x"
                )

                # Balance bar chart
                pw = self._add_plot(lay, f"Class Distribution & Balance — {sn}", 220)
                x = np.arange(len(type_ids))
                # Color bars: green if above median, orange if below, red if 0
                median_count = np.median(counts) if counts else 0
                colors = []
                for c in counts:
                    if c == 0:
                        colors.append(QColor("#FF4444"))
                    elif c < median_count * 0.5:
                        colors.append(QColor("#FF8C00"))
                    else:
                        colors.append(QColor("#4CAF50"))
                bg = pg.BarGraphItem(x=x, height=counts, width=0.6,
                                     brushes=colors)
                pw.addItem(bg)
                # Add median line
                pw.addLine(y=median_count,
                          pen=pg.mkPen("b", width=1, style=Qt.DashLine))
                pw.getAxis("bottom").setTicks([list(zip(x, type_labels))])
                pw.setLabel("left", "Count")

            # --- Completion quality ---
            self._add_label(lay, "")
            self._add_label(lay, "  Completion:")
            completion_pct = sd["tagged"] / total_images * 100 if total_images > 0 else 0
            self._add_label(lay,
                f"    Overall: {sd['tagged']}/{total_images} ({completion_pct:.1f}%)"
            )
            # Effective annotations (excluding no-target and empty)
            effective = sd["annotated"]
            effective_pct = effective / total_images * 100 if total_images > 0 else 0
            self._add_label(lay,
                f"    Effectively annotated: {effective}/{total_images} "
                f"({effective_pct:.1f}%)"
            )

            # --- Annotation density ---
            per_img = sd["per_image_counts"]
            tagged_counts = [c for c in per_img if c > 0]
            if tagged_counts:
                self._add_label(lay, "")
                self._add_label(lay, "  Annotation Density:")
                arr = np.array(tagged_counts)
                cv = arr.std() / arr.mean() if arr.mean() > 0 else 0
                self._add_label(lay,
                    f"    Coefficient of variation: {cv:.3f} "
                    f"{'— consistent' if cv < 0.5 else '— variable' if cv < 1.0 else '— highly variable'}"
                )

                # Annotations per image histogram
                pw2 = self._add_plot(lay, f"Annotations per Image — {sn}", 200)
                max_count = int(arr.max())
                bins = min(max_count + 1, 30)
                hist, bin_edges = np.histogram(arr, bins=bins)
                pw2.plot(bin_edges, hist, stepMode="center",
                         fillLevel=0, fillOutline=True,
                         brush=pg.mkBrush(100, 149, 237, 120),
                         pen=pg.mkPen(100, 149, 237, width=2))
                pw2.setLabel("bottom", "Annotations per Image")
                pw2.setLabel("left", "Number of Images")
                pw2.addLine(x=arr.mean(),
                           pen=pg.mkPen("r", width=2, style=Qt.DashLine))

            # --- Overall assessment ---
            self._add_label(lay, "")
            self._add_label(lay, "  Overall Assessment:", bold=True)
            issues = []
            if completion_pct < 50:
                issues.append(f"Low completion ({completion_pct:.0f}%)")
            if nonzero_counts and evenness < 0.5:
                issues.append(f"Severe class imbalance (evenness={evenness:.2f})")
            elif nonzero_counts and evenness < 0.8:
                issues.append(f"Moderate class imbalance (evenness={evenness:.2f})")
            if sd["total_boxes"] > 0:
                edge_pct = sd["edge_touching"] / sd["total_boxes"] * 100
                if edge_pct > 30:
                    issues.append(f"High edge-touching ratio ({edge_pct:.0f}%)")
            zeros = [tid for tid, c in zip(type_ids, counts) if c == 0]
            if zeros:
                issues.append(f"Missing types: {', '.join(zeros)}")

            if not issues:
                self._add_label(lay,
                    "    Dataset looks healthy for training."
                ).setStyleSheet("color: #4CAF50;")
            else:
                for issue in issues:
                    lbl = self._add_label(lay, f"    ⚠ {issue}")
                    lbl.setStyleSheet("color: #FF8C00;")

            self._add_label(lay, "")
