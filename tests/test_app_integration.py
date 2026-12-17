import unittest
import tempfile
import shutil
from pathlib import Path
from unittest.mock import patch
from PIL import Image

from gui.app import SizeWizApp, WINDOW_HEIGHT
from core.version import VERSION
from core.updater import ReleaseInfo

class TestAppIntegration(unittest.TestCase):
    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp())
        self.f1 = self.temp_dir / "img1.png"
        self.f2 = self.temp_dir / "img2.jpg"
        Image.new("RGBA", (100, 100), color="red").save(self.f1)
        Image.new("RGB", (200, 200), color="blue").save(self.f2)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_drop_screen_and_update_notification(self):
        app = SizeWizApp(initial_files=[])
        app.update_idletasks()

        # Check initial drop footer
        self.assertTrue(hasattr(app, "drop_version_label"))
        self.assertIn(f"Version {VERSION}", app.drop_version_label.cget("text"))

        # Simulate update found
        mock_release = ReleaseInfo(
            tag_name="v1.1.0",
            version_str="1.1.0",
            name="SizeWiz v1.1.0",
            body="New features",
            html_url="https://github.com/raymondlasses/SizeWiz/releases/tag/v1.1.0",
            asset_name="SizeWiz_v1.1.0_Setup.exe",
            download_url="https://example.com/SizeWiz_Setup.exe"
        )
        app._on_update_found(mock_release)
        app.update_idletasks()

        self.assertIn("Update to v1.1.0", app.drop_version_label.cget("text"))
        app.destroy()

    def test_main_ui_bundle_folder_and_mode_toggle(self):
        app = SizeWizApp(initial_files=[str(self.f1), str(self.f2)])
        app.update_idletasks()

        # Verify bundle folder row
        self.assertTrue(hasattr(app, "bundle_frame"))
        self.assertTrue(hasattr(app, "bundle_checkbox"))
        self.assertTrue(hasattr(app, "bundle_folder_entry"))

        # Initially unchecked or config value
        app.bundle_var.set(True)
        app._on_bundle_toggle()
        app.update_idletasks()
        self.assertEqual(app.bundle_folder_entry.winfo_manager(), "pack")

        app.bundle_var.set(False)
        app._on_bundle_toggle()
        app.update_idletasks()
        self.assertEqual(app.bundle_folder_entry.winfo_manager(), "")

        # Verify mode toggle does not break labels
        app._apply_mode("downscale")
        self.assertEqual(app.width_label.cget("text"), "Max Width (px)")
        self.assertEqual(app.height_label.cget("text"), "Max Height (px)")

        app._apply_mode("upscale")
        self.assertEqual(app.width_label.cget("text"), "Min Width (px)")
        self.assertEqual(app.height_label.cget("text"), "Min Height (px)")

        # Verify footer version label and update found transition
        self.assertEqual(app.version_label.winfo_manager(), "pack")
        mock_release = ReleaseInfo(
            tag_name="v1.1.0",
            version_str="1.1.0",
            name="SizeWiz v1.1.0",
            body="New features",
            html_url="https://github.com/raymondlasses/SizeWiz/releases/tag/v1.1.0",
            asset_name="SizeWiz_v1.1.0_Setup.exe",
            download_url="https://example.com/SizeWiz_Setup.exe"
        )
        app._on_update_found(mock_release)
        app.update_idletasks()

        self.assertEqual(app.version_label.winfo_manager(), "")
        self.assertEqual(app.update_checkbox.winfo_manager(), "pack")
        self.assertIn("v1.1.0", app.update_checkbox.cget("text"))

        app.destroy()

    def test_upscayl_checkbox_visibility_and_layout_fit(self):
        app = SizeWizApp(initial_files=[str(self.f1), str(self.f2)])
        app.update()

        # Hidden in downscale mode
        app._apply_mode("downscale")
        app.update_idletasks()
        self.assertEqual(app.upscayl_frame.winfo_manager(), "")

        # Visible in upscale mode alongside bundle row + custom folder entry
        app._apply_mode("upscale")
        app.bundle_var.set(True)
        app._on_bundle_toggle()
        app.update()

        self.assertEqual(app.upscayl_frame.winfo_manager(), "pack")
        self.assertEqual(app.bundle_frame.winfo_manager(), "pack")
        self.assertLessEqual(
            app.footer_frame.winfo_y() + app.footer_frame.winfo_height(),
            WINDOW_HEIGHT,
            "All widgets must fit inside fixed 340x320 window",
        )
        self.assertLessEqual(
            app.upscayl_frame.winfo_y() + app.upscayl_frame.winfo_height(),
            app.bundle_frame.winfo_y(),
            "Upscayl row must not overlap bundle row",
        )

        app.destroy()

    def test_keyboard_navigation_arrows_and_enter(self):
        app = SizeWizApp(initial_files=[str(self.f1), str(self.f2)])
        app._apply_mode("downscale")
        app.bundle_var.set(False)
        app._on_bundle_toggle()
        app._focus_control("mode")
        app.update()

        # 1. Mode switch with Left / Right arrows
        self.assertEqual(app._focused_control, "mode")
        self.assertEqual(app.mode_switch.get(), "Downscale")
        app._on_key_right()
        self.assertEqual(app.mode_switch.get(), "Upscale")
        self.assertEqual(app.upscayl_frame.winfo_manager(), "pack")

        app._on_key_left()
        self.assertEqual(app.mode_switch.get(), "Downscale")
        self.assertEqual(app.upscayl_frame.winfo_manager(), "")

        # Switch back to Upscale for full row traversal
        app._on_key_right()
        self.assertEqual(app.mode_switch.get(), "Upscale")

        # 2. Enter steps: mode -> width -> height -> Resize
        app._on_key_enter()
        self.assertEqual(app._focused_control, "width")
        self.assertTrue(app.width_entry.is_all_selected())

        # Right / Left arrows between width and height when all-selected
        app._on_key_right()
        self.assertEqual(app._focused_control, "height")
        app._on_key_left()
        self.assertEqual(app._focused_control, "width")

        # Enter from width -> height, then Enter from height -> resize
        app._on_key_enter()
        self.assertEqual(app._focused_control, "height")
        with patch.object(app, "_on_resize_click") as mock_resize:
            app._on_key_enter()
            mock_resize.assert_called_once()

        # 3. Vertical Down / Up traversal across upscayl, bundle, resize
        app._focus_control("width")
        app._on_key_down()
        self.assertEqual(app._focused_control, "upscayl")
        initial_upscayl = app.upscayl_var.get()
        app._on_key_enter()
        self.assertEqual(app.upscayl_var.get(), not initial_upscayl)

        app._on_key_down()
        self.assertEqual(app._focused_control, "bundle")
        app._on_key_space()
        self.assertTrue(app.bundle_var.get())
        self.assertEqual(app.bundle_folder_entry.winfo_manager(), "pack")

        # Right into bundle folder entry, Left back to bundle
        app._on_key_right()
        self.assertEqual(app._focused_control, "bundle_folder")
        app._on_key_left()
        self.assertEqual(app._focused_control, "bundle")

        app._on_key_down()
        self.assertEqual(app._focused_control, "resize")
        with patch.object(app, "_on_resize_click") as mock_resize:
            app._on_key_enter()
            mock_resize.assert_called_once()

        # Up back through bundle -> upscayl -> width
        app._on_key_up()
        self.assertEqual(app._focused_control, "bundle")
        app._on_key_up()
        self.assertEqual(app._focused_control, "upscayl")
        app._on_key_up()
        self.assertEqual(app._focused_control, "width")

        # Switching to Downscale skips upscayl row cleanly
        app._on_key_up()
        self.assertEqual(app._focused_control, "mode")
        app._on_key_left()
        app._on_key_down()  # width
        app._on_key_down()  # bundle (upscayl skipped)
        self.assertEqual(app._focused_control, "bundle")

        app.destroy()

    def test_focus_outlines_only_visible_for_keyboard(self):
        app = SizeWizApp(initial_files=[str(self.f1), str(self.f2)])
        app.update()

        # On initial launch, keyboard_nav_active must be False -> no blue borders anywhere
        self.assertFalse(app._keyboard_nav_active)
        self.assertEqual(app.mode_focus_frame.cget("border_color"), app._unfocused_mode_border)
        self.assertEqual(app.width_entry.cget("border_color"), ("gray70", "#3a3a3a"))
        self.assertEqual(app.resize_button.cget("border_width"), 0)

        # Mouse interactions keep blue borders hidden
        app.mode_switch.set("Upscale")
        app._on_mode_change("Upscale")
        self.assertFalse(app._keyboard_nav_active)
        self.assertEqual(app.mode_focus_frame.cget("border_color"), app._unfocused_mode_border)

        app._on_widget_focus("width")
        self.assertFalse(app._keyboard_nav_active)
        self.assertEqual(app.width_entry.cget("border_color"), ("gray70", "#3a3a3a"))

        app._on_upscayl_toggle()
        self.assertFalse(app._keyboard_nav_active)

        # Keyboard navigation enables blue border on active control
        app._on_key_down()  # moves from upscayl -> bundle
        self.assertTrue(app._keyboard_nav_active)
        self.assertEqual(app._focused_control, "bundle")
        self.assertEqual(app.bundle_checkbox.cget("border_color"), ("#3b8ed0", "#1f6aa5"))

        app._on_key_up()  # upscayl
        app._on_key_up()  # width
        self.assertEqual(app._focused_control, "width")
        self.assertEqual(app.width_entry.cget("border_color"), ("#3b8ed0", "#1f6aa5"))

        # Mouse click clears keyboard focus outlines immediately
        app._on_mouse_interaction()
        self.assertFalse(app._keyboard_nav_active)
        self.assertEqual(app.width_entry.cget("border_color"), ("gray70", "#3a3a3a"))
        self.assertEqual(app.mode_focus_frame.cget("border_color"), app._unfocused_mode_border)

        app.destroy()

if __name__ == "__main__":
    unittest.main()
