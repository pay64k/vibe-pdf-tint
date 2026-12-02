#!/usr/bin/env python3
import argparse
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import pymupdf
from PIL import Image, ImageTk
from tkinterdnd2 import DND_FILES, TkinterDnD


def cmyk_to_rgb(c, m, y, k):
    """Convert CMYK percentages (0-100) to RGB (0-255)."""
    r = 255 * (1 - c / 100) * (1 - k / 100)
    g = 255 * (1 - m / 100) * (1 - k / 100)
    b = 255 * (1 - y / 100) * (1 - k / 100)
    return (int(round(r)), int(round(g)), int(round(b)))


def tint_image(image, c, m, y, k, opacity):
    if opacity == 0:
        return image
    tint = Image.new("RGB", image.size, cmyk_to_rgb(c, m, y, k))
    return Image.blend(image, tint, opacity)


def tinted_pdf_filename(input_pdf, c, m, y, k, opacity):
    return (
        f"{Path(input_pdf).stem}_C{c}_M{m}_Y{y}_K{k}_"
        f"Opacity{opacity}pct.pdf"
    )


DEFAULT_PRESET_NAME = "Pokemon TCG tint 1"
DEFAULT_PRESET = {
    "Cyan": 19,
    "Magenta": 29,
    "Yellow": 53,
    "Black": 13,
    "Opacity": 19,
}


def add_slider_values_footer(page, c, m, y, k, opacity):
    text = (
        f"Cyan: {c:g}% | Magenta: {m:g}% | Yellow: {y:g}% | "
        f"Black: {k:g}% | Opacity: {opacity * 100:g}%"
    )
    margin = 5 * 72 / 25.4
    available_width = max(page.rect.width - 2 * margin, 1)
    font_size = min(
        8,
        available_width
        * 8
        / pymupdf.get_text_length(text, fontname="helv", fontsize=8),
    )
    bottom = page.rect.y1 - margin
    footer_rect = pymupdf.Rect(
        page.rect.x0 + margin,
        bottom - font_size * 1.75,
        page.rect.x1 - margin,
        bottom,
    )
    remaining_space = page.insert_textbox(
        footer_rect,
        text,
        fontname="helv",
        fontsize=font_size,
        color=(0, 0, 0),
        align=pymupdf.TEXT_ALIGN_CENTER,
        overlay=True,
    )
    if remaining_space < 0:
        raise ValueError("The page is too small to print the slider values.")


def apply_tint_to_pdf(
    input_pdf, output_pdf, c=0, m=0, y=0, k=0, opacity=0.25, print_values=True
):
    if not (0 <= c <= 100 and 0 <= m <= 100 and 0 <= y <= 100 and 0 <= k <= 100):
        raise ValueError("CMYK values must be between 0 and 100.")
    if not (0 <= opacity <= 1):
        raise ValueError("Opacity must be between 0 and 1.")

    src_doc = pymupdf.open(input_pdf)
    try:
        if opacity > 0:
            tint_rgb = cmyk_to_rgb(c, m, y, k)
            tint_color = tuple(channel / 255 for channel in tint_rgb)
            for page in src_doc:
                page_rect = page.mediabox
                margin = max(page_rect.width, page_rect.height)
                overlay_rect = pymupdf.Rect(
                    page_rect.x0 - margin,
                    page_rect.y0 - margin,
                    page_rect.x1 + margin,
                    page_rect.y1 + margin,
                )
                page.draw_rect(
                    overlay_rect,
                    color=None,
                    fill=tint_color,
                    fill_opacity=opacity,
                    overlay=True,
                )

        if print_values:
            for page in src_doc:
                add_slider_values_footer(page, c, m, y, k, opacity)

        src_doc.save(output_pdf, garbage=4, deflate=True)
    finally:
        src_doc.close()

    print(f"Tinted PDF saved to: {output_pdf}")


