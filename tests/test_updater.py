import unittest
from core.updater import (
    is_version_newer,
    parse_version_tuple,
    find_installer_asset,
    ReleaseInfo
)

class TestUpdater(unittest.TestCase):
    def test_version_tuple_parsing(self):
        self.assertEqual(parse_version_tuple("v1.0.0"), (1, 0, 0))
        self.assertEqual(parse_version_tuple("1.2.3"), (1, 2, 3))
        self.assertEqual(parse_version_tuple("v2"), (2,))
        self.assertEqual(parse_version_tuple("alpha"), (0,))

    def test_version_newer_comparisons(self):
        self.assertTrue(is_version_newer("1.1.0", "1.0.0"))
        self.assertTrue(is_version_newer("v2.0.0", "1.9.9"))
        self.assertTrue(is_version_newer("1.0.1", "1.0.0"))
        self.assertFalse(is_version_newer("1.0.0", "1.0.0"))
        self.assertFalse(is_version_newer("1.0.0", "1.1.0"))
        self.assertFalse(is_version_newer("0.9.0", "1.0.0"))

    def test_find_installer_asset(self):
        assets = [
            {"name": "source.zip", "browser_download_url": "https://example.com/source.zip"},
            {"name": "SizeWiz_v1_Setup.exe", "browser_download_url": "https://example.com/SizeWiz_v1_Setup.exe"},
            {"name": "SizeWiz_v1_Portable.zip", "browser_download_url": "https://example.com/portable.zip"}
        ]
        name, url = find_installer_asset(assets)
        self.assertEqual(name, "SizeWiz_v1_Setup.exe")
        self.assertEqual(url, "https://example.com/SizeWiz_v1_Setup.exe")

    def test_find_installer_asset_generic(self):
        assets = [
            {"name": "Custom_Setup.exe", "browser_download_url": "https://example.com/Custom_Setup.exe"},
            {"name": "notes.txt", "browser_download_url": "https://example.com/notes.txt"}
        ]
        name, url = find_installer_asset(assets)
        self.assertEqual(name, "Custom_Setup.exe")
        self.assertEqual(url, "https://example.com/Custom_Setup.exe")

    def test_find_installer_asset_none(self):
        assets = [
            {"name": "notes.txt", "browser_download_url": "https://example.com/notes.txt"}
        ]
        name, url = find_installer_asset(assets)
        self.assertIsNone(name)
        self.assertIsNone(url)

if __name__ == "__main__":
    unittest.main()
