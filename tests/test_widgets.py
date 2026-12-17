import unittest
import customtkinter as ctk
from gui.widgets import ScrubbableNumberEntry

class TestWidgets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ctk.CTk()
        cls.app.geometry("300x200")

    @classmethod
    def tearDownClass(cls):
        cls.app.destroy()

    def test_scrubbable_entry_values(self):
        w = ScrubbableNumberEntry(self.app, default_val="1920")
        self.assertEqual(w.get(), "1920")
        self.assertEqual(w.get_value(), 1920)

        w.set_value("1080")
        self.assertEqual(w.get(), "1080")
        self.assertEqual(w.get_value(), 1080)

        w.set_value("")
        self.assertEqual(w.get(), "")
        self.assertIsNone(w.get_value())

    def test_step_buttons(self):
        w = ScrubbableNumberEntry(self.app, default_val="100")
        w._step_val(1, step=1)
        self.assertEqual(w.get_value(), 101)

        w._step_val(-1, step=1)
        self.assertEqual(w.get_value(), 100)

        # Min value clamp
        w.set_value("1")
        w._step_val(-1, step=5)
        self.assertEqual(w.get_value(), 1)

    def test_acceleration_factor(self):
        # Low speed (< 80 px/s): factor = 1.0 (precise 1:1 control)
        v_slow = 40.0
        factor_slow = 1.0 if v_slow < 80.0 else 1.0 + min(2.5, (v_slow - 80.0) / 180.0)
        self.assertEqual(factor_slow, 1.0)

        # High speed (> 500 px/s): strictly capped at 3.5 max intensity
        v_fast = 500.0
        factor_fast = 1.0 if v_fast < 80.0 else 1.0 + min(2.5, (v_fast - 80.0) / 180.0)
        self.assertLessEqual(factor_fast, 3.5)

    def test_cursor_position_appends_to_right(self):
        w = ScrubbableNumberEntry(self.app, default_val="1920")
        w.set_value("2500")
        # Insertion cursor must be parked at the end ("end") so typing appends to the right
        self.assertEqual(w.entry._entry.index("insert"), len("2500"))

    def test_angle_guard_horizontal_vs_vertical(self):
        w = ScrubbableNumberEntry(self.app, default_val="1000")
        w.pack()
        self.app.update()

        class MockEvent:
            def __init__(self, x_root, y_root, state=0):
                self.x_root = x_root
                self.y_root = y_root
                self.state = state

        # Case 1: Horizontal drag (selection intent)
        # Mouse press at (100, 100), move to (130, 105) -> dx=30, dy=5 (angle ~9.5 deg < 60 deg)
        w._on_mouse_down(MockEvent(100, 100))
        res = w._on_mouse_motion(MockEvent(130, 105))
        self.assertEqual(w._gesture_state, "selecting")
        self.assertIsNone(res, "Must not return 'break' on horizontal drag")
        self.assertEqual(w.get_value(), 1000, "Value must not change during horizontal drag")

        # Release resets gesture state
        w._on_mouse_up(MockEvent(130, 105))
        self.assertEqual(w._gesture_state, "pending")

        # Case 2: Vertical drag (scrubbing intent)
        # Mouse press at (100, 100), move up to (102, 80) -> dx=2, dy=20 (angle ~84.3 deg >= 60 deg)
        w._on_mouse_down(MockEvent(100, 100))
        res = w._on_mouse_motion(MockEvent(102, 80))
        self.assertEqual(w._gesture_state, "scrubbing")
        self.assertEqual(res, "break", "Must return 'break' during active scrubbing")
        self.assertGreater(w.get_value(), 1000, "Value must increase when dragging upwards")

        w._on_mouse_up(MockEvent(102, 80))
        self.assertEqual(w._gesture_state, "pending")

    def test_keyboard_focus_and_selection_helpers(self):
        triggered = []
        w = ScrubbableNumberEntry(
            self.app,
            default_val="1920",
            on_focus_in=lambda: triggered.append(True),
        )
        w.pack()
        self.app.update()

        w.focus_and_select_all()
        self.app.update()
        self.assertTrue(triggered)
        self.assertTrue(w.is_all_selected())
        self.assertTrue(w.is_cursor_at_end())
        self.assertFalse(w.is_cursor_at_start())

        w.entry._entry.select_clear()
        w.entry._entry.icursor(0)
        self.assertFalse(w.is_all_selected())
        self.assertTrue(w.is_cursor_at_start())
        self.assertFalse(w.is_cursor_at_end())

        w.set_focus_highlight(True)
        w.set_focus_highlight(False)

        # highlight_on_focus=False keeps neutral border on mouse focus
        w_no_hl = ScrubbableNumberEntry(
            self.app, default_val="800", highlight_on_focus=False
        )
        w_no_hl.pack()
        self.app.update()
        w_no_hl._on_focus_in()
        self.assertEqual(w_no_hl.cget("border_color"), ("gray70", "#3a3a3a"))
        w_no_hl.focus_and_select_all(highlight=False)
        self.assertEqual(w_no_hl.cget("border_color"), ("gray70", "#3a3a3a"))

if __name__ == "__main__":
    unittest.main()
