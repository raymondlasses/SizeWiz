import time
import math
import customtkinter as ctk
from typing import Optional, Callable


class ScrubbableNumberEntry(ctk.CTkFrame):
    """
    A modern number input field supporting:
    1. Direct keyboard text entry.
    2. Click-and-drag mouse scrubbing (up = increment, down = decrement) with acceleration scaling.
    3. Right-aligned stylized up/down arrow buttons with single-click and hold-to-repeat support.
    """

    def __init__(
        self,
        master,
        placeholder_text: str = "",
        default_val: str = "",
        on_change: Optional[Callable[[], None]] = None,
        on_commit: Optional[Callable[[], None]] = None,
        on_focus_in: Optional[Callable[[], None]] = None,
        highlight_on_focus: bool = True,
        height: int = 32,
        **kwargs
    ):
        super().__init__(
            master,
            height=height,
            corner_radius=6,
            border_width=1,
            fg_color=("gray90", "#2b2b2b"),
            border_color=("gray70", "#3a3a3a"),
            **kwargs
        )
        self.pack_propagate(False)

        self.on_change = on_change
        self.on_commit = on_commit
        self.on_focus_in = on_focus_in
        self.highlight_on_focus = highlight_on_focus

        # Right-aligned arrow micro-buttons frame (packed FIRST so it is never squeezed out)
        self.arrow_frame = ctk.CTkFrame(self, fg_color="transparent", width=22)
        self.arrow_frame.pack(side="right", fill="y", padx=(0, 2), pady=2)
        self.arrow_frame.pack_propagate(False)

        self.btn_up = ctk.CTkButton(
            self.arrow_frame,
            text="▲",
            width=18,
            height=12,
            font=ctk.CTkFont(size=7),
            corner_radius=2,
            fg_color="transparent",
            hover_color=("gray75", "#3f3f3f"),
            text_color=("gray25", "gray75"),
            command=self._on_up_click
        )
        self.btn_up.pack(side="top", fill="both", expand=True)

        self.btn_down = ctk.CTkButton(
            self.arrow_frame,
            text="▼",
            width=18,
            height=12,
            font=ctk.CTkFont(size=7),
            corner_radius=2,
            fg_color="transparent",
            hover_color=("gray75", "#3f3f3f"),
            text_color=("gray25", "gray75"),
            command=self._on_down_click
        )
        self.btn_down.pack(side="bottom", fill="both", expand=True)

        # Inner text entry (fills remaining horizontal space)
        self.entry = ctk.CTkEntry(
            self,
            border_width=0,
            fg_color="transparent",
            font=ctk.CTkFont(family="Segoe UI", size=13),
            placeholder_text=placeholder_text
        )
        self.entry.pack(side="left", fill="both", expand=True, padx=(4, 0))

        if default_val:
            self.entry.insert(0, str(default_val))

        # Scrubbing & gesture state
        self._press_x = 0
        self._press_y = 0
        self._last_y = 0
        self._last_time = 0.0
        self._initial_val = 0
        self._accumulated_delta = 0.0
        self._gesture_state = "pending"  # "pending", "scrubbing", "selecting"

        # Hold-to-repeat state
        self._repeat_job = None
        self._repeat_delay = 300
        self._repeat_interval = 45

        # Bind focus styling
        self.entry.bind("<FocusIn>", self._on_focus_in)
        self.entry.bind("<FocusOut>", self._on_focus_out)

        # Bind scrubbing on underlying tk Entry with add="+" to preserve native text selection and clicking
        tk_entry = self.entry._entry
        tk_entry.bind("<ButtonPress-1>", self._on_mouse_down, add="+")
        tk_entry.bind("<B1-Motion>", self._on_mouse_motion, add="+")
        tk_entry.bind("<ButtonRelease-1>", self._on_mouse_up, add="+")

        # Hold-to-repeat bindings on buttons
        self.btn_up.bind("<ButtonPress-1>", lambda e: self._start_repeat(1), add="+")
        self.btn_up.bind("<ButtonRelease-1>", lambda e: self._stop_repeat(), add="+")
        self.btn_down.bind("<ButtonPress-1>", lambda e: self._start_repeat(-1), add="+")
        self.btn_down.bind("<ButtonRelease-1>", lambda e: self._stop_repeat(), add="+")

    def _on_focus_in(self, event=None):
        if self.highlight_on_focus:
            self.configure(border_color=("#3b8ed0", "#1f6aa5"))
        if self.on_focus_in:
            self.on_focus_in()

    def _on_focus_out(self, event=None):
        self.configure(border_color=("gray70", "#3a3a3a"))
        if self.on_commit:
            self.on_commit()

    def set_focus_highlight(self, active: bool):
        self.configure(
            border_color=("#3b8ed0", "#1f6aa5") if active else ("gray70", "#3a3a3a")
        )

    def focus_and_select_all(self, highlight: bool = True):
        tk_entry = self.entry._entry
        tk_entry.focus_set()
        if self.get():
            tk_entry.select_range(0, "end")
            tk_entry.icursor("end")
        self.set_focus_highlight(highlight)

    def is_all_selected(self) -> bool:
        text = self.get()
        if not text:
            return False
        tk_entry = self.entry._entry
        try:
            if not tk_entry.select_present():
                return False
            return (
                tk_entry.index("sel.first") == 0
                and tk_entry.index("sel.last") == len(text)
            )
        except Exception:
            return False

    def is_cursor_at_start(self) -> bool:
        try:
            return self.entry._entry.index("insert") == 0
        except Exception:
            return True

    def is_cursor_at_end(self) -> bool:
        try:
            return self.entry._entry.index("insert") >= len(self.get())
        except Exception:
            return True

    def get(self) -> str:
        return self.entry.get()

    def get_value(self) -> Optional[int]:
        txt = self.entry.get().strip()
        if txt:
            try:
                v = int(txt)
                if v > 0:
                    return v
            except ValueError:
                pass
        return None

    def set_value(self, val: str):
        self.entry.delete(0, "end")
        if val:
            self.entry.insert(0, str(val))
            try:
                # Ensure text cursor is at the end (right) so typed digits append to the right
                self.entry._entry.icursor("end")
            except Exception:
                pass

    def delete(self, first, last=None):
        self.entry.delete(first, last)

    def insert(self, index, string):
        self.entry.insert(index, string)

    def bind(self, sequence=None, func=None, add="+"):
        return self.entry.bind(sequence, func, add="+")

    # Mouse Scrubbing
    def _on_mouse_down(self, event):
        self._press_x = event.x_root
        self._press_y = event.y_root
        self._last_y = event.y_root
        self._last_time = time.time()
        self._accumulated_delta = 0.0
        self._gesture_state = "pending"

        # Current starting value or fallback to 800
        val = self.get_value()
        self._initial_val = val if val is not None else 800

    def _on_mouse_motion(self, event):
        dx = abs(event.x_root - self._press_x)
        dy = abs(event.y_root - self._press_y)
        dist = math.hypot(dx, dy)

        # Classify gesture direction once deadzone (5px) is crossed
        if self._gesture_state == "pending":
            if dist >= 5.0:
                # Counting sideways drag to be 0 degrees, guard 60 degrees either way:
                # Angle must be >= 60 degrees from horizontal (i.e. close to straight up or down)
                angle_deg = math.degrees(math.atan2(dy, dx))
                if angle_deg < 60.0:
                    # Sideways drag (< 60 deg): user intended horizontal text selection
                    self._gesture_state = "selecting"
                    return None  # Let native Entry handle text drag selection!
                else:
                    # Steep vertical drag (>= 60 deg): user intended field scrub
                    self._gesture_state = "scrubbing"
                    try:
                        self.entry.configure(cursor="sb_v_double_arrow")
                        self.entry._entry.configure(cursor="sb_v_double_arrow")
                    except Exception:
                        pass
                    self.entry._entry.select_clear()
            else:
                return None

        if self._gesture_state == "selecting":
            return None  # Native Entry handles selection smoothly

        # Scrubbing mode
        now = time.time()
        dt = max(0.001, now - self._last_time)
        step_dy = self._last_y - event.y_root  # positive = dragging up, negative = dragging down

        # Calculate instantaneous velocity (px/s)
        velocity = abs(step_dy) / dt

        # Controlled, gentle acceleration curve
        # Low speed (< 80 px/s): factor = 1.0 (precise 1 unit per movement tick)
        # Moderate speed (80 - 350 px/s): factor scales gently up to ~2.5
        # Fast flick: strictly capped at 3.5 max
        if velocity < 80.0:
            factor = 1.0
        else:
            factor = 1.0 + min(2.5, (velocity - 80.0) / 180.0)

        # Keyboard modifiers for fine / coarse control
        state = getattr(event, "state", 0)
        if state & 0x0001:  # Shift held: gentle boost
            factor = min(5.0, factor * 2.0)
        elif state & 0x0004 or state & 0x20000:  # Ctrl or Alt held: fine control
            factor = 0.5

        # Cap maximum change per event tick to prevent runaway jumping
        step_change = max(-15.0, min(15.0, step_dy * factor))
        self._accumulated_delta += step_change
        new_val = max(1, round(self._initial_val + self._accumulated_delta))

        self.set_value(str(new_val))
        self.entry._entry.select_clear()

        self._last_y = event.y_root
        self._last_time = now

        if self.on_change:
            self.on_change()

        return "break"

    def _on_mouse_up(self, event):
        was_scrubbing = (self._gesture_state == "scrubbing")
        self._gesture_state = "pending"

        if was_scrubbing:
            try:
                self.entry.configure(cursor="xterm")
                self.entry._entry.configure(cursor="xterm")
            except Exception:
                pass
            self.entry._entry.select_clear()
            if self.on_change:
                self.on_change()
            if self.on_commit:
                self.on_commit()
            return "break"
        else:
            # When user clicked or drag-selected text, let native entry finalize cursor
            return None

    # Up/Down Arrow Buttons
    def _step_val(self, direction: int, step: int = 1):
        cur = self.get_value()
        if cur is None:
            cur = 800
        new_val = max(1, cur + (direction * step))
        self.set_value(str(new_val))
        if self.on_change:
            self.on_change()
        if self.on_commit:
            self.on_commit()

    def _on_up_click(self):
        self._step_val(1, step=1)

    def _on_down_click(self):
        self._step_val(-1, step=1)

    def _start_repeat(self, direction: int):
        self._stop_repeat()
        self._repeat_dir = direction

        def _repeat_loop():
            self._step_val(self._repeat_dir, step=1)
            self._repeat_job = self.after(self._repeat_interval, _repeat_loop)

        # Initial delay before continuous repeat
        self._repeat_job = self.after(self._repeat_delay, _repeat_loop)

    def _stop_repeat(self):
        if self._repeat_job is not None:
            try:
                self.after_cancel(self._repeat_job)
            except Exception:
                pass
            self._repeat_job = None


