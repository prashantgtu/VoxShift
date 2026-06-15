"""
VoxShift Video — Main Application Window
=========================================
Workflow:
  1. Add one or more video files to the queue (browse or drag-and-drop)
  2. Pick a voice preset (9 options)
  3. Fine-tune pitch, reverb, volume
  4. Click "Process Queue" — every video is processed one after another
  5. Progress bar + per-file status -> output files saved alongside originals
  6. One-click to open the output folder

Supports: MP4, MOV, AVI, MKV, WebM -- any format ffmpeg handles.
Hindi-friendly: works great with Hindi (and any other language) speech,
and the interface itself shows English + Hindi labels.
"""

from __future__ import annotations

import os
import re
import threading
import tkinter as tk
import tempfile
from pathlib import Path
from tkinter import filedialog
from typing import Optional

import customtkinter as ctk

from .presets import ALL_PRESETS, get_preset, VoicePreset
from .settings import settings
from .processor import VideoProcessor, make_preview
from .ffmpeg_helper import (
    get_video_info, extract_thumbnail, check_ffmpeg, open_in_file_manager,
)


# ---------------------------------------------------------------------------
# Palette
# ---------------------------------------------------------------------------
BG       = "#0F0F14"
PANEL    = "#16161E"
CARD     = "#1E1E28"
CARD_ON  = "#26263A"
ACCENT   = "#7C4DFF"
ACCENT2  = "#5C35CC"
OK       = "#4CAF50"
WARN     = "#FFC107"
ERR      = "#F44336"
TXT      = "#E8E8F0"
DIM      = "#7878A0"
BORDER   = "#2C2C40"

F_HEAD   = ("Segoe UI", 20, "bold")
F_TITLE  = ("Segoe UI", 13, "bold")
F_BODY   = ("Segoe UI", 12)
F_SMALL  = ("Segoe UI", 10)
F_MONO   = ("Consolas", 11)

# Devanagari-friendly fonts (fall back to system default if unavailable)
F_HINDI       = ("Nirmala UI", 11)
F_HINDI_SMALL = ("Nirmala UI", 9)

# Output-folder dropdown labels (bilingual)
OUT_SAME   = "Same folder as video  /  same as input"
OUT_CHOOSE = "Choose folder...  /  custom folder"

# Per-item queue status -> icon
STATUS_ICON = {
    "pending":    "...",
    "processing": ">>>",
    "done":       "OK",
    "error":      "ERR",
}


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

