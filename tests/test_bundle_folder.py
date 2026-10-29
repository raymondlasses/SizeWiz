import unittest
import tempfile
import shutil
from pathlib import Path
from PIL import Image

from core.resizer import sanitize_folder_name, get_available_output_path, process_image

class TestBundleFolder(unittest.TestCase):
    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp())
        self.img = self.temp_dir / "sample.jpg"
        Image.new("RGB", (2500, 1500), color="blue").save(self.img)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_sanitize_folder_name(self):
        self.assertEqual(sanitize_folder_name("My Folder"), "My Folder")
        self.assertEqual(sanitize_folder_name("Folder:with/bad\\chars?"), "Folderwithbadchars")
        self.assertEqual(sanitize_folder_name("<>|*\""), "SizeWiz")
        self.assertEqual(sanitize_folder_name(""), "SizeWiz")
        self.assertEqual(sanitize_folder_name(None), "SizeWiz")
        self.assertEqual(sanitize_folder_name("..."), "SizeWiz")

    def test_custom_bundle_folder_path(self):
        out = get_available_output_path(
            self.img,
            mode="downscale",
            bundle_in_folder=True,
            bundle_folder_name="Web_Exports"
        )
        self.assertEqual(out.parent.name, "Web_Exports")
        self.assertEqual(out.name, "sample_down.jpg")

    def test_custom_bundle_folder_process(self):
        res = process_image(
            self.img,
            mode="downscale",
            target_w=1920,
            target_h=1080,
            bundle_in_folder=True,
            bundle_folder_name="Exports_2026"
        )
        self.assertEqual(res.status, "resized")
        self.assertTrue(res.output_path.exists())
        self.assertEqual(res.output_path.parent.name, "Exports_2026")

if __name__ == "__main__":
    unittest.main()
