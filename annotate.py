#!/usr/bin/env python3
"""
Microscopy annotation tool — napari-based label editor.

Usage:
    python annotate.py person1                   # annotate your images
    python annotate.py person1 --start 5         # start from image #5
    python annotate.py person1 --examples        # view reference examples (read-only)
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

import napari
import numpy as np
import tifffile
from magicgui import magicgui
from qtpy.QtWidgets import QLabel, QVBoxLayout, QWidget

SCRIPT_DIR = Path(__file__).parent


@dataclass(frozen=True)
class Frame:
    image_id: str
    gfp: Path
    td: Path
    nuclei_seed: Path   # pre-computed Cellpose mask (may not exist)
    nuclei: Path
    nucleoli: Path
    cytoplasm: Path
    artifacts: Path
    read_only: bool = False


def build_frame(person_dir: Path, image_id: str) -> Frame:
    img_dir = person_dir / "images" / image_id
    lbl_dir = person_dir / "labels" / image_id
    lbl_dir.mkdir(parents=True, exist_ok=True)
    return Frame(
        image_id=image_id,
        gfp=img_dir / "GFP.tif",
        td=img_dir / "TD.tif",
        nuclei_seed=person_dir / "seeds" / f"{image_id}__nuclei.tif",
        nuclei=lbl_dir / "nuclei.tif",
        nucleoli=lbl_dir / "nucleoli.tif",
        cytoplasm=lbl_dir / "cytoplasm.tif",
        artifacts=lbl_dir / "artifacts.tif",
        read_only=False,
    )


def build_example_frame(person_dir: Path, image_id: str) -> Frame:
    ex_dir = person_dir / "examples" / image_id
    lbl_dir = ex_dir / "labels"
    return Frame(
        image_id=f"[ПРИМЕР] {image_id}",
        gfp=ex_dir / "GFP.tif",
        td=ex_dir / "TD.tif",
        nuclei_seed=Path("/dev/null"),
        nuclei=lbl_dir / "nuclei.tif",
        nucleoli=lbl_dir / "nucleoli.tif",
        cytoplasm=lbl_dir / "cytoplasm.tif",
        artifacts=lbl_dir / "artifacts.tif",
        read_only=True,
    )


def read_image(path: Path) -> np.ndarray:
    return tifffile.imread(path)


def read_labels(path: Path, shape: tuple[int, int]) -> np.ndarray:
    if path.exists():
        return tifffile.imread(path).astype(np.uint16)
    return np.zeros(shape, dtype=np.uint16)


class AnnotationSession:
    def __init__(self, viewer: napari.Viewer, frames: list[Frame], start: int) -> None:
        self.viewer = viewer
        self.frames = frames
        self.index = start
        self.current: Frame | None = None

        # ── UI ──────────────────────────────────────────────────────────
        self.status_label = QLabel("")
        self.status_label.setStyleSheet("font-weight: bold; font-size: 13px;")

        self.hint_label = QLabel("")
        self.hint_label.setWordWrap(True)
        self.hint_label.setStyleSheet("color: #888; font-size: 11px;")

        self.help_label = QLabel(
            "<b>Клавиши:</b><br>"
            "Cmd/Ctrl+S — сохранить<br>"
            "→ / ← — след/пред (+ автосохранение)<br><br>"
            "<b>Кисть:</b><br>"
            "P — кисть  |  E — стереть<br>"
            "[ / ] — размер кисти<br>"
            "Alt+клик — выбрать ID<br>"
            "F — залить область<br><br>"
            "<b>Контраст изображения:</b><br>"
            "Выдели слой GFP/TD → тяни ползунки<br>"
            "снизу панели слоёв (мин/макс)"
        )
        self.help_label.setWordWrap(True)
        self.help_label.setStyleSheet("font-size: 11px;")

        @magicgui(auto_call=False,
                  save={"text": "💾 Сохранить"},
                  prev={"text": "← Пред"},
                  next_={"text": "След →"})
        def controls(save=False, prev=False, next_=False):  # type: ignore[no-redef]
            if save:
                self.save_current()
            elif prev:
                self.step(-1)
            elif next_:
                self.step(1)

        self.controls = controls

        container = QWidget()
        layout = QVBoxLayout()
        layout.addWidget(self.status_label)
        layout.addWidget(self.hint_label)
        layout.addWidget(self.controls.native)
        layout.addSpacing(12)
        layout.addWidget(self.help_label)
        container.setLayout(layout)
        viewer.window.add_dock_widget(container, area="right", name="Annotator")

        viewer.bind_key("Ctrl-S", lambda _: self.save_current(), overwrite=True)
        viewer.bind_key("Meta-S", lambda _: self.save_current(), overwrite=True)
        viewer.bind_key("Ctrl-Right", lambda _: self.step(1), overwrite=True)
        viewer.bind_key("Meta-Right", lambda _: self.step(1), overwrite=True)
        viewer.bind_key("Ctrl-Left", lambda _: self.step(-1), overwrite=True)
        viewer.bind_key("Meta-Left", lambda _: self.step(-1), overwrite=True)

        self.load_current()

    # ── helpers ─────────────────────────────────────────────────────────
    def _set_status(self, extra: str = "") -> None:
        f = self.frames[self.index]
        done = f.nuclei.exists()
        mark = "✓" if done else "○"
        total_done = sum(1 for fr in self.frames if fr.nuclei.exists())
        self.status_label.setText(
            f"{mark} {self.index + 1}/{len(self.frames)}: {f.image_id}  {extra}\n"
            f"Готово: {total_done}/{len(self.frames)}"
        )
        if f.read_only:
            self.hint_label.setText("👁 Только просмотр — это размеченный пример")
        else:
            self.hint_label.setText("")

    def _clear_layers(self) -> None:
        for layer in list(self.viewer.layers):
            self.viewer.layers.remove(layer)

    def load_current(self) -> None:
        frame = self.frames[self.index]
        self.current = frame
        self._clear_layers()

        gfp = read_image(frame.gfp)
        td  = read_image(frame.td)
        shape = gfp.shape[:2]

        # Nuclei: saved label > cellpose seed > empty
        nuclei = read_labels(frame.nuclei, shape)
        if nuclei.max() == 0 and frame.nuclei_seed.exists():
            nuclei = tifffile.imread(frame.nuclei_seed).astype(np.uint16)

        nucleoli  = read_labels(frame.nucleoli,  shape)
        cytoplasm = read_labels(frame.cytoplasm, shape)
        artifacts = read_labels(frame.artifacts, shape)

        v = self.viewer
        v.add_image(gfp, name="GFP", colormap="gray",   blending="additive")
        v.add_image(td,  name="TD",  colormap="yellow",  blending="additive", opacity=0.35)
        v.add_labels(nuclei,   name="nuclei",    opacity=0.30)
        v.add_labels(nucleoli, name="nucleoli",  opacity=0.60)
        v.add_labels(cytoplasm, name="cytoplasm", opacity=0.40)
        v.add_labels(artifacts, name="artifacts", opacity=0.45)

        v.layers["GFP"].contrast_limits = np.percentile(gfp, [1, 99.8]).tolist()
        v.layers["TD"].contrast_limits  = np.percentile(td,  [1, 99.8]).tolist()

        # Read-only: lock all label layers
        editable = not frame.read_only
        for name in ("nuclei", "nucleoli", "cytoplasm", "artifacts"):
            v.layers[name].editable = editable

        v.layers.selection.active = v.layers["nucleoli"]
        self._set_status()

    def _save_layer(self, name: str, path: Path) -> None:
        data = self.viewer.layers[name].data.astype(np.uint16)
        tifffile.imwrite(path, data, photometric="minisblack")

    def save_current(self) -> None:
        if self.current is None or self.current.read_only:
            return
        self._save_layer("nuclei",    self.current.nuclei)
        self._save_layer("nucleoli",  self.current.nucleoli)
        self._save_layer("cytoplasm", self.current.cytoplasm)
        self._save_layer("artifacts", self.current.artifacts)
        self._set_status("(сохранено)")

    def step(self, delta: int) -> None:
        new = self.index + delta
        if new < 0 or new >= len(self.frames):
            self._set_status("(конец списка)")
            return
        self.save_current()
        self.index = new
        self.load_current()


# ── main ────────────────────────────────────────────────────────────────────
def main() -> int:
    parser = argparse.ArgumentParser(description="Microscopy annotation tool")
    parser.add_argument("person", choices=["person1", "person2"])
    parser.add_argument("--start",    type=int, default=1,
                        help="1-based index (default: 1)")
    parser.add_argument("--examples", action="store_true",
                        help="Open reference examples in read-only mode")
    args = parser.parse_args()

    person_dir = SCRIPT_DIR / args.person

    if args.examples:
        ex_root = person_dir / "examples"
        if not ex_root.exists():
            print("ERROR: examples/ folder not found", file=sys.stderr)
            return 1
        example_ids = sorted(d.name for d in ex_root.iterdir() if d.is_dir())
        frames = [build_example_frame(person_dir, eid) for eid in example_ids]
        title = f"Примеры разметки — {args.person} (только просмотр)"
    else:
        ids_path = person_dir / "ids.txt"
        if not ids_path.exists():
            print(f"ERROR: {ids_path} not found", file=sys.stderr)
            return 1
        ids = [l.strip() for l in ids_path.read_text().splitlines() if l.strip()]
        frames = [build_frame(person_dir, i) for i in ids]
        title = f"Annotator — {args.person}"

    if not frames:
        print("ERROR: no images found", file=sys.stderr)
        return 1

    start = max(0, min(len(frames) - 1, args.start - 1))
    viewer = napari.Viewer(title=title)
    AnnotationSession(viewer, frames, start)
    napari.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