class DimensionLabel(ctk.CTkFrame):
    """
    Pinned dimension label that prevents visual length shifts when toggling
    between Downscale (Max) and Upscale (Min) modes.
    Ensures:
    1. 'Max' and 'Min' are right-aligned to a fixed prefix bounding box.
    2. 'Width (px)' and 'Height (px)' start at the exact same horizontal position.
    3. Exactly one natural font space separates prefix and suffix in both modes.
    4. Zero line-length jitter or horizontal shifting.
    """
    def __init__(self, master, mode: str = "downscale", dimension: str = "Width (px)", **kwargs):
        super().__init__(master, fg_color="transparent", **kwargs)
        self.dimension = dimension
        self.mode = mode.lower()
        self.prefix_label = ctk.CTkLabel(
            self,
            text="Max" if self.mode == "downscale" else "Min",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            width=26,
            anchor="e"
        )
        self.prefix_label.pack(side="left")

        self.suffix_label = ctk.CTkLabel(
            self,
            text=f" {dimension}",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            anchor="w"
        )
        self.suffix_label.pack(side="left")

    def set_mode(self, mode: str):
        self.mode = mode.lower()
        self.prefix_label.configure(text="Max" if self.mode == "downscale" else "Min")

    def cget(self, key):
        if key == "text":
            prefix = "Max" if self.mode == "downscale" else "Min"
            return f"{prefix} {self.dimension}"
        return super().cget(key)

    def configure(self, **kwargs):
        if "text" in kwargs:
            text = kwargs.pop("text")
            if "min" in text.lower():
                self.set_mode("upscale")
            else:
                self.set_mode("downscale")
        if kwargs:
            super().configure(**kwargs)

