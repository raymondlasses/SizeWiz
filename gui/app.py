import os
import sys
import threading
import time
from pathlib import Path
from typing import List, Optional
import customtkinter as ctk
from tkinter import filedialog

try:
    from tkinterdnd2 import TkinterDnD, DND_FILES
    HAS_TKDND = True
except ImportError:
    HAS_TKDND = False
    DND_FILES = None

from core.config import load_config, save_config
from core.resizer import (
    process_image,
    SUPPORTED_EXTENSIONS,
    AIResizerEngine,
    LanczosResizerEngine,
)
from core.upscayl import (
    detect_local_upscayl,
    ensure_upscayl_runtime,
    UpscaylDownloadError,
)
from core.version import VERSION
from core.updater import (
    ReleaseInfo,
    check_for_updates,
    download_release_asset,
    launch_installer
)
from gui.window_utils import apply_titlebar_styling
from gui.widgets import ScrubbableNumberEntry, DimensionLabel

ctk.set_appearance_mode("system")
ctk.set_default_color_theme("blue")

WINDOW_WIDTH = 340
WINDOW_HEIGHT = 320


def get_icon_path() -> Optional[Path]:
    """Finds icon.ico whether running from source, onedir, or onefile bundle."""
    candidates = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "assets" / "icon.ico")
        candidates.append(Path(meipass) / "icon.ico")
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).parent
        candidates.append(exe_dir / "assets" / "icon.ico")
        candidates.append(exe_dir / "icon.ico")
    root_dir = Path(__file__).resolve().parent.parent
    candidates.append(root_dir / "assets" / "icon.ico")
    candidates.append(root_dir / "icon.ico")

    for c in candidates:
        if c.is_file():
            return c
    return None