class VoxShiftVideoApp(ctk.CTk):

    def __init__(self):
        super().__init__()

        self.title("VoxShift Video - Voice Changer for Creators")
        self.geometry("1040x780")
        self.minsize(900, 700)
        self.configure(fg_color=BG)

        # Queue of {"path","name","status","output","error_msg","info","thumb"}
        self._queue: list[dict] = []
        self._selected_idx: Optional[int] = None

        self._processor       = VideoProcessor()
        self._processing      = False
        self._batch_cancelled = False
        self._last_output: Optional[str] = None

        # Active preset
        self._active_preset_id: str = settings.get("active_preset", "deep_male")
        self._preset_btns: dict     = {}

        self._build_ui()
        self._try_enable_dnd()

        # Deferred ffmpeg check
        self.after(600, self._check_ffmpeg)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ======================================================================
    # UI Construction
    # ======================================================================

    def _build_ui(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=0)   # header
        self.grid_rowconfigure(1, weight=1)   # body (expands)
        self.grid_rowconfigure(2, weight=0)   # footer

        # -- Header ----------------------------------------------------
        hdr = ctk.CTkFrame(self, fg_color=PANEL, height=54, corner_radius=0)
        hdr.grid(row=0, column=0, sticky="ew")
        hdr.grid_propagate(False)

        ctk.CTkLabel(
            hdr, text="VoxShift Video",
            font=F_HEAD, text_color=ACCENT, anchor="w",
        ).pack(side="left", padx=16, pady=10)

        ctk.CTkLabel(
            hdr, text="Voice Changer for Instagram & YouTube  -  great for Hindi too",
            font=F_SMALL, text_color=DIM,
        ).pack(side="left", padx=(0, 24))

        ctk.CTkButton(
            hdr, text="?  How it works", width=160, height=30,
            fg_color=CARD, hover_color=CARD_ON, text_color=DIM, font=F_SMALL,
            command=self._show_help,
        ).pack(side="right", padx=12, pady=10)

        # -- Body (left + right) ----------------------------------------
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=10, pady=(8, 0))
        body.columnconfigure(0, weight=3, minsize=300)
        body.columnconfigure(1, weight=5)
        body.rowconfigure(0, weight=1)

        left  = ctk.CTkFrame(body, fg_color=PANEL, corner_radius=10)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))

        right = ctk.CTkFrame(body, fg_color=PANEL, corner_radius=10)
        right.grid(row=0, column=1, sticky="nsew")

        self._build_left(left)
        self._build_right(right)

        # -- Footer / status bar -----------------------------------------
        footer = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=0)
        footer.grid(row=2, column=0, sticky="ew")
        self._build_footer(footer)

    # ------------------------------------------------------------------
    # LEFT - video queue + selected file info
    # ------------------------------------------------------------------

    def _build_left(self, parent):
        PAD = 12

        # -- Section title ------------------------------------------------
        title = ctk.CTkFrame(parent, fg_color="transparent")
        title.pack(fill="x", padx=PAD, pady=(14, 2))
        ctk.CTkLabel(title, text="Video Queue", font=F_TITLE,
                      text_color=TXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(
            title,
            text="Add several videos - they process one after another",
            font=F_HINDI_SMALL, text_color=DIM, anchor="w",
        ).pack(anchor="w")
        ctk.CTkFrame(parent, height=1, fg_color=BORDER).pack(fill="x", padx=PAD, pady=(6, 8))

        # -- Add videos button --------------------------------------------
        self._add_btn = ctk.CTkButton(
            parent,
            text="+  Add Videos",
            font=F_BODY, fg_color=ACCENT, hover_color=ACCENT2,
            height=36,
            command=self._add_videos,
        )
        self._add_btn.pack(fill="x", padx=PAD, pady=(0, 8))

        # -- Queue list -----------------------------------------------------
        self._queue_frame = ctk.CTkScrollableFrame(
            parent, fg_color=CARD, corner_radius=10, height=150,
            label_text="",
        )
        self._queue_frame.pack(fill="x", padx=PAD, pady=(0, 8))
        self._refresh_queue_ui()

        ctk.CTkFrame(parent, height=1, fg_color=BORDER).pack(fill="x", padx=PAD, pady=(2, 8))

        # -- Selected-video preview / info -------------------------------
        sel_title = ctk.CTkFrame(parent, fg_color="transparent")
        sel_title.pack(fill="x", padx=PAD, pady=(0, 4))
        ctk.CTkLabel(sel_title, text="Selected Video", font=F_TITLE,
                      text_color=TXT, anchor="w").pack(anchor="w")

        self._thumb_frame = ctk.CTkFrame(
            parent, fg_color=CARD, corner_radius=12,
            border_width=2, border_color=BORDER, height=120,
        )
        self._thumb_frame.pack(fill="x", padx=PAD, pady=(2, 8))
        self._thumb_frame.pack_propagate(False)

        self._thumb_lbl = ctk.CTkLabel(self._thumb_frame, text="", image=None)
        self._thumb_lbl.pack(expand=True, fill="both")

        self._thumb_text = ctk.CTkLabel(
            self._thumb_frame,
            text="No video selected",
            font=F_SMALL, text_color=DIM, justify="center",
        )
        self._thumb_text.place(relx=0.5, rely=0.5, anchor="center")

        # -- File info panel ------------------------------------------------
        self._info_frame = ctk.CTkFrame(parent, fg_color="transparent")
        self._info_frame.pack(fill="x", padx=PAD)

        self._info_labels: dict[str, ctk.CTkLabel] = {}
        rows = [
            ("file",  "File",        "-"),
            ("res",   "Resolution",  "-"),
            ("dur",   "Duration",    "-"),
            ("size",  "Size",        "-"),
            ("audio", "Audio",       "-"),
        ]
        for key, label, val in rows:
            row = ctk.CTkFrame(self._info_frame, fg_color="transparent")
            row.pack(fill="x", pady=1)
            ctk.CTkLabel(row, text=label, font=F_SMALL, text_color=DIM,
                         width=110, anchor="w").pack(side="left")
            lbl = ctk.CTkLabel(row, text=val, font=F_SMALL, text_color=TXT, anchor="w")
            lbl.pack(side="left")
            self._info_labels[key] = lbl

        # -- Output folder ---------------------------------------------
        ctk.CTkFrame(parent, height=1, fg_color=BORDER).pack(fill="x", padx=PAD, pady=(10, 8))

        ctk.CTkLabel(parent, text="Save Output To",
                     font=F_SMALL, text_color=DIM, anchor="w",
                     ).pack(fill="x", padx=PAD)

        self._out_var = tk.StringVar(value=OUT_SAME)
        self._out_menu = ctk.CTkOptionMenu(
            parent, variable=self._out_var,
            values=[OUT_SAME, OUT_CHOOSE],
            fg_color=CARD, button_color=ACCENT2, button_hover_color=ACCENT,
            command=self._on_output_folder_change,
        )
        self._out_menu.pack(fill="x", padx=PAD, pady=(2, 14))

    # ------------------------------------------------------------------
    # RIGHT - presets + fine tuning
    # ------------------------------------------------------------------

    def _build_right(self, parent):
        PAD = 14

        ctk.CTkLabel(
            parent, text="Voice Preset", font=F_TITLE,
            text_color=TXT, anchor="w",
        ).pack(fill="x", padx=PAD, pady=(14, 2))
        ctk.CTkLabel(
            parent,
            text="Choose a voice style - works great with Hindi speech too",
            font=F_SMALL, text_color=DIM, anchor="w",
        ).pack(fill="x", padx=PAD, pady=(0, 4))
        ctk.CTkFrame(parent, height=1, fg_color=BORDER).pack(fill="x", padx=PAD, pady=(0, 8))

        # 4 columns of preset cards (3 rows for 9 presets)
        grid = ctk.CTkFrame(parent, fg_color="transparent")
        grid.pack(fill="x", padx=PAD, pady=(0, 8))
        for c in range(4):
            grid.columnconfigure(c, weight=1, uniform="col")

        for idx, preset in enumerate(ALL_PRESETS):
            r, c = divmod(idx, 4)
            btn  = self._make_preset_card(grid, preset)
            btn.grid(row=r, column=c, padx=3, pady=3, sticky="nsew")
            grid.rowconfigure(r, weight=1)

        # -- Fine tuning ---------------------------------------------------
        ctk.CTkFrame(parent, height=1, fg_color=BORDER).pack(fill="x", padx=PAD, pady=(0, 10))

        ctk.CTkLabel(parent, text="Fine Tuning", font=F_TITLE,
                     text_color=TXT, anchor="w",
                     ).pack(fill="x", padx=PAD, pady=(0, 6))

        # Extra pitch slider
        self._pitch_var = tk.IntVar(value=settings.get("extra_pitch", 0))
        self._add_slider(
            parent, PAD,
            label="Extra Pitch",
            variable=self._pitch_var,
            from_=-12, to=12, steps=24,
            fmt=lambda v: f"{int(v):+d} st",
            tooltip="Additional semitone shift on top of the preset",
        )

        # Reverb mix slider
        self._reverb_var = tk.DoubleVar(value=max(0.0, settings.get("reverb_mix", 0.15)))
        self._add_slider(
            parent, PAD,
            label="Reverb Mix",
            variable=self._reverb_var,
            from_=0.0, to=0.6, steps=60,
            fmt=lambda v: f"{int(v*100)}%",
            tooltip="How much reverb / room sound to add",
        )

        # Output volume slider
        self._vol_var = tk.DoubleVar(value=settings.get("output_volume_db", 0.0))
        self._add_slider(
            parent, PAD,
            label="Output Volume",
            variable=self._vol_var,
            from_=-12.0, to=+12.0, steps=24,
            fmt=lambda v: f"{v:+.0f} dB",
            tooltip="Boost or reduce the final volume",
        )

        # Reset fine tuning
        ctk.CTkButton(
            parent, text="Reset to Defaults",
            fg_color=CARD, hover_color=CARD_ON, text_color=DIM,
            height=28, font=F_SMALL,
            command=self._reset_tuning,
        ).pack(padx=PAD, pady=(4, 14), anchor="e")

    def _make_preset_card(self, parent, preset: VoicePreset) -> ctk.CTkButton:
        label_text = f"{preset.icon}\n{preset.name}"
        if preset.name_hi:
            label_text += f"\n{preset.name_hi}"
        btn = ctk.CTkButton(
            parent,
            text=label_text,
            font=("Segoe UI", 10, "bold"),
            fg_color=CARD,
            hover_color=CARD_ON,
            corner_radius=8,
            border_width=2,
            border_color=BORDER,
            text_color=TXT,
            height=80,
            command=lambda p=preset: self._select_preset(p.id),
        )
        self._preset_btns[preset.id] = btn
        if preset.id == self._active_preset_id:
            btn.configure(fg_color=CARD_ON, border_color=preset.color)
        return btn

    def _add_slider(self, parent, pad, label, variable, from_, to,
                    steps, fmt, tooltip=""):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=pad, pady=(0, 6))

        ctk.CTkLabel(row, text=label, font=F_SMALL, text_color=DIM,
                     width=110, anchor="w", justify="left").pack(side="left")

        val_lbl = ctk.CTkLabel(row, text=fmt(variable.get()),
                               font=F_MONO, text_color=ACCENT, width=60)
        val_lbl.pack(side="right")

        def _update(v):
            val_lbl.configure(text=fmt(float(v)))

        slider = ctk.CTkSlider(
            row, variable=variable,
            from_=from_, to=to,
            number_of_steps=steps,
            button_color=ACCENT, button_hover_color=ACCENT2,
            command=_update,
        )
        slider.pack(side="left", fill="x", expand=True, padx=8)

    # ------------------------------------------------------------------
    # FOOTER
    # ------------------------------------------------------------------

    def _build_footer(self, footer):
        # Top row: Preview + Process buttons
        btn_row = ctk.CTkFrame(footer, fg_color="transparent")
        btn_row.pack(fill="x", padx=14, pady=(10, 4))

        self._preview_btn = ctk.CTkButton(
            btn_row,
            text="Preview (5s)",
            font=F_BODY, width=160, height=42,
            fg_color=CARD, hover_color=CARD_ON,
            text_color=TXT,
            command=self._run_preview,
        )
        self._preview_btn.pack(side="left", padx=(0, 10))

        self._process_btn = ctk.CTkButton(
            btn_row,
            text="Process Queue",
            font=ctk.CTkFont(size=13, weight="bold"),
            width=240, height=42,
            fg_color=ACCENT, hover_color=ACCENT2,
            command=self._run_process,
        )
        self._process_btn.pack(side="left")

        self._cancel_btn = ctk.CTkButton(
            btn_row,
            text="Cancel",
            font=F_BODY, width=110, height=42,
            fg_color="#444", hover_color="#555",
            command=self._cancel_processing,
            state="disabled",
        )
        self._cancel_btn.pack(side="left", padx=(8, 0))

        # Output path label
        self._output_lbl = ctk.CTkLabel(
            btn_row, text="", font=F_SMALL, text_color=DIM,
        )
        self._output_lbl.pack(side="left", padx=16)

        self._open_folder_btn = ctk.CTkButton(
            btn_row, text="Open Folder",
            font=F_SMALL, width=130, height=30,
            fg_color=CARD, hover_color=CARD_ON, text_color=DIM,
            command=self._open_output_folder,
            state="disabled",
        )
        self._open_folder_btn.pack(side="right", padx=(0, 0))

        # Progress bar + status
        self._progress_var = tk.DoubleVar(value=0.0)
        self._progress_bar = ctk.CTkProgressBar(
            footer, variable=self._progress_var,
            progress_color=ACCENT,
            height=8, corner_radius=4,
        )
        self._progress_bar.pack(fill="x", padx=14, pady=(0, 4))
        self._progress_bar.set(0)

        self._status_lbl = ctk.CTkLabel(
            footer, text="Add videos to get started",
            font=F_SMALL, text_color=DIM, anchor="w",
        )
        self._status_lbl.pack(fill="x", padx=14)

    # ======================================================================
    # Preset selection
    # ======================================================================

    def _select_preset(self, preset_id: str):
        self._active_preset_id = preset_id
        preset = get_preset(preset_id)

        # Update pitch slider to preset's natural default
        if preset.default_pitch_offset != 0:
            self._pitch_var.set(0)   # extra pitch on top is 0 (preset handles it)

        for pid, btn in self._preset_btns.items():
            if pid == preset_id:
                btn.configure(fg_color=CARD_ON, border_color=preset.color)
            else:
                btn.configure(fg_color=CARD, border_color=BORDER)

        settings.set("active_preset", preset_id)
        self._set_status(f"Preset: {preset.icon} {preset.name}")

    # ======================================================================
    # Queue management
    # ======================================================================

    def _add_videos(self):
        last = settings.get("last_folder", "")
        paths = filedialog.askopenfilenames(
            title="Select Video Files",
            initialdir=last or os.path.expanduser("~"),
            filetypes=[
                ("Video Files", "*.mp4 *.mov *.avi *.mkv *.webm *.flv *.wmv *.m4v"),
                ("All Files",   "*.*"),
            ],
        )
        for p in paths:
            self._queue_add(p)

    def _queue_add(self, path: str):
        path = path.strip().strip("{}")   # tkinterdnd2 wraps paths in {}
        if not os.path.isfile(path):
            self._set_status(f"File not found: {path}", error=True)
            return
        if any(item["path"] == path for item in self._queue):
            return  # already in queue

        item = {
            "path": path,
            "name": Path(path).name,
            "status": "pending",
            "output": None,
            "error_msg": None,
            "info": None,
            "thumb": None,
        }
        self._queue.append(item)
        settings.set("last_folder", str(Path(path).parent))

        idx = len(self._queue) - 1
        self._refresh_queue_ui()

        if self._selected_idx is None:
            self._select_queue_item(idx)

        threading.Thread(target=self._load_info_async, args=(idx,), daemon=True).start()
        self._set_status(f"Added {item['name']}")

    def _remove_queue_item(self, idx: int):
        if self._processing:
            return
        if idx < 0 or idx >= len(self._queue):
            return

        del self._queue[idx]

        if not self._queue:
            self._selected_idx = None
            self._clear_info_panel()
        elif self._selected_idx == idx:
            self._select_queue_item(min(idx, len(self._queue) - 1))
        elif self._selected_idx is not None and self._selected_idx > idx:
            self._selected_idx -= 1

        self._refresh_queue_ui()

    def _select_queue_item(self, idx: int):
        if idx < 0 or idx >= len(self._queue):
            return
        self._selected_idx = idx
        self._refresh_queue_ui()

        item = self._queue[idx]
        if item["info"] is not None:
            self._update_info_ui(idx)
        else:
            self._clear_info_panel(loading=True)
            self._info_labels["file"].configure(
                text=item["name"][:28] + ("..." if len(item["name"]) > 28 else "")
            )

    def _refresh_queue_ui(self):
        for child in self._queue_frame.winfo_children():
            child.destroy()

        if not self._queue:
            ctk.CTkLabel(
                self._queue_frame,
                text="No videos yet -- click \"Add Videos\" above",
                font=F_SMALL, text_color=DIM, justify="center",
            ).pack(pady=28)
            return

        for idx, item in enumerate(self._queue):
            is_sel = (idx == self._selected_idx)
            row = ctk.CTkFrame(
                self._queue_frame,
                fg_color=CARD_ON if is_sel else "transparent",
                corner_radius=8, border_width=1,
                border_color=ACCENT if is_sel else BORDER,
            )
            row.pack(fill="x", pady=2, padx=2)

            icon = STATUS_ICON.get(item["status"], "...")
            icon_lbl = ctk.CTkLabel(row, text=icon, font=F_SMALL, width=32, text_color=ACCENT)
            icon_lbl.pack(side="left", padx=(6, 2), pady=6)

            text_frame = ctk.CTkFrame(row, fg_color="transparent")
            text_frame.pack(side="left", fill="x", expand=True, pady=4)

            name = item["name"]
            name_lbl = ctk.CTkLabel(
                text_frame,
                text=name[:34] + ("..." if len(name) > 34 else ""),
                font=F_SMALL, text_color=TXT, anchor="w",
            )
            name_lbl.pack(fill="x")

            if item["status"] == "error" and item["error_msg"]:
                sub = f"Error: {item['error_msg'][:50]}"
            elif item["info"] is not None:
                sub = item["info"].duration_str
            else:
                sub = "Loading..."

            sub_lbl = ctk.CTkLabel(
                text_frame, text=sub, font=("Segoe UI", 9),
                text_color=ERR if item["status"] == "error" else DIM, anchor="w",
            )
            sub_lbl.pack(fill="x")

            remove_btn = ctk.CTkButton(
                row, text="x", width=24, height=24, font=F_SMALL,
                fg_color="transparent", hover_color=ERR, text_color=DIM,
                command=lambda i=idx: self._remove_queue_item(i),
            )
            remove_btn.pack(side="right", padx=4)

            for w in (row, icon_lbl, text_frame, name_lbl, sub_lbl):
                w.bind("<Button-1>", lambda e, i=idx: self._select_queue_item(i))

    # ======================================================================
    # File info loading
    # ======================================================================

    def _load_info_async(self, idx: int):
        item = self._queue[idx]
        info = get_video_info(item["path"])

        thumb_path = tempfile.mktemp(suffix=".jpg")
        ok = extract_thumbnail(item["path"], thumb_path, time_s=0.5, max_size=260)

        item["info"]  = info
        item["thumb"] = thumb_path if ok else None

        self.after(0, lambda: self._on_info_loaded(idx))

    def _on_info_loaded(self, idx: int):
        if idx >= len(self._queue):
            return  # item removed while loading

        item = self._queue[idx]
        self._refresh_queue_ui()

        if idx == self._selected_idx:
            self._update_info_ui(idx)

        if not item["info"].has_audio:
            self._set_status(
                f"Warning: {item['name']} has no audio track",
                error=True,
            )

    def _update_info_ui(self, idx: int):
        item = self._queue[idx]
        info = item["info"]
        name = item["name"]

        self._info_labels["file"].configure(text=name[:28] + ("..." if len(name) > 28 else ""))
        self._info_labels["res"].configure(text=info.resolution_str or "-")
        self._info_labels["dur"].configure(text=info.duration_str or "-")
        self._info_labels["size"].configure(text=f"{info.size_mb:.1f} MB")
        self._info_labels["audio"].configure(
            text=f"{info.audio_sample_rate} Hz . {info.audio_channels}ch"
            if info.has_audio else "No audio track",
            text_color=ERR if not info.has_audio else TXT,
        )

        # Thumbnail
        thumb = item.get("thumb")
        if thumb and os.path.exists(thumb):
            try:
                from PIL import Image
                from customtkinter import CTkImage
                img = Image.open(thumb)
                w, h = img.size
                max_w, max_h = 240, 110
                scale = min(max_w / w, max_h / h)
                nw, nh = int(w * scale), int(h * scale)
                img = img.resize((nw, nh), Image.LANCZOS)
                ctk_img = CTkImage(light_image=img, dark_image=img, size=(nw, nh))
                self._thumb_lbl.configure(image=ctk_img, text="")
                self._thumb_text.place_forget()
            except Exception:
                pass
        else:
            self._thumb_lbl.configure(image=None)
            self._thumb_text.configure(text="(no thumbnail)")
            self._thumb_text.place(relx=0.5, rely=0.5, anchor="center")

    def _clear_info_panel(self, loading: bool = False):
        for lbl in self._info_labels.values():
            lbl.configure(text="-", text_color=TXT)
        self._thumb_lbl.configure(image=None, text="")
        if loading:
            self._thumb_text.configure(text="Loading...")
        else:
            self._thumb_text.configure(text="No video selected")
        self._thumb_text.place(relx=0.5, rely=0.5, anchor="center")

    # ======================================================================
    # Preview
    # ======================================================================

    def _run_preview(self):
        if self._selected_idx is None or not self._queue:
            self._set_status("Select a video from the queue first", error=True)
            return
        if self._processing:
            return

        item   = self._queue[self._selected_idx]
        preset = get_preset(self._active_preset_id)
        self._set_status(f"Generating preview... ({item['name']})")
        self._preview_btn.configure(state="disabled", text="Generating...")

        def _worker():
            audio = make_preview(
                item["path"], preset,
                preview_seconds=5.0,
                extra_pitch=self._pitch_var.get(),
                reverb_mix=self._reverb_var.get() if self._reverb_var.get() > 0 else -1.0,
                output_volume_db=self._vol_var.get(),
            )
            self.after(0, lambda: self._play_preview(audio, item["path"]))

        threading.Thread(target=_worker, daemon=True).start()

    def _play_preview(self, audio, video_path: str):
        self._preview_btn.configure(state="normal", text="Preview (5s)")
        if audio is None:
            self._set_status("Preview failed -- check ffmpeg is installed", error=True)
            return

        try:
            import sounddevice as sd
            info = get_video_info(video_path)
            sr = info.audio_sample_rate or 44100
            # audio shape: (channels, samples) -> sounddevice wants (samples, channels)
            sd.play(audio.T, samplerate=sr)
            self._set_status("Playing preview (5 seconds)...")
        except ImportError:
            self._set_status("sounddevice not installed -- cannot play preview", error=True)
        except Exception as exc:
            self._set_status(f"Playback error: {exc}", error=True)

    # ======================================================================
    # Process queue (batch)
    # ======================================================================

    def _run_process(self):
        if self._processing:
            return

        pending_indices = [
            i for i, it in enumerate(self._queue) if it["status"] in ("pending", "error")
        ]
        if not pending_indices:
            self._set_status(
                "Add at least one video to the queue first",
                error=True,
            )
            return

        preset      = get_preset(self._active_preset_id)
        extra_pitch = self._pitch_var.get()
        reverb_mix  = self._reverb_var.get() if self._reverb_var.get() > 0 else -1.0
        out_vol     = self._vol_var.get()

        self._processing      = True
        self._batch_cancelled = False
        self._process_btn.configure(state="disabled", text="Processing...")
        self._preview_btn.configure(state="disabled")
        self._add_btn.configure(state="disabled")
        self._cancel_btn.configure(state="normal")
        self._progress_bar.set(0)

        total = len(pending_indices)

        def _worker():
            for n, idx in enumerate(pending_indices):
                if self._batch_cancelled:
                    break

                item = self._queue[idx]
                output_path = self._build_output_path(item["path"], preset)

                item["status"] = "processing"
                self.after(0, self._refresh_queue_ui)
                self.after(0, lambda nm=item["name"]: self._set_status(
                    f"[{n+1}/{total}] Processing {nm}..."
                ))

                holder: dict = {}
                self._processor.process(
                    video_path=item["path"],
                    preset=preset,
                    output_path=output_path,
                    extra_pitch=extra_pitch,
                    reverb_mix=reverb_mix,
                    output_volume_db=out_vol,
                    on_progress=lambda frac, msg, n=n, total=total: self.after(
                        0, lambda f=frac, m=msg: self._on_progress(f, m, n, total)
                    ),
                    on_done=lambda r, holder=holder: holder.__setitem__("r", r),
                )

                r = holder.get("r")
                if r and r.success:
                    item["status"] = "done"
                    item["output"] = r.output_path
                else:
                    item["status"]    = "error"
                    item["error_msg"] = r.error if r else "Unknown error"

                self.after(0, self._refresh_queue_ui)

            self.after(0, self._on_queue_done)

        threading.Thread(target=_worker, daemon=True).start()

    def _build_output_path(self, video_path: str, preset: VoicePreset) -> str:
        src    = Path(video_path)
        stem   = src.stem
        suffix = f"_{preset.id}" if settings.get("suffix_preset_name", True) else "_voxshift"

        out_folder_setting = self._out_var.get()
        if out_folder_setting == OUT_SAME:
            folder = src.parent
        else:
            folder = Path(settings.get("output_folder", str(src.parent)))

        # Always output as MP4 (compatible with Instagram + YouTube)
        out_path = folder / f"{stem}{suffix}.mp4"

        # If output == input, add a number
        if str(out_path) == str(src):
            out_path = folder / f"{stem}{suffix}_1.mp4"

        return str(out_path)

    def _on_progress(self, frac: float, msg: str, n: int, total: int):
        overall = (n + max(0.0, min(1.0, frac))) / total
        self._progress_bar.set(overall)
        self._set_status(f"[{n+1}/{total}] {msg}")

    def _on_queue_done(self):
        self._processing = False
        self._process_btn.configure(state="normal", text="Process Queue")
        self._preview_btn.configure(state="normal")
        self._add_btn.configure(state="normal")
        self._cancel_btn.configure(state="disabled")

        done   = sum(1 for it in self._queue if it["status"] == "done")
        failed = sum(1 for it in self._queue if it["status"] == "error")

        if self._batch_cancelled:
            self._progress_bar.set(0)
            self._set_status("Cancelled", error=True)
        elif failed == 0:
            self._progress_bar.set(1.0)
            self._set_status(f"All done -- {done} video(s) processed", ok=True)
        else:
            self._set_status(
                f"Finished -- {done} succeeded, {failed} failed",
                error=True,
            )

        last_done = next((it for it in reversed(self._queue) if it["status"] == "done"), None)
        if last_done:
            self._last_output = last_done["output"]
            fname = Path(last_done["output"]).name
            self._output_lbl.configure(text=f"-> {fname}", text_color=OK)
            self._open_folder_btn.configure(state="normal")

    def _cancel_processing(self):
        self._batch_cancelled = True
        self._processor.cancel()
        self._cancel_btn.configure(state="disabled")
        self._set_status("Cancelling...")

    # ======================================================================
    # Output folder
    # ======================================================================

    def _on_output_folder_change(self, choice: str):
        if choice == OUT_CHOOSE:
            folder = filedialog.askdirectory(title="Choose Output Folder")
            if folder:
                settings.set("output_folder", folder)
                vals = list(self._out_menu.cget("values"))
                vals[-1] = folder
                self._out_menu.configure(values=vals)
                self._out_var.set(folder)
            else:
                self._out_var.set(OUT_SAME)

    def _open_output_folder(self):
        if self._last_output and os.path.exists(self._last_output):
            if not open_in_file_manager(self._last_output):
                self._set_status("Could not open folder", error=True)

    # ======================================================================
    # DnD support
    # ======================================================================

    def _try_enable_dnd(self):
        try:
            for widget in (self._queue_frame, self._thumb_frame):
                widget.drop_target_register("DND_Files")    # type: ignore
                widget.dnd_bind("<<Drop>>", self._on_drop)   # type: ignore
        except Exception:
            # tkinterdnd2 not installed -- browse-only mode
            pass

    def _on_drop(self, event):
        for path in self._parse_dnd_paths(event.data):
            self._queue_add(path)

    @staticmethod
    def _parse_dnd_paths(data: str) -> list[str]:
        """Split a tkinterdnd2 drop payload into individual file paths."""
        return [p.strip("{}") for p in re.findall(r"\{[^}]*\}|\S+", data)]

    # ======================================================================
    # Helpers
    # ======================================================================

    def _reset_tuning(self):
        self._pitch_var.set(0)
        self._reverb_var.set(0.0)
        self._vol_var.set(0.0)

    def _set_status(self, msg: str, error: bool = False, ok: bool = False):
        color = ERR if error else (OK if ok else DIM)
        self._status_lbl.configure(text=msg, text_color=color)

    def _check_ffmpeg(self):
        ok, info = check_ffmpeg()
        if ok:
            self._set_status("Ready -- ffmpeg found. Add a video to start.")
        else:
            self._set_status(
                "ffmpeg not found -- run install.bat / install.sh first",
                error=True,
            )

    def _show_help(self):
        win = ctk.CTkToplevel(self)
        win.title("How it works")
        win.geometry("600x560")
        win.lift()
        win.focus_force()

        tb = ctk.CTkTextbox(win, width=560, height=500, font=F_BODY, wrap="word")
        tb.pack(padx=20, pady=20, fill="both", expand=True)
        tb.insert("end", HELP_TEXT)
        tb.configure(state="disabled")

    def _on_close(self):
        settings.set("active_preset",    self._active_preset_id)
        settings.set("extra_pitch",      self._pitch_var.get())
        settings.set("reverb_mix",       self._reverb_var.get())
        settings.set("output_volume_db", self._vol_var.get())
        settings.set("window_geometry",  self.geometry())
        settings.save()
        self.destroy()