class TintApp:
    def __init__(self, root):
        self.root = root
        self.root.title("PDF CMYK Tint")
        self.root.minsize(900, 600)
        self.root.geometry("1100x760")
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        self.input_pdf = None
        self.preview_doc = None
        self.page_index = 0
        self.preview_photo = None
        self.preview_image_id = None
        self.preview_image_size = (0, 0)
        self.preview_image_origin = (0, 0)
        self.zoom_factor = 1.0
        self.zoom_var = tk.StringVar(value="100%")
        self.preview_resize_after = None
        self.saving = False
        self.save_results = queue.Queue()
        app_data = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        self.preset_file = app_data / "PDF CMYK Tint" / "presets.json"
        self.presets = self.load_presets()
        initial_preset = next(iter(self.presets))
        self.slider_vars = {
            name: tk.IntVar(value=value)
            for name, value in self.presets[initial_preset].items()
        }
        self.print_values_var = tk.BooleanVar(value=True)

        self.build_ui()
        self.register_drop_targets(self.root)
        self.refresh_preset_dropdown(initial_preset)
        self.root.after(100, self.check_save_result)

    def load_presets(self):
        if not self.preset_file.exists():
            presets = {DEFAULT_PRESET_NAME: DEFAULT_PRESET.copy()}
            try:
                self.write_presets(presets)
            except OSError as exc:
                messagebox.showerror(
                    "Could not save presets",
                    f"Presets could not be saved to {self.preset_file}:\n{exc}",
                    parent=self.root,
                )
            return presets

        try:
            with self.preset_file.open("r", encoding="utf-8") as preset_file:
                stored_presets = json.load(preset_file)
            if not isinstance(stored_presets, dict):
                raise ValueError("The preset file must contain an object.")
            presets = {}
            for name, values in stored_presets.items():
                if (
                    not isinstance(name, str)
                    or not name.strip()
                    or not isinstance(values, dict)
                    or set(values) != set(DEFAULT_PRESET)
                    or any(
                        type(values[key]) is not int or not 0 <= values[key] <= 100
                        for key in DEFAULT_PRESET
                    )
                ):
                    raise ValueError("The preset file contains an invalid preset.")
                presets[name] = values
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            messagebox.showerror(
                "Could not load presets",
                f"Presets could not be loaded from {self.preset_file}:\n{exc}",
                parent=self.root,
            )
            return {DEFAULT_PRESET_NAME: DEFAULT_PRESET.copy()}

        if not presets:
            presets = {DEFAULT_PRESET_NAME: DEFAULT_PRESET.copy()}
        elif DEFAULT_PRESET_NAME in presets:
            default_preset = presets.pop(DEFAULT_PRESET_NAME)
            presets = {DEFAULT_PRESET_NAME: default_preset, **presets}
        try:
            self.write_presets(presets)
        except OSError as exc:
            messagebox.showerror(
                "Could not save presets",
                f"Presets could not be saved to {self.preset_file}:\n{exc}",
                parent=self.root,
            )
        return presets

    def write_presets(self, presets):
        self.preset_file.parent.mkdir(parents=True, exist_ok=True)
        temporary_file = self.preset_file.with_suffix(".tmp")
        with temporary_file.open("w", encoding="utf-8") as preset_file:
            json.dump(presets, preset_file, indent=2)
            preset_file.write("\n")
        temporary_file.replace(self.preset_file)

    def build_ui(self):
        toolbar = ttk.Frame(self.root, padding=10)
        toolbar.pack(fill="x")
        self.open_button = ttk.Button(toolbar, text="Open PDF...", command=self.open_pdf)
        self.open_button.pack(side="left")
        self.page_label = ttk.Label(toolbar, text="No PDF open")
        self.page_label.pack(side="left", padx=12)
        self.previous_button = ttk.Button(
            toolbar, text="Previous", command=lambda: self.change_page(-1), state="disabled"
        )
        self.previous_button.pack(side="right")
        self.next_button = ttk.Button(
            toolbar, text="Next", command=lambda: self.change_page(1), state="disabled"
        )
        self.next_button.pack(side="right", padx=(0, 6))

        body = ttk.Frame(self.root, padding=(10, 0, 10, 10))
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)

        preview_frame = ttk.LabelFrame(body, text="Preview", padding=8)
        preview_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        preview_frame.rowconfigure(1, weight=1)
        preview_frame.columnconfigure(0, weight=1)

        zoom_controls = ttk.Frame(preview_frame)
        zoom_controls.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        ttk.Button(zoom_controls, text="−", width=3, command=lambda: self.zoom_by(1 / 1.25)).pack(
            side="left"
        )
        ttk.Button(zoom_controls, text="+", width=3, command=lambda: self.zoom_by(1.25)).pack(
            side="left", padx=(4, 0)
        )
        ttk.Button(zoom_controls, text="Reset view", command=self.reset_view).pack(
            side="left", padx=(8, 0)
        )
        ttk.Label(zoom_controls, textvariable=self.zoom_var).pack(side="left", padx=8)
        ttk.Label(
            zoom_controls, text="Wheel: scroll · Ctrl+wheel: zoom · Drag: pan"
        ).pack(side="right")

        self.preview_canvas = tk.Canvas(
            preview_frame, background="#505050", highlightthickness=0
        )
        self.preview_canvas.grid(row=1, column=0, sticky="nsew")
        self.preview_v_scrollbar = ttk.Scrollbar(
            preview_frame, orient="vertical", command=self.preview_canvas.yview
        )
        self.preview_v_scrollbar.grid(row=1, column=1, sticky="ns")
        self.preview_h_scrollbar = ttk.Scrollbar(
            preview_frame, orient="horizontal", command=self.preview_canvas.xview
        )
        self.preview_h_scrollbar.grid(row=2, column=0, sticky="ew")
        self.preview_canvas.configure(
            xscrollcommand=self.preview_h_scrollbar.set,
            yscrollcommand=self.preview_v_scrollbar.set,
        )
        self.preview_placeholder_id = self.preview_canvas.create_text(
            0, 0, text="Open a PDF to preview it", fill="white", anchor="center"
        )
        self.preview_canvas.bind("<Configure>", self.schedule_preview_resize)
        self.preview_canvas.bind("<MouseWheel>", self.on_preview_mousewheel)
        self.preview_canvas.bind("<Shift-MouseWheel>", self.on_preview_shift_mousewheel)
        self.preview_canvas.bind("<Button-4>", self.on_preview_mousewheel)
        self.preview_canvas.bind("<Button-5>", self.on_preview_mousewheel)
        self.preview_canvas.bind("<ButtonPress-1>", self.start_preview_pan)
        self.preview_canvas.bind("<B1-Motion>", self.pan_preview)
        self.preview_canvas.bind("<ButtonRelease-1>", self.stop_preview_pan)

        controls = ttk.LabelFrame(body, text="Tint", padding=12)
        controls.grid(row=0, column=1, sticky="ns")
        ttk.Label(controls, text="Preset").grid(row=0, column=0, sticky="w")
        self.preset_var = tk.StringVar()
        self.preset_dropdown = ttk.Combobox(
            controls, textvariable=self.preset_var, state="readonly", width=27
        )
        self.preset_dropdown.grid(row=1, column=0, sticky="ew")
        self.preset_dropdown.bind("<<ComboboxSelected>>", self.load_selected_preset)
        self.save_preset_button = ttk.Button(
            controls, text="Save preset...", command=self.save_preset
        )
        self.save_preset_button.grid(row=2, column=0, sticky="ew", pady=(4, 10))
        self.delete_preset_button = ttk.Button(
            controls, text="Delete preset", command=self.delete_preset
        )
        self.delete_preset_button.grid(row=3, column=0, sticky="ew", pady=(0, 10))
        self.reset_preset_button = ttk.Button(
            controls,
            text="Reset to preset defaults",
            command=self.reset_to_preset,
        )
        self.reset_preset_button.grid(row=4, column=0, sticky="ew", pady=(0, 4))
        self.reset_zero_button = ttk.Button(
            controls,
            text="Reset all values to zero",
            command=self.reset_all_values,
        )
        self.reset_zero_button.grid(row=5, column=0, sticky="ew", pady=(0, 10))

        self.slider_widgets = []
        self.slider_arrow_buttons = []
        for row, name in enumerate(("Cyan", "Magenta", "Yellow", "Black", "Opacity")):
            maximum = 100
            label = f"{name} (%)"
            ttk.Label(controls, text=label).grid(row=row * 2 + 6, column=0, sticky="w")
            slider_row = ttk.Frame(controls)
            slider_row.grid(row=row * 2 + 7, column=0, sticky="ew", pady=(0, 8))
            decrease_button = ttk.Button(
                slider_row,
                text="◀",
                width=3,
                command=lambda slider_name=name: self.adjust_slider(slider_name, -1),
            )
            decrease_button.pack(side="left")
            slider = tk.Scale(
                slider_row,
                from_=0,
                to=maximum,
                orient="horizontal",
                showvalue=True,
                variable=self.slider_vars[name],
                length=230,
                command=self.update_preview,
            )
            slider.pack(side="left", fill="x", expand=True)
            increase_button = ttk.Button(
                slider_row,
                text="▶",
                width=3,
                command=lambda slider_name=name: self.adjust_slider(slider_name, 1),
            )
            increase_button.pack(side="left")
            self.slider_widgets.append(slider)
            self.slider_arrow_buttons.extend((decrease_button, increase_button))

        self.print_values_checkbox = ttk.Checkbutton(
            controls,
            text="Print slider values at page bottom",
            variable=self.print_values_var,
        )
        self.print_values_checkbox.grid(row=16, column=0, sticky="w", pady=(6, 0))
        self.save_button = ttk.Button(
            controls, text="Save tinted PDF...", command=self.save_pdf, state="disabled"
        )
        self.save_button.grid(row=17, column=0, sticky="ew", pady=(6, 0))

        self.status_var = tk.StringVar(value="Choose a PDF to get started.")
        ttk.Label(self.root, textvariable=self.status_var, anchor="w", padding=(10, 4)).pack(
            fill="x"
        )

    def register_drop_targets(self, widget):
        widget.drop_target_register(DND_FILES)
        widget.dnd_bind("<<Drop>>", self.on_file_drop)
        for child in widget.winfo_children():
            self.register_drop_targets(child)

    def on_file_drop(self, event):
        paths = self.root.tk.splitlist(event.data)
        if len(paths) != 1:
            messagebox.showerror(
                "Could not open PDF",
                "Drop one PDF file at a time.",
                parent=self.root,
            )
            return "break"

        filename = Path(paths[0])
        if filename.suffix.lower() != ".pdf":
            messagebox.showerror(
                "Could not open PDF",
                "The dropped file must be a PDF.",
                parent=self.root,
            )
            return "break"
        self.open_pdf_file(filename)
        return "break"

    def refresh_preset_dropdown(self, selected_name):
        self.preset_dropdown.configure(values=tuple(self.presets))
        self.preset_var.set(selected_name)
        self.update_delete_preset_button()

    def update_delete_preset_button(self):
        state = "normal" if len(self.presets) > 1 and not self.saving else "disabled"
        self.delete_preset_button.configure(state=state)

    def load_selected_preset(self, _event=None):
        name = self.preset_var.get()
        preset = self.presets.get(name)
        if preset is None:
            return
        for slider_name, value in preset.items():
            self.slider_vars[slider_name].set(value)
        self.update_delete_preset_button()
        self.update_preview()

    def reset_to_preset(self):
        self.load_selected_preset()

    def reset_all_values(self):
        for variable in self.slider_vars.values():
            variable.set(0)
        self.update_preview()

    def save_preset(self):
        name = simpledialog.askstring(
            "Save preset",
            "Preset name:",
            initialvalue=self.preset_var.get(),
            parent=self.root,
        )
        if name is None:
            return
        name = name.strip()
        if not name:
            messagebox.showerror("Invalid preset name", "Enter a preset name.", parent=self.root)
            return
        if name in self.presets and not messagebox.askyesno(
            "Overwrite preset",
            f'A preset named "{name}" already exists. Replace it?',
            parent=self.root,
        ):
            return

        updated_presets = {
            **self.presets,
            name: {
                slider_name: variable.get()
                for slider_name, variable in self.slider_vars.items()
            },
        }
        try:
            self.write_presets(updated_presets)
        except OSError as exc:
            messagebox.showerror(
                "Could not save preset",
                f"The preset could not be saved to {self.preset_file}:\n{exc}",
                parent=self.root,
            )
            return
        self.presets = updated_presets
        self.refresh_preset_dropdown(name)

    def delete_preset(self):
        name = self.preset_var.get()
        if name not in self.presets:
            return
        if len(self.presets) <= 1:
            messagebox.showinfo(
                "Cannot delete preset",
                "At least one preset must remain.",
                parent=self.root,
            )
            return
        if not messagebox.askyesno(
            "Delete preset",
            f'Delete the preset "{name}"?',
            parent=self.root,
        ):
            return

        updated_presets = {
            preset_name: preset
            for preset_name, preset in self.presets.items()
            if preset_name != name
        }
        try:
            self.write_presets(updated_presets)
        except OSError as exc:
            messagebox.showerror(
                "Could not delete preset",
                f'The preset could not be deleted from {self.preset_file}:\n{exc}',
                parent=self.root,
            )
            return
        self.presets = updated_presets
        self.refresh_preset_dropdown(next(iter(self.presets)))
        self.load_selected_preset()

    def adjust_slider(self, name, amount):
        variable = self.slider_vars[name]
        variable.set(min(max(variable.get() + amount, 0), 100))
        self.update_preview()

    def open_pdf(self):
        filename = filedialog.askopenfilename(
            title="Open PDF",
            filetypes=(("PDF files", "*.pdf"), ("All files", "*.*")),
        )
        if not filename:
            return

        self.open_pdf_file(filename)

    def open_pdf_file(self, filename):
        try:
            new_doc = pymupdf.open(filename)
            if new_doc.needs_pass:
                new_doc.close()
                raise ValueError("Password-protected PDFs are not supported.")
            if new_doc.page_count == 0:
                new_doc.close()
                raise ValueError("The selected PDF has no pages.")
        except Exception as exc:
            messagebox.showerror("Could not open PDF", str(exc), parent=self.root)
            return

        if self.preview_doc is not None:
            self.preview_doc.close()
        self.preview_doc = new_doc
        self.input_pdf = Path(filename)
        self.page_index = 0
        self.reset_view(update_preview=False)
        self.save_button.configure(state="normal")
        self.update_page_controls()
        self.status_var.set(f"Opened {self.input_pdf.name}")
        self.update_preview()

    def update_page_controls(self):
        page_count = self.preview_doc.page_count if self.preview_doc else 0
        if not page_count:
            self.page_label.configure(text="No PDF open")
            self.previous_button.configure(state="disabled")
            self.next_button.configure(state="disabled")
            return

        self.page_label.configure(text=f"Page {self.page_index + 1} of {page_count}")
        self.previous_button.configure(
            state="normal" if self.page_index > 0 else "disabled"
        )
        self.next_button.configure(
            state="normal" if self.page_index + 1 < page_count else "disabled"
        )

    def change_page(self, amount):
        self.page_index += amount
        self.update_page_controls()
        self.update_preview()

    def schedule_preview_resize(self, _event=None):
        if self.preview_resize_after is not None:
            self.root.after_cancel(self.preview_resize_after)
        self.preview_resize_after = self.root.after(150, self.update_preview)

    def update_preview(self, _value=None):
        self.preview_resize_after = None
        if self.preview_doc is None:
            self.preview_canvas.coords(
                self.preview_placeholder_id,
                self.preview_canvas.winfo_width() / 2,
                self.preview_canvas.winfo_height() / 2,
            )
            return

        try:
            page = self.preview_doc[self.page_index]
            viewport_width = max(self.preview_canvas.winfo_width(), 1)
            viewport_height = max(self.preview_canvas.winfo_height(), 1)
            fit_scale = min(
                viewport_width / page.rect.width,
                viewport_height / page.rect.height,
            )
            scale = fit_scale * self.zoom_factor
            pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
            image = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            image = tint_image(
                image,
                self.slider_vars["Cyan"].get(),
                self.slider_vars["Magenta"].get(),
                self.slider_vars["Yellow"].get(),
                self.slider_vars["Black"].get(),
                self.slider_vars["Opacity"].get() / 100,
            )
            self.preview_photo = ImageTk.PhotoImage(image)
            self.preview_image_size = image.size
            image_width, image_height = image.size
            scroll_width = max(image_width, viewport_width)
            scroll_height = max(image_height, viewport_height)
            x = max((viewport_width - image_width) // 2, 0)
            y = max((viewport_height - image_height) // 2, 0)
            self.preview_image_origin = (x, y)

            self.preview_canvas.configure(scrollregion=(0, 0, scroll_width, scroll_height))
            self.preview_canvas.coords(self.preview_placeholder_id, -10000, -10000)
            if self.preview_image_id is None:
                self.preview_image_id = self.preview_canvas.create_image(
                    x, y, image=self.preview_photo, anchor="nw", tags="preview-image"
                )
            else:
                self.preview_canvas.coords(self.preview_image_id, x, y)
                self.preview_canvas.itemconfigure(
                    self.preview_image_id, image=self.preview_photo
                )
            self.zoom_var.set(f"{self.zoom_factor:.0%}")
        except Exception as exc:
            self.status_var.set(f"Could not render preview: {exc}")

    def zoom_by(self, multiplier, anchor=None):
        if self.preview_doc is None:
            return

        old_width, old_height = self.preview_image_size
        if anchor is not None and old_width and old_height:
            anchor_x, anchor_y = anchor
            image_x = self.preview_canvas.canvasx(anchor_x) - self.preview_image_origin[0]
            image_y = self.preview_canvas.canvasy(anchor_y) - self.preview_image_origin[1]
            image_fraction = (
                min(max(image_x / old_width, 0), 1),
                min(max(image_y / old_height, 0), 1),
            )
        else:
            anchor = None
            image_fraction = (0.5, 0.5)

        self.zoom_factor = min(max(self.zoom_factor * multiplier, 0.1), 5.0)
        self.update_preview()
        if anchor is not None:
            self.root.after_idle(
                lambda: self.restore_zoom_anchor(anchor, image_fraction)
            )

    def restore_zoom_anchor(self, anchor, image_fraction):
        self.root.update_idletasks()
        width, height = self.preview_image_size
        target_x = self.preview_image_origin[0] + image_fraction[0] * width
        target_y = self.preview_image_origin[1] + image_fraction[1] * height
        scroll_width = max(
            width, self.preview_canvas.winfo_width()
        )
        scroll_height = max(
            height, self.preview_canvas.winfo_height()
        )
        x_offset = max(target_x - anchor[0], 0)
        y_offset = max(target_y - anchor[1], 0)
        self.preview_canvas.xview_moveto(x_offset / scroll_width)
        self.preview_canvas.yview_moveto(y_offset / scroll_height)

    def reset_view(self, update_preview=True):
        self.zoom_factor = 1.0
        self.zoom_var.set("100%")
        self.preview_canvas.xview_moveto(0)
        self.preview_canvas.yview_moveto(0)
        if update_preview and self.preview_doc is not None:
            self.update_preview()

    def on_preview_mousewheel(self, event):
        if event.state & 0x0004:
            direction = 1.25 if event.delta > 0 or getattr(event, "num", None) == 4 else 1 / 1.25
            self.zoom_by(direction, anchor=(event.x, event.y))
        elif getattr(event, "num", None) in (4, 5):
            self.preview_canvas.yview_scroll(-1 if event.num == 4 else 1, "units")
        elif event.delta:
            units = max(1, abs(event.delta) // 120 * 3)
            self.preview_canvas.yview_scroll(
                -units if event.delta > 0 else units, "units"
            )
        return "break"

    def on_preview_shift_mousewheel(self, event):
        if event.delta:
            units = max(1, abs(event.delta) // 120 * 3)
            self.preview_canvas.xview_scroll(
                -units if event.delta > 0 else units, "units"
            )
        return "break"

    def start_preview_pan(self, event):
        self.preview_canvas.scan_mark(event.x, event.y)
        self.preview_canvas.configure(cursor="fleur")

    def pan_preview(self, event):
        self.preview_canvas.scan_dragto(event.x, event.y, gain=1)

    def stop_preview_pan(self, _event=None):
        self.preview_canvas.configure(cursor="")

    def save_pdf(self):
        if self.input_pdf is None or self.saving:
            return

        output = filedialog.asksaveasfilename(
            title="Save tinted PDF",
            initialdir=str(self.input_pdf.parent),
            initialfile=tinted_pdf_filename(
                self.input_pdf,
                self.slider_vars["Cyan"].get(),
                self.slider_vars["Magenta"].get(),
                self.slider_vars["Yellow"].get(),
                self.slider_vars["Black"].get(),
                self.slider_vars["Opacity"].get(),
            ),
            defaultextension=".pdf",
            filetypes=(("PDF files", "*.pdf"),),
        )
        if not output:
            return

        output_path = Path(output)
        if output_path.resolve() == self.input_pdf.resolve():
            messagebox.showerror(
                "Choose a new file",
                "The output file must be different from the source PDF.",
                parent=self.root,
            )
            return

        settings = {
            "c": self.slider_vars["Cyan"].get(),
            "m": self.slider_vars["Magenta"].get(),
            "y": self.slider_vars["Yellow"].get(),
            "k": self.slider_vars["Black"].get(),
        }
        settings["opacity"] = self.slider_vars["Opacity"].get() / 100
        settings["print_values"] = self.print_values_var.get()
        self.saving = True
        self.set_controls_enabled(False)
        self.status_var.set("Saving PDF...")
        threading.Thread(
            target=self.save_in_background,
            args=(self.input_pdf, output_path, settings),
            daemon=True,
        ).start()

    def save_in_background(self, input_path, output_path, settings):
        try:
            apply_tint_to_pdf(input_path, output_path, **settings)
        except Exception as exc:
            self.save_results.put((False, str(exc)))
        else:
            self.save_results.put((True, str(output_path)))

    def check_save_result(self):
        try:
            succeeded, result = self.save_results.get_nowait()
        except queue.Empty:
            self.root.after(100, self.check_save_result)
            return

        self.root.after(100, self.check_save_result)
        self.saving = False
        self.set_controls_enabled(True)
        if succeeded:
            self.status_var.set(f"Saved {Path(result).name}")
            self.show_saved_dialog(Path(result))
        else:
            self.status_var.set("Could not save PDF.")
            messagebox.showerror("Could not save PDF", result, parent=self.root)

    def show_saved_dialog(self, output_path):
        dialog = tk.Toplevel(self.root)
        dialog.title("PDF saved")
        dialog.transient(self.root)
        dialog.resizable(False, False)

        ttk.Label(
            dialog,
            text=f"Tinted PDF saved to:\n{output_path}",
            padding=(16, 16, 16, 8),
            wraplength=480,
        ).pack(fill="x")
        buttons = ttk.Frame(dialog, padding=(12, 4, 12, 12))
        buttons.pack(fill="x")
        ttk.Button(buttons, text="Close", command=dialog.destroy).pack(side="right")
        ttk.Button(
            buttons,
            text="Open file",
            command=lambda: self.open_saved_file(output_path, dialog),
        ).pack(side="right", padx=(0, 8))

        dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
        dialog.grab_set()
        dialog.focus_set()

    def open_saved_file(self, output_path, dialog):
        try:
            if sys.platform == "win32":
                os.startfile(output_path)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(output_path)])
            else:
                subprocess.Popen(["xdg-open", str(output_path)])
        except OSError as exc:
            messagebox.showerror(
                "Could not open file", str(exc), parent=dialog
            )
            return
        dialog.destroy()

    def set_controls_enabled(self, enabled):
        self.open_button.configure(state="normal" if enabled else "disabled")
        self.preset_dropdown.configure(state="readonly" if enabled else "disabled")
        self.save_preset_button.configure(state="normal" if enabled else "disabled")
        self.update_delete_preset_button()
        self.reset_preset_button.configure(state="normal" if enabled else "disabled")
        self.reset_zero_button.configure(state="normal" if enabled else "disabled")
        self.print_values_checkbox.configure(state="normal" if enabled else "disabled")
        self.save_button.configure(
            state="normal" if enabled and self.input_pdf else "disabled"
        )
        for slider in self.slider_widgets:
            slider.configure(state="normal" if enabled else "disabled")
        for button in self.slider_arrow_buttons:
            button.configure(state="normal" if enabled else "disabled")
        self.update_page_controls()
        if not enabled:
            self.previous_button.configure(state="disabled")
            self.next_button.configure(state="disabled")

    def close(self):
        if self.saving:
            messagebox.showwarning(
                "Save in progress",
                "Wait for the PDF to finish saving before closing.",
                parent=self.root,
            )
            return
        if self.preview_doc is not None:
            self.preview_doc.close()
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Run without arguments to open the PDF tint window, or provide input_pdf "
            "and output_pdf for command-line use."
        )
    )
    parser.add_argument("input_pdf", nargs="?", help="Path to the source PDF")
    parser.add_argument("output_pdf", nargs="?", help="Path to the output PDF")
    parser.add_argument("--c", type=float, default=0, help="Cyan percentage (0-100)")
    parser.add_argument("--m", type=float, default=0, help="Magenta percentage (0-100)")
    parser.add_argument("--y", type=float, default=0, help="Yellow percentage (0-100)")
    parser.add_argument("--k", type=float, default=0, help="Black percentage (0-100)")
    parser.add_argument(
        "--opacity",
        type=float,
        default=0.25,
        help="Tint strength from 0.0 (none) to 1.0 (full overlay)",
    )
    parser.add_argument(
        "--no-slider-values",
        action="store_false",
        dest="print_values",
        help="Do not print slider values at the bottom of each page",
    )
    parser.set_defaults(print_values=True)
    args = parser.parse_args()
    if args.input_pdf is None and args.output_pdf is None:
        root = TkinterDnD.Tk()
        TintApp(root)
        root.mainloop()
        return
    if args.input_pdf is None or args.output_pdf is None:
        parser.error("input_pdf and output_pdf must be provided together.")

    apply_tint_to_pdf(
        args.input_pdf,
        args.output_pdf,
        c=args.c,
        m=args.m,
        y=args.y,
        k=args.k,
        opacity=args.opacity,
        print_values=args.print_values,
    )


if __name__ == "__main__":
    main()