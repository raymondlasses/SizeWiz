import unittest
import tempfile
import shutil
from pathlib import Path
from PIL import Image

from gui.app import SizeWizApp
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

if __name__ == "__main__":
    unittest.main()