# ---------------------------------------------------------------------------
# Help text (English + Hindi side by side)
# ---------------------------------------------------------------------------

HELP_TEXT = """HOW TO USE VoxShift Video
==========================================
यह कैसे काम करता है (Hindi guide)

1) RECORD your video as usual
   अपना वीडियो हमेशा की तरह रिकॉर्ड करें
   - Phone camera, screen recording, OBS -- anything works
   - किसी भी भाषा में बोलें, हिंदी या कोई अन्य भाषा भी ठीक है

2) ADD videos to the queue
   सूची में वीडियो जोड़ें
   - Click "Add Videos" and select one or more files
   - Or drag-and-drop several files at once
   - "Add Videos" पर क्लिक करें या फाइलें खींचकर छोड़ें
   - एक साथ कई वीडियो जोड़े जा सकते हैं

3) CHOOSE a voice preset
   आवाज़ चुनें
   - Deep Male (भारी आवाज़)      -- lower, authoritative
   - Soft Male (नरम आवाज़)       -- warm narrator
   - Female (महिला आवाज़)        -- higher pitched
   - Robot (रोबोट आवाज़)         -- sci-fi mechanical
   - Anime / Kawaii (एनिमे)      -- cute, high-pitched
   - Radio / Phone (रेडियो/फोन)  -- retro telephone effect
   - Villain / Dark (खलनायक)     -- deep, dramatic
   - News Anchor (न्यूज़ एंकर)    -- crisp broadcast style
   - Whisper / ASMR (कोमल आवाज़)  -- soft, intimate

4) FINE TUNE (optional)
   ट्यूनिंग (वैकल्पिक)
   - Extra Pitch    -- shift the voice further up or down
   - Reverb Mix     -- add room echo / गूंज जोड़ें
   - Output Volume  -- make the final audio louder/quieter

5) PROCESS THE QUEUE
   सूची प्रोसेस करें
   - Click "Process Queue" -- every video in the list is
     processed one after another
   - Cancel any time with "Cancel"
   - हर वीडियो एक के बाद एक प्रोसेस होगा, नीचे progress
     bar में स्थिति दिखाई देगी

6) UPLOAD
   अपलोड करें
   - Output .mp4 files are saved next to your originals
     (or your chosen folder), ready for Instagram Reels,
     YouTube videos and YouTube Shorts
   - तैयार वीडियो उसी फोल्डर में सेव होंगी जहाँ मूल वीडियो है
     (या आपके द्वारा चुने गए फोल्डर में)

TIP
   Click "Preview (5s)" to hear how the selected video's
   voice will sound before processing the whole queue.
   पूरी सूची प्रोसेस करने से पहले "Preview" पर क्लिक करके
   सुन लें कि आवाज़ कैसी लगेगी।
"""
