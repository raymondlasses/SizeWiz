import unittest
import customtkinter as ctk
from gui.widgets import DimensionLabel

class TestLabelConsistency(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = ctk.CTk()
        cls.root.withdraw()

    @classmethod
    def tearDownClass(cls):
        try:
            cls.root.destroy()
        except Exception:
            pass

    def test_dimension_label_consistency(self):
        # Test Width label
        w_lbl = DimensionLabel(self.root, mode="downscale", dimension="Width (px)")
        w_lbl.pack()
        self.root.update()
        w_downscale_req = w_lbl.winfo_reqwidth()
        w_downscale_pfx = w_lbl.prefix_label.winfo_reqwidth()
        w_downscale_sfx = w_lbl.suffix_label.winfo_reqwidth()

        w_lbl.configure(text="Min Width (px)")
        self.root.update()
        w_upscale_req = w_lbl.winfo_reqwidth()
        w_upscale_pfx = w_lbl.prefix_label.winfo_reqwidth()
        w_upscale_sfx = w_lbl.suffix_label.winfo_reqwidth()

        self.assertEqual(w_downscale_req, w_upscale_req, "Total Width label length must remain identical")
        self.assertEqual(w_downscale_pfx, w_upscale_pfx, "Prefix width must remain identical")
        self.assertEqual(w_downscale_sfx, w_upscale_sfx, "Suffix width must remain identical")

        # Test Height label
        h_lbl = DimensionLabel(self.root, mode="downscale", dimension="Height (px)")
        h_lbl.pack()
        self.root.update()
        h_downscale_req = h_lbl.winfo_reqwidth()

        h_lbl.configure(text="Min Height (px)")
        self.root.update()
        h_upscale_req = h_lbl.winfo_reqwidth()

        self.assertEqual(h_downscale_req, h_upscale_req, "Total Height label length must remain identical")
        w_lbl.destroy()
        h_lbl.destroy()

if __name__ == "__main__":
    unittest.main()