class SizeWizApp(ctk.CTk, TkinterDnD.DnDWrapper if HAS_TKDND else object):
    def __init__(self, initial_files: Optional[List[str]] = None):
        super().__init__()

        # Apply application icon
        icon_path = get_icon_path()
        if icon_path:
            try:
                self.iconbitmap(str(icon_path))
            except Exception:
                pass

        # Initialize TkinterDnD OLE subsystem
        self.has_dnd = False
        if HAS_TKDND:
            try:
                self.TkdndVersion = TkinterDnD._require(self)
                self.has_dnd = True
            except Exception:
                self.has_dnd = False

        self.files: List[Path] = []
        if initial_files:
            self._filter_and_add_files(initial_files)

        self.config = load_config()
        self.update_info: Optional[ReleaseInfo] = None
        self.update_var = ctk.BooleanVar(value=True)

        # Run background update check if enabled
        if self.config.get("check_for_updates", True):
            threading.Thread(target=self._check_for_updates_bg, daemon=True).start()

        # Window Setup - identical fixed size for both drop and resize screens
        self.title("")  # Clean title bar without text
        self.geometry(f"{WINDOW_WIDTH}x{WINDOW_HEIGHT}")
        self.resizable(False, False)
        self._center_window(WINDOW_WIDTH, WINDOW_HEIGHT)

        # Title bar blending
        self.after(50, self._apply_dwm)

        # Root container
        self.container = ctk.CTkFrame(self, fg_color="transparent")
        self.container.pack(fill="both", expand=True, padx=20, pady=(10, 12))

        # Enable native OLE drag and drop
        if self.has_dnd:
            try:
                self.drop_target_register(DND_FILES)
                self.dnd_bind("<<DropEnter>>", self._on_dnd_enter)
                self.dnd_bind("<<DropLeave>>", self._on_dnd_leave)
                self.dnd_bind("<<Drop>>", self._on_dnd_drop)
            except Exception:
                pass

        if not self.files:
            # Standalone launch with 0 files: show drop zone UI
            self._build_drop_ui()
        else:
            # Right-click "Open with" launch with files: show main resize UI directly
            self._build_main_ui()

    def _center_window(self, width: int, height: int):
        screen_width = self.winfo_screenwidth()
        screen_height = self.winfo_screenheight()
        x = (screen_width - width) // 2
        y = (screen_height - height) // 2
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _apply_dwm(self):
        is_dark = ctk.get_appearance_mode() == "Dark"
        apply_titlebar_styling(self, is_dark=is_dark)

    def _filter_and_add_files(self, paths: List[str]):
        for p in paths:
            path = Path(p).resolve()
            if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS:
                if path not in self.files:
                    self.files.append(path)

    def _on_dnd_enter(self, event):
        """Visual feedback: only blue border/background highlight, text remains unchanged."""
        if hasattr(self, "drop_frame") and self.drop_frame.winfo_exists():
            self.drop_frame.configure(
                border_color="#3b8ed0",
                border_width=3,
                fg_color=("#e8f4fc", "#1c2a38")
            )
        elif hasattr(self, "status_label") and self.status_label.winfo_exists():
            self.status_label.configure(
                text="Drop to add image(s) to queue",
                text_color="#3b8ed0"
            )

    def _on_dnd_leave(self, event):
        """Restore normal frame styling on drag leave."""
        if hasattr(self, "drop_frame") and self.drop_frame.winfo_exists():
            self.drop_frame.configure(
                border_color=("#c0c0c0", "#3a3a3a"),
                border_width=2,
                fg_color=("#f5f5f5", "#1c1c1c")
            )
        elif hasattr(self, "status_label") and self.status_label.winfo_exists():
            self.status_label.configure(text="", text_color="gray")

    def _on_dnd_drop(self, event):
        self._on_dnd_leave(event)
        raw_data = event.data
        if not raw_data:
            return

        try:
            paths = list(self.tk.splitlist(raw_data))
        except Exception:
            paths = [raw_data]

        self._filter_and_add_files(paths)

        if self.files:
            if hasattr(self, "drop_frame") and self.drop_frame.winfo_exists():
                self.after(0, self._transition_to_main_ui)
            else:
                self.after(0, self._update_file_count_display)
        else:
            if hasattr(self, "drop_subtext") and self.drop_subtext.winfo_exists():
                self.drop_subtext.configure(
                    text="Unsupported format! Drop JPG, PNG, WEBP, or AVIF",
                    text_color="#e74c3c"
                )

    def bring_to_front(self):
        """Brings the application window to the foreground."""
        def _focus():
            try:
                self.deiconify()
                self.lift()
                self.focus_force()
                self.attributes("-topmost", True)
                self.after(100, lambda: self.attributes("-topmost", False))
            except Exception:
                pass
        self.after(0, _focus)

    def add_files_from_external(self, new_paths: List[str]):
        """Callback for IPC socket when Windows Explorer forwards files."""
        self._filter_and_add_files(new_paths)
        if self.files:
            if hasattr(self, "drop_frame") and self.drop_frame.winfo_exists():
                self.after(0, self._transition_to_main_ui)
            else:
                self.after(0, self._update_file_count_display)
        self.bring_to_front()

    def _build_drop_ui(self):
        # Header
        self.title_label = ctk.CTkLabel(
            self.container,
            text="SizeWiz",
            font=ctk.CTkFont(family="Segoe UI Variable Display", size=21, weight="bold")
        )
        self.title_label.pack(pady=(0, 6))

        # Drop Zone Frame (clickable)
        self.drop_frame = ctk.CTkFrame(
            self.container,
            corner_radius=12,
            border_width=2,
            border_color=("#c0c0c0", "#3a3a3a"),
            fg_color=("#f5f5f5", "#1c1c1c"),
            cursor="hand2"
        )
        self.drop_frame.pack(fill="both", expand=True, pady=(0, 4))
        self.drop_frame.bind("<Button-1>", lambda e: self._on_browse_click())

        # Drop Zone Content
        self.drop_icon = ctk.CTkLabel(
            self.drop_frame,
            text="📁",
            font=ctk.CTkFont(size=36)
        )
        self.drop_icon.pack(pady=(24, 4))
        self.drop_icon.bind("<Button-1>", lambda e: self._on_browse_click())

        self.drop_text = ctk.CTkLabel(
            self.drop_frame,
            text="Drag & drop image(s) here",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold")
        )
        self.drop_text.pack(pady=(0, 2))
        self.drop_text.bind("<Button-1>", lambda e: self._on_browse_click())

        self.drop_subtext = ctk.CTkLabel(
            self.drop_frame,
            text="or click to browse",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color="gray"
        )
        self.drop_subtext.pack(pady=(0, 6))
        self.drop_subtext.bind("<Button-1>", lambda e: self._on_browse_click())

        self.formats_label = ctk.CTkLabel(
            self.drop_frame,
            text="JPG · PNG · WEBP · AVIF",
            font=ctk.CTkFont(family="Segoe UI", size=10),
            text_color="#888888"
        )
        self.formats_label.pack(pady=(0, 12))
        self.formats_label.bind("<Button-1>", lambda e: self._on_browse_click())

        # Drop UI Footer: Version & Direct Update Link
        self.drop_footer = ctk.CTkFrame(self.container, fg_color="transparent")
        self.drop_footer.pack(fill="x", pady=(2, 0))

        if self.update_info:
            ver_text = f"⚡ Update to {self.update_info.tag_name}"
            ver_color = "#3b8ed0"
            ver_cursor = "hand2"
        else:
            ver_text = f"Version {VERSION}"
            ver_color = "#888888"
            ver_cursor = ""

        self.drop_version_label = ctk.CTkLabel(
            self.drop_footer,
            text=ver_text,
            font=ctk.CTkFont(family="Segoe UI", size=10),
            text_color=ver_color,
            anchor="e",
            cursor=ver_cursor
        )
        self.drop_version_label.pack(side="right")
        if self.update_info:
            self.drop_version_label.bind("<Button-1>", lambda e: self._on_direct_update_click())

    def _on_browse_click(self):
        selected = filedialog.askopenfilenames(
            title="Select image(s) to resize",
            filetypes=[
                ("Supported Images", "*.jpg;*.jpeg;*.png;*.webp;*.avif"),
                ("All files", "*.*")
            ]
        )
        if selected:
            self._filter_and_add_files(list(selected))
            if self.files:
                self._transition_to_main_ui()

    def _transition_to_main_ui(self):
        for widget in self.container.winfo_children():
            widget.destroy()

        # Geometry stays identical (340x320)
        self.geometry(f"{WINDOW_WIDTH}x{WINDOW_HEIGHT}")
        self._build_main_ui()

    def _build_main_ui(self):
        # 1. BOTTOM-DOCKING: Pack bottom elements first to guarantee visibility
        self.footer_frame = ctk.CTkFrame(self.container, fg_color="transparent")
        self.footer_frame.pack(side="bottom", fill="x", pady=(2, 0))

        self.status_label = ctk.CTkLabel(
            self.footer_frame,
            text="",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color="gray",
            height=16,
            anchor="w"
        )
        self.status_label.pack(side="left", fill="x", expand=True)

        self.version_label = ctk.CTkLabel(
            self.footer_frame,
            text=f"Version {VERSION}",
            font=ctk.CTkFont(family="Segoe UI", size=10),
            text_color="#888888",
            anchor="e"
        )

        self.update_checkbox = ctk.CTkCheckBox(
            self.footer_frame,
            text="",
            variable=self.update_var,
            font=ctk.CTkFont(family="Segoe UI", size=10),
            checkbox_width=14,
            checkbox_height=14,
            corner_radius=3
        )

        if self.update_info:
            self.update_checkbox.configure(text=f"Update to {self.update_info.tag_name}")
            self.update_checkbox.pack(side="right")
        else:
            self.version_label.pack(side="right")

        self.resize_button = ctk.CTkButton(
            self.container,
            text=self._get_button_text(),
            command=self._on_resize_click,
            height=36,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold")
        )
        self.resize_button.pack(side="bottom", fill="x", pady=(6, 2))

        # Bundle in folder Row (visible when >= 2 files) - fixed height prevents vertical shifting
        self.bundle_frame = ctk.CTkFrame(self.container, fg_color="transparent", height=30)
        self.bundle_frame.pack_propagate(False)

        self.bundle_var = ctk.BooleanVar(value=self.config.get("bundle_in_folder", False))
        self.bundle_checkbox = ctk.CTkCheckBox(
            self.bundle_frame,
            text="Bundle in folder",
            variable=self.bundle_var,
            command=self._on_bundle_toggle,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            checkbox_width=18,
            checkbox_height=18,
            corner_radius=5
        )
        self.bundle_checkbox.pack(side="left")

        saved_folder_name = self.config.get("bundle_folder_name", "SizeWiz")
        self.bundle_folder_entry = ctk.CTkEntry(
            self.bundle_frame,
            width=115,
            height=26,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            placeholder_text="SizeWiz"
        )
        self.bundle_folder_entry.insert(0, saved_folder_name)
        self.bundle_folder_entry.bind("<KeyRelease>", lambda e: self._save_current_dimensions())
        self.bundle_folder_entry._entry.bind(
            "<FocusIn>", lambda e: self._on_widget_focus("bundle_folder"), add="+"
        )

        if self.bundle_var.get():
            self.bundle_folder_entry.pack(side="left", padx=(8, 0))

        self._update_bundle_visibility()

        # 2. TOP-DOCKING: Header, switch, and dimension entries (snug, no blank gaps)
        self.title_label = ctk.CTkLabel(
            self.container,
            text="SizeWiz",
            font=ctk.CTkFont(family="Segoe UI Variable Display", size=21, weight="bold")
        )
        self.title_label.pack(side="top", pady=(0, 6))

        saved_mode = self.config.get("mode", "downscale").capitalize()
        self._unfocused_mode_border = self.cget("fg_color")
        self.mode_focus_frame = ctk.CTkFrame(
            self.container,
            fg_color="transparent",
            corner_radius=9,
            border_width=2,
            border_color=self._unfocused_mode_border
        )
        self.mode_focus_frame.pack(side="top", fill="x", pady=(0, 6))

        self.mode_switch = ctk.CTkSegmentedButton(
            self.mode_focus_frame,
            values=["Downscale", "Upscale"],
            command=self._on_mode_change,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="normal"),
            height=30,
            corner_radius=8
        )
        self.mode_switch.set(saved_mode)
        self.mode_switch.pack(fill="x", padx=2, pady=2)

        # Input Dimension Boxes Grid - guaranteed equal 50%/50% width
        inputs_frame = ctk.CTkFrame(self.container, fg_color="transparent")
        inputs_frame.pack(side="top", fill="x", pady=(0, 4))
        inputs_frame.grid_columnconfigure(0, weight=1, uniform="dim_col")
        inputs_frame.grid_columnconfigure(1, weight=1, uniform="dim_col")

        # Width Column
        self.width_col = ctk.CTkFrame(inputs_frame, fg_color="transparent")
        self.width_col.grid(row=0, column=0, sticky="nsew", padx=(0, 5))

        self.width_label = DimensionLabel(
            self.width_col,
            mode=self.config.get("mode", "downscale"),
            dimension="Width (px)"
        )
        self.width_label.pack(fill="x", pady=(0, 1))

        self.width_entry = ScrubbableNumberEntry(
            self.width_col,
            height=32,
            placeholder_text="Width (optional)",
            on_change=self._validate_inputs,
            on_commit=self._save_current_dimensions,
            on_focus_in=lambda: self._on_widget_focus("width"),
            highlight_on_focus=False
        )
        self.width_entry.pack(fill="x")
        self.width_entry.bind("<KeyRelease>", lambda e: self._validate_inputs())

        # Height Column
        self.height_col = ctk.CTkFrame(inputs_frame, fg_color="transparent")
        self.height_col.grid(row=0, column=1, sticky="nsew", padx=(5, 0))

        self.height_label = DimensionLabel(
            self.height_col,
            mode=self.config.get("mode", "downscale"),
            dimension="Height (px)"
        )
        self.height_label.pack(fill="x", pady=(0, 1))

        self.height_entry = ScrubbableNumberEntry(
            self.height_col,
            height=32,
            placeholder_text="Height (optional)",
            on_change=self._validate_inputs,
            on_commit=self._save_current_dimensions,
            on_focus_in=lambda: self._on_widget_focus("height"),
            highlight_on_focus=False
        )
        self.height_entry.pack(fill="x")
        self.height_entry.bind("<KeyRelease>", lambda e: self._validate_inputs())

        # Upscayl AI Enhancement Row (visible only in Upscale mode)
        self.upscayl_frame = ctk.CTkFrame(self.container, fg_color="transparent", height=28)
        self.upscayl_frame.pack_propagate(False)

        self.upscayl_var = ctk.BooleanVar(value=self.config.get("use_upscayl", False))
        self.upscayl_checkbox = ctk.CTkCheckBox(
            self.upscayl_frame,
            text="Enhance with Upscayl AI",
            variable=self.upscayl_var,
            command=self._on_upscayl_toggle,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            checkbox_width=18,
            checkbox_height=18,
            corner_radius=5
        )
        self.upscayl_checkbox.pack(side="left")

        self._focused_control = "mode"
        self._last_dim_col = "width"
        self._keyboard_nav_active = False
        self._is_processing = False
        self._keyboard_bound = False

        self._apply_mode(self.config.get("mode", "downscale"))
        self._validate_inputs()
        self._bind_keyboard_navigation()
        self._focus_control("mode", from_keyboard=False)
        self.after(
            30,
            lambda: self._focus_control("mode", from_keyboard=self._keyboard_nav_active)
            if getattr(self, "_focused_control", None) == "mode"
            else None,
        )

    def _get_button_text(self) -> str:
        count = len(self.files)
        if count == 0:
            return "Resize (Select images)"
        elif count == 1:
            return "Resize (1 image)"
        else:
            return f"Resize ({count} images)"

    def _on_upscayl_toggle(self, from_keyboard: bool = False):
        self._keyboard_nav_active = bool(from_keyboard)
        self._focused_control = "upscayl"
        self._refresh_focus_visuals()
        self._save_current_dimensions()

    def _update_upscayl_visibility(self, mode: str):
        if not hasattr(self, "upscayl_frame"):
            return
        if mode == "upscale":
            if not self.upscayl_frame.winfo_manager():
                self.upscayl_frame.pack(side="top", fill="x", pady=(2, 2))
        else:
            if self.upscayl_frame.winfo_manager():
                self.upscayl_frame.pack_forget()
            if getattr(self, "_focused_control", None) == "upscayl":
                self._focus_control(
                    getattr(self, "_last_dim_col", "width"),
                    from_keyboard=getattr(self, "_keyboard_nav_active", False),
                )

    def _on_bundle_toggle(self, from_keyboard: bool = False):
        self._keyboard_nav_active = bool(from_keyboard)
        if self.bundle_var.get():
            self.bundle_folder_entry.pack(side="left", padx=(8, 0))
        else:
            self.bundle_folder_entry.pack_forget()
            if getattr(self, "_focused_control", None) == "bundle_folder":
                self._focused_control = "bundle"
        self._focused_control = "bundle"
        self._refresh_focus_visuals()
        self._save_current_dimensions()

    def _update_bundle_visibility(self):
        if len(self.files) >= 2:
            if not self.bundle_frame.winfo_manager():
                self.bundle_frame.pack(side="bottom", anchor="w", pady=(2, 2))
        else:
            if self.bundle_frame.winfo_manager():
                self.bundle_frame.pack_forget()

    def _update_file_count_display(self):
        self._update_bundle_visibility()
        self.resize_button.configure(text=self._get_button_text())
        self._validate_inputs()

    def _on_mode_change(self, value: str, from_keyboard: bool = False):
        self._keyboard_nav_active = bool(from_keyboard)
        mode = value.lower()
        self._save_current_dimensions()
        self._apply_mode(mode)
        self._validate_inputs()
        if hasattr(self, "_focused_control"):
            self._focused_control = "mode"
            self._refresh_focus_visuals()

    def _apply_mode(self, mode: str):
        self.config["mode"] = mode
        if mode == "downscale":
            self.width_label.configure(text="Max Width (px)")
            self.height_label.configure(text="Max Height (px)")
            self._set_entry(self.width_entry, self.config.get("downscale_max_w", "1920"))
            self._set_entry(self.height_entry, self.config.get("downscale_max_h", "1080"))
        else:
            self.width_label.configure(text="Min Width (px)")
            self.height_label.configure(text="Min Height (px)")
            self._set_entry(self.width_entry, self.config.get("upscale_min_w", "800"))
            self._set_entry(self.height_entry, self.config.get("upscale_min_h", "800"))
        self._update_upscayl_visibility(mode)

    def _set_entry(self, entry, value: str):
        entry.set_value(str(value) if value else "")

    def _validate_inputs(self):
        """
        Ensures at least one of the 2 fields has a valid positive integer value.
        If both are blank/invalid, the resize button is grayed out.
        """
        w_val = self.width_entry.get_value()
        h_val = self.height_entry.get_value()

        has_valid_dimension = (w_val is not None) or (h_val is not None)
        has_files = len(self.files) > 0

        if has_valid_dimension and has_files:
            self.resize_button.configure(state="normal")
            if self.status_label.cget("text") == "Enter at least one dimension":
                self.status_label.configure(text="")
        else:
            self.resize_button.configure(state="disabled")
            if not has_valid_dimension and has_files:
                self.status_label.configure(
                    text="Enter at least one dimension",
                    text_color="gray"
                )

    def _save_current_dimensions(self):
        if not hasattr(self, "mode_switch"):
            return
        mode = self.mode_switch.get().lower()
        w_text = self.width_entry.get().strip()
        h_text = self.height_entry.get().strip()

        if mode == "downscale":
            self.config["downscale_max_w"] = w_text
            self.config["downscale_max_h"] = h_text
        else:
            self.config["upscale_min_w"] = w_text
            self.config["upscale_min_h"] = h_text

        if hasattr(self, "upscayl_var"):
            self.config["use_upscayl"] = bool(self.upscayl_var.get())
        self.config["bundle_in_folder"] = self.bundle_var.get()
        if hasattr(self, "bundle_folder_entry"):
            self.config["bundle_folder_name"] = self.bundle_folder_entry.get().strip() or "SizeWiz"
        save_config(self.config)

    # --- Keyboard Navigation ---
    def _get_visible_rows(self) -> List[List[str]]:
        rows: List[List[str]] = [["mode"], ["width", "height"]]
        if hasattr(self, "mode_switch") and self.mode_switch.get().lower() == "upscale":
            if hasattr(self, "upscayl_frame") and self.upscayl_frame.winfo_manager():
                rows.append(["upscayl"])
        if len(self.files) >= 2 and hasattr(self, "bundle_frame") and self.bundle_frame.winfo_manager():
            if self.bundle_var.get() and self.bundle_folder_entry.winfo_manager():
                rows.append(["bundle", "bundle_folder"])
            else:
                rows.append(["bundle"])
        rows.append(["resize"])
        return rows

    def _on_widget_focus(self, control: str):
        if not hasattr(self, "mode_switch"):
            return
        self._focused_control = control
        if control in ("width", "height"):
            self._last_dim_col = control
        self._refresh_focus_visuals()

    def _on_mouse_interaction(self, event=None):
        if not self._is_main_ui_interactive():
            return
        if getattr(self, "_keyboard_nav_active", False):
            self._keyboard_nav_active = False
            self._refresh_focus_visuals()

    def _refresh_focus_visuals(self):
        if not hasattr(self, "mode_focus_frame") or not self.mode_focus_frame.winfo_exists():
            return
        c = (
            getattr(self, "_focused_control", "mode")
            if getattr(self, "_keyboard_nav_active", False)
            else None
        )
        self.mode_focus_frame.configure(
            border_color=("#3b8ed0", "#1f6aa5") if c == "mode" else self._unfocused_mode_border
        )
        self.width_entry.set_focus_highlight(c == "width")
        self.height_entry.set_focus_highlight(c == "height")
        self.upscayl_checkbox.configure(
            border_color=("#3b8ed0", "#1f6aa5") if c == "upscayl" else ("#979da2", "#949a9f")
        )
        self.bundle_checkbox.configure(
            border_color=("#3b8ed0", "#1f6aa5") if c == "bundle" else ("#979da2", "#949a9f")
        )
        self.bundle_folder_entry.configure(
            border_color=("#3b8ed0", "#1f6aa5") if c == "bundle_folder" else ("#979da2", "#565b5e")
        )
        if c == "resize":
            self.resize_button.configure(border_width=2, border_color=("#1f538d", "#6cb4ee"))
        else:
            self.resize_button.configure(border_width=0)

    def _focus_control(
        self,
        control: str,
        select_all: bool = True,
        from_keyboard: bool = False,
    ):
        if not hasattr(self, "mode_switch"):
            return
        rows = self._get_visible_rows()
        visible = {item for row in rows for item in row}
        if control not in visible:
            control = "mode"

        self._keyboard_nav_active = bool(from_keyboard)
        self._focused_control = control
        if control in ("width", "height"):
            self._last_dim_col = control

        self._refresh_focus_visuals()

        try:
            if control == "width":
                if select_all:
                    self.width_entry.focus_and_select_all(highlight=from_keyboard)
                else:
                    self.width_entry.entry._entry.focus_set()
            elif control == "height":
                if select_all:
                    self.height_entry.focus_and_select_all(highlight=from_keyboard)
                else:
                    self.height_entry.entry._entry.focus_set()
            elif control == "bundle_folder":
                tk_entry = self.bundle_folder_entry._entry
                tk_entry.focus_set()
                if select_all and self.bundle_folder_entry.get():
                    tk_entry.select_range(0, "end")
                    tk_entry.icursor("end")
            else:
                self.focus_set()
        except Exception:
            pass

    def _bind_keyboard_navigation(self):
        if self._keyboard_bound:
            return
        self._keyboard_bound = True

        self.bind_all("<ButtonPress-1>", self._on_mouse_interaction, add="+")

        targets = [
            self,
            self.width_entry.entry._entry,
            self.height_entry.entry._entry,
            self.bundle_folder_entry._entry,
        ]
        for target in targets:
            target.bind("<Left>", self._on_key_left)
            target.bind("<Right>", self._on_key_right)
            target.bind("<Up>", self._on_key_up)
            target.bind("<Down>", self._on_key_down)
            target.bind("<Return>", self._on_key_enter)
            target.bind("<KP_Enter>", self._on_key_enter)
            target.bind("<space>", self._on_key_space)
            target.bind("<Tab>", lambda e: self._on_key_tab(e, reverse=False))
            target.bind("<Shift-Tab>", lambda e: self._on_key_tab(e, reverse=True))

    def _is_main_ui_interactive(self) -> bool:
        return (
            hasattr(self, "mode_switch")
            and self.mode_switch.winfo_exists()
            and not getattr(self, "_is_processing", False)
        )

    def _bundle_folder_can_exit_left(self) -> bool:
        txt = self.bundle_folder_entry.get()
        if not txt:
            return True
        tk_entry = self.bundle_folder_entry._entry
        try:
            if tk_entry.select_present():
                return (
                    tk_entry.index("sel.first") == 0
                    and tk_entry.index("sel.last") == len(txt)
                )
            return tk_entry.index("insert") == 0
        except Exception:
            return True

    def _on_key_left(self, event=None):
        if not self._is_main_ui_interactive():
            return None
        c = self._focused_control
        if c == "mode":
            if self.mode_switch.get().lower() != "downscale":
                self.mode_switch.set("Downscale")
                self._on_mode_change("Downscale", from_keyboard=True)
            else:
                self._keyboard_nav_active = True
                self._refresh_focus_visuals()
            return "break"
        if c == "height":
            if (
                self.height_entry.get() == ""
                or self.height_entry.is_all_selected()
                or self.height_entry.is_cursor_at_start()
            ):
                self._focus_control("width", from_keyboard=True)
                return "break"
            return None
        if c == "bundle_folder":
            if self._bundle_folder_can_exit_left():
                self._focus_control("bundle", from_keyboard=True)
                return "break"
            return None
        return None if c == "width" else "break"

    def _on_key_right(self, event=None):
        if not self._is_main_ui_interactive():
            return None
        c = self._focused_control
        if c == "mode":
            if self.mode_switch.get().lower() != "upscale":
                self.mode_switch.set("Upscale")
                self._on_mode_change("Upscale", from_keyboard=True)
            else:
                self._keyboard_nav_active = True
                self._refresh_focus_visuals()
            return "break"
        if c == "width":
            if (
                self.width_entry.get() == ""
                or self.width_entry.is_all_selected()
                or self.width_entry.is_cursor_at_end()
            ):
                self._focus_control("height", from_keyboard=True)
                return "break"
            return None
        if c == "bundle":
            if self.bundle_var.get() and self.bundle_folder_entry.winfo_manager():
                self._focus_control("bundle_folder", from_keyboard=True)
                return "break"
            return "break"
        return None if c in ("height", "bundle_folder") else "break"

    def _move_vertical(self, delta: int):
        rows = self._get_visible_rows()
        c = self._focused_control
        row_idx = 0
        for i, row in enumerate(rows):
            if c in row:
                row_idx = i
                break
        new_idx = max(0, min(len(rows) - 1, row_idx + delta))
        target_row = rows[new_idx]
        if target_row == ["width", "height"]:
            target = self._last_dim_col if self._last_dim_col in target_row else "width"
        else:
            target = target_row[0]
        self._focus_control(target, from_keyboard=True)

    def _on_key_up(self, event=None):
        if not self._is_main_ui_interactive():
            return None
        self._move_vertical(-1)
        return "break"

    def _on_key_down(self, event=None):
        if not self._is_main_ui_interactive():
            return None
        self._move_vertical(1)
        return "break"

    def _trigger_resize_if_ready(self):
        self._validate_inputs()
        if self.resize_button.cget("state") == "normal":
            self._on_resize_click()

    def _on_key_enter(self, event=None):
        if not self._is_main_ui_interactive():
            return None
        c = self._focused_control
        if c == "mode":
            self._focus_control("width", from_keyboard=True)
        elif c == "width":
            self._save_current_dimensions()
            self._focus_control("height", from_keyboard=True)
        elif c == "height":
            self._save_current_dimensions()
            self._trigger_resize_if_ready()
        elif c == "upscayl":
            self.upscayl_var.set(not self.upscayl_var.get())
            self._on_upscayl_toggle(from_keyboard=True)
        elif c == "bundle":
            self.bundle_var.set(not self.bundle_var.get())
            self._on_bundle_toggle(from_keyboard=True)
        elif c == "bundle_folder":
            self._save_current_dimensions()
            self._trigger_resize_if_ready()
        elif c == "resize":
            self._trigger_resize_if_ready()
        return "break"

    def _on_key_space(self, event=None):
        if not self._is_main_ui_interactive():
            return None
        c = self._focused_control
        if c in ("width", "height", "bundle_folder"):
            return None
        if c == "mode":
            next_mode = "Upscale" if self.mode_switch.get().lower() == "downscale" else "Downscale"
            self.mode_switch.set(next_mode)
            self._on_mode_change(next_mode, from_keyboard=True)
        elif c == "upscayl":
            self.upscayl_var.set(not self.upscayl_var.get())
            self._on_upscayl_toggle(from_keyboard=True)
        elif c == "bundle":
            self.bundle_var.set(not self.bundle_var.get())
            self._on_bundle_toggle(from_keyboard=True)
        elif c == "resize":
            self._trigger_resize_if_ready()
        return "break"

    def _on_key_tab(self, event=None, reverse: bool = False):
        if not self._is_main_ui_interactive():
            return None
        order = [item for row in self._get_visible_rows() for item in row]
        if not order:
            return "break"
        c = self._focused_control
        idx = order.index(c) if c in order else 0
        next_idx = (idx - 1 if reverse else idx + 1) % len(order)
        self._focus_control(order[next_idx], from_keyboard=True)
        return "break"

    def _set_status(self, text: str, color: str = "gray"):
        if hasattr(self, "status_label") and self.status_label.winfo_exists():
            self.status_label.configure(text=text, text_color=color)

    def _set_controls_enabled(self, enabled: bool):
        state = "normal" if enabled else "disabled"
        for widget_name in ("mode_switch", "upscayl_checkbox", "bundle_checkbox"):
            w = getattr(self, widget_name, None)
            if w is not None and w.winfo_exists():
                w.configure(state=state)

    def _on_resize_click(self):
        if not self.files:
            self._on_browse_click()
            return

        self._save_current_dimensions()

        mode = self.mode_switch.get().lower()
        w_val = self.width_entry.get_value()
        h_val = self.height_entry.get_value()

        if not w_val and not h_val:
            self._validate_inputs()
            return

        bundle = self.bundle_var.get() if len(self.files) >= 2 else False
        folder_name = self.bundle_folder_entry.get().strip() or "SizeWiz" if hasattr(self, "bundle_folder_entry") else "SizeWiz"
        use_upscayl = (mode == "upscale") and bool(self.upscayl_var.get())

        self._is_processing = True
        self._set_controls_enabled(False)
        self.resize_button.configure(state="disabled", text="Resizing...")
        self._set_status(
            "Preparing Upscayl AI..." if use_upscayl else "Processing images...",
            "gray",
        )

        thread = threading.Thread(
            target=self._process_batch_thread,
            args=(self.files, mode, w_val, h_val, bundle, folder_name, use_upscayl),
            daemon=True
        )
        thread.start()

    def _process_batch_thread(
        self,
        files: List[Path],
        mode: str,
        w: Optional[int],
        h: Optional[int],
        bundle: bool,
        folder_name: str,
        use_upscayl: bool = False,
    ):
        from concurrent.futures import ThreadPoolExecutor

        resized_count = 0
        skipped_count = 0
        ai_fallback = False

        if use_upscayl:
            runtime = detect_local_upscayl()
            if runtime is None:
                def _dl_progress(pct: float, msg: str):
                    self.after(0, lambda m=msg: self._set_status(m, "#3b8ed0"))

                try:
                    runtime = ensure_upscayl_runtime(progress_callback=_dl_progress)
                except UpscaylDownloadError as exc:
                    self.after(0, lambda err=str(exc): self._on_ai_setup_error(err))
                    return

            ai_engine = AIResizerEngine(runtime=runtime)
            fallback_engine = LanczosResizerEngine()
            total = len(files)

            for idx, f in enumerate(files, start=1):
                status_msg = (
                    f"AI upscaling ({idx}/{total})..."
                    if total > 1
                    else "AI upscaling..."
                )
                self.after(0, lambda m=status_msg: self._set_status(m, "#3b8ed0"))
                res = process_image(
                    f,
                    mode,
                    w,
                    h,
                    bundle_in_folder=bundle,
                    bundle_folder_name=folder_name,
                    engine=ai_engine,
                )
                if res.status == "error":
                    fb_res = process_image(
                        f,
                        mode,
                        w,
                        h,
                        bundle_in_folder=bundle,
                        bundle_folder_name=folder_name,
                        engine=fallback_engine,
                    )
                    if fb_res.status == "resized":
                        resized_count += 1
                        ai_fallback = True
                    elif fb_res.status == "skipped":
                        skipped_count += 1
                elif res.status == "resized":
                    resized_count += 1
                elif res.status == "skipped":
                    skipped_count += 1

            self.after(
                0,
                lambda: self._on_batch_complete(
                    resized_count, skipped_count, len(files), ai_fallback=ai_fallback
                ),
            )
            return

        if len(files) == 1:
            res = process_image(
                files[0], mode, w, h, bundle_in_folder=bundle, bundle_folder_name=folder_name
            )
            if res.status == "resized":
                resized_count = 1
            elif res.status == "skipped":
                skipped_count = 1
        else:
            max_workers = min(len(files), os.cpu_count() or 4)
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                futures = [
                    executor.submit(
                        process_image,
                        f,
                        mode,
                        w,
                        h,
                        bundle_in_folder=bundle,
                        bundle_folder_name=folder_name
                    )
                    for f in files
                ]
                for future in futures:
                    try:
                        res = future.result()
                        if res.status == "resized":
                            resized_count += 1
                        elif res.status == "skipped":
                            skipped_count += 1
                    except Exception:
                        pass

        self.after(0, lambda: self._on_batch_complete(resized_count, skipped_count, len(files)))

    def _on_ai_setup_error(self, err: str):
        self._is_processing = False
        self._set_controls_enabled(True)
        self.resize_button.configure(text=self._get_button_text())
        self._validate_inputs()
        self._set_status("AI download failed — check internet", "#e74c3c")

    def _on_batch_complete(
        self,
        resized: int,
        skipped: int,
        total: int,
        ai_fallback: bool = False,
    ):
        # Post-resize auto-update handoff
        if self.update_info and self.update_var.get():
            self.status_label.configure(
                text=f"Done! ({resized} resized) — Updating to {self.update_info.tag_name}...",
                text_color="#3b8ed0"
            )
            self.resize_button.configure(text="Updating SizeWiz...", state="disabled")
            self._start_update_download()
            return

        if ai_fallback:
            self.status_label.configure(
                text="Done! (GPU AI unavailable, used standard)",
                text_color="#f39c12"
            )
            self.resize_button.configure(text="Complete!")
            self.after(2000, self.destroy)
            return

        self.status_label.configure(
            text=f"Done! ({resized} resized, {skipped} skipped)",
            text_color="#2ecc71"
        )
        self.resize_button.configure(text="Complete!")

        # Smooth auto-close after 0.7 seconds
        self.after(700, self.destroy)

    # --- Auto-Updater Handlers ---
    def _check_for_updates_bg(self):
        """Runs in background thread upon application launch."""
        try:
            info = check_for_updates(current_version=VERSION)
            if info:
                self.after(0, lambda: self._on_update_found(info))
        except Exception:
            pass

    def _on_update_found(self, info: ReleaseInfo):
        """Called on main GUI thread when a new release is detected."""
        self.update_info = info

        # Update main resize UI footer
        if hasattr(self, "update_checkbox") and hasattr(self, "version_label"):
            if self.version_label.winfo_manager():
                self.version_label.pack_forget()
            self.update_checkbox.configure(text=f"Update to {info.tag_name}")
            if not self.update_checkbox.winfo_manager():
                self.update_checkbox.pack(side="right")

        # Update standalone drop UI footer
        if hasattr(self, "drop_version_label"):
            self.drop_version_label.configure(
                text=f"⚡ Update to {info.tag_name}",
                text_color="#3b8ed0",
                cursor="hand2"
            )
            self.drop_version_label.bind("<Button-1>", lambda e: self._on_direct_update_click())

    def _on_direct_update_click(self):
        """Direct update trigger from standalone drop screen."""
        if hasattr(self, "drop_version_label"):
            self.drop_version_label.configure(text="Downloading update...", cursor="")
        self._start_update_download()

    def _start_update_download(self):
        """Downloads release setup installer in background and launches installation handoff."""
        def _worker():
            try:
                if not self.update_info or not self.update_info.download_url:
                    # Fallback to browser if no installer asset found in release
                    import webbrowser
                    webbrowser.open(self.update_info.html_url if self.update_info else f"https://github.com/raymondlasses/SizeWiz/releases")
                    self.after(500, self.destroy)
                    return

                def _progress(pct):
                    self.after(0, lambda: self._update_download_progress(pct))

                installer_path = download_release_asset(
                    self.update_info.download_url,
                    progress_callback=_progress
                )

                if getattr(sys, "frozen", False):
                    app_dir = Path(sys.executable).parent
                else:
                    app_dir = Path(__file__).resolve().parent.parent

                self.after(0, lambda: self._set_installing_status())
                launch_installer(installer_path, current_app_dir=app_dir)
                time.sleep(0.3)
                self.after(0, self.destroy)

            except Exception as e:
                self.after(0, lambda: self._set_update_error(str(e)))
                self.after(2500, self.destroy)

        threading.Thread(target=_worker, daemon=True).start()

    def _update_download_progress(self, pct: float):
        if hasattr(self, "status_label") and self.status_label.winfo_exists():
            self.status_label.configure(
                text=f"Downloading update: {pct:.0f}%",
                text_color="#3b8ed0"
            )
        if hasattr(self, "drop_version_label") and self.drop_version_label.winfo_exists():
            self.drop_version_label.configure(text=f"Downloading: {pct:.0f}%")

    def _set_installing_status(self):
        if hasattr(self, "status_label") and self.status_label.winfo_exists():
            self.status_label.configure(text="Installing update...", text_color="#2ecc71")
        if hasattr(self, "drop_version_label") and self.drop_version_label.winfo_exists():
            self.drop_version_label.configure(text="Installing update...")

    def _set_update_error(self, err: str):
        if hasattr(self, "status_label") and self.status_label.winfo_exists():
            self.status_label.configure(text=f"Update failed: {err}", text_color="#e74c3c")
        if hasattr(self, "drop_version_label") and self.drop_version_label.winfo_exists():
            self.drop_version_label.configure(text="Update failed")
