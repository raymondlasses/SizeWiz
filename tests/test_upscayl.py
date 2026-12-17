import io
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image, ImageDraw

from core.resizer import AIResizerEngine, _apply_tone_preserving_blend, process_image
from core.upscayl import (
    DEFAULT_MODEL_NAME,
    UPSCAYL_ASSET_URLS,
    UpscaylDownloadError,
    UpscaylError,
    UpscaylRuntime,
    detect_local_upscayl,
    download_upscayl_runtime,
    ensure_upscayl_runtime,
)


class _FakeResponse:
    def __init__(self, data: bytes):
        self._buf = io.BytesIO(data)

    def read(self, size: int = -1) -> bytes:
        return self._buf.read(size)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class TestUpscayl(unittest.TestCase):
    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _populate_cache(self, root: Path, model: str = DEFAULT_MODEL_NAME):
        (root / "bin").mkdir(parents=True, exist_ok=True)
        (root / "models").mkdir(parents=True, exist_ok=True)
        (root / "bin" / "upscayl-bin.exe").write_bytes(b"exe")
        (root / "bin" / "vcomp140.dll").write_bytes(b"dll")
        (root / "models" / f"{model}.bin").write_bytes(b"weights")
        (root / "models" / f"{model}.param").write_bytes(b"param")

    def test_detect_local_upscayl_none_when_missing(self):
        cache_dir = self.temp_dir / "empty_cache"
        sys_dir = self.temp_dir / "empty_sys"
        self.assertIsNone(
            detect_local_upscayl(cache_dir=cache_dir, system_candidates=[sys_dir])
        )

    def test_detect_local_upscayl_finds_cache(self):
        cache_dir = self.temp_dir / "cache"
        self._populate_cache(cache_dir)
        rt = detect_local_upscayl(cache_dir=cache_dir, system_candidates=[])
        self.assertIsNotNone(rt)
        self.assertEqual(rt.source, "cache")
        self.assertEqual(rt.model_name, DEFAULT_MODEL_NAME)
        self.assertEqual(rt.binary_path, cache_dir / "bin" / "upscayl-bin.exe")
        self.assertEqual(rt.models_dir, cache_dir / "models")

        # Missing vcomp140.dll invalidates cache runtime
        (cache_dir / "bin" / "vcomp140.dll").unlink()
        self.assertIsNone(detect_local_upscayl(cache_dir=cache_dir, system_candidates=[]))

    def test_detect_local_upscayl_requires_default_model_in_cache(self):
        self.assertEqual(DEFAULT_MODEL_NAME, "4xLSDIRCompactC3")
        cache_dir = self.temp_dir / "old_cache"
        self._populate_cache(cache_dir, model="upscayl-lite-4x")
        self.assertIsNone(detect_local_upscayl(cache_dir=cache_dir, system_candidates=[]))

    def test_detect_local_upscayl_finds_system_with_fallback_model(self):
        cache_dir = self.temp_dir / "missing_cache"
        sys_res = self.temp_dir / "Upscayl" / "resources"
        (sys_res / "bin").mkdir(parents=True, exist_ok=True)
        (sys_res / "models").mkdir(parents=True, exist_ok=True)
        (sys_res / "bin" / "upscayl-bin.exe").write_bytes(b"exe")
        (sys_res / "models" / "upscayl-standard-4x.bin").write_bytes(b"weights")
        (sys_res / "models" / "upscayl-standard-4x.param").write_bytes(b"param")

        rt = detect_local_upscayl(cache_dir=cache_dir, system_candidates=[sys_res])
        self.assertIsNotNone(rt)
        self.assertEqual(rt.source, "system")
        self.assertEqual(rt.model_name, "upscayl-standard-4x")

    def test_download_upscayl_runtime_atomic_and_progress(self):
        cache_dir = self.temp_dir / "dl_cache"
        progress_events = []

        def fake_urlopen(req, timeout=30):
            return _FakeResponse(b"x" * 2048)

        with patch("core.upscayl.urllib.request.urlopen", side_effect=fake_urlopen):
            rt = download_upscayl_runtime(
                cache_dir=cache_dir,
                progress_callback=lambda pct, msg: progress_events.append((pct, msg)),
            )

        self.assertEqual(rt.source, "cache")
        self.assertEqual(rt.model_name, DEFAULT_MODEL_NAME)
        for rel_path, _, _ in UPSCAYL_ASSET_URLS:
            target = cache_dir / rel_path
            self.assertTrue(target.is_file())
            self.assertGreater(target.stat().st_size, 0)
            self.assertFalse(target.with_suffix(target.suffix + ".part").exists())

        self.assertTrue(progress_events)
        pcts = [p for p, _ in progress_events]
        self.assertEqual(pcts, sorted(pcts))
        self.assertEqual(pcts[-1], 100.0)

    def test_download_upscayl_runtime_cleans_part_on_error(self):
        cache_dir = self.temp_dir / "dl_fail"
        with patch(
            "core.upscayl.urllib.request.urlopen",
            side_effect=OSError("network unreachable"),
        ):
            with self.assertRaises(UpscaylDownloadError):
                download_upscayl_runtime(cache_dir=cache_dir)

        for rel_path, _, _ in UPSCAYL_ASSET_URLS:
            target = cache_dir / rel_path
            self.assertFalse(target.exists())
            self.assertFalse(target.with_suffix(target.suffix + ".part").exists())

    def test_ensure_upscayl_runtime_skips_download_when_detected(self):
        cache_dir = self.temp_dir / "cached"
        self._populate_cache(cache_dir)
        with patch("core.upscayl.download_upscayl_runtime") as mock_dl:
            rt = ensure_upscayl_runtime(cache_dir=cache_dir)
        mock_dl.assert_not_called()
        self.assertEqual(rt.source, "cache")

    def test_ai_resizer_engine_downscale_delegates_without_subprocess(self):
        cache_dir = self.temp_dir / "rt"
        self._populate_cache(cache_dir)
        rt = detect_local_upscayl(cache_dir=cache_dir, system_candidates=[])
        engine = AIResizerEngine(runtime=rt)
        img = Image.new("RGB", (400, 200), color="blue")

        with patch("core.resizer.subprocess.run") as mock_run:
            out = engine.resize(img, (200, 100), mode="downscale")

        mock_run.assert_not_called()
        self.assertEqual(out.size, (200, 100))

    def test_ai_resizer_engine_upscale_invokes_cli_and_fits_exact_target(self):
        cache_dir = self.temp_dir / "rt_up"
        self._populate_cache(cache_dir)
        rt = detect_local_upscayl(cache_dir=cache_dir, system_candidates=[])
        engine = AIResizerEngine(runtime=rt)
        src = Image.new("RGBA", (100, 100), color=(255, 0, 0, 128))
        captured = {}

        class _Proc:
            returncode = 0
            stdout = ""
            stderr = ""

        def fake_run(cmd, cwd=None, capture_output=True, text=True, timeout=180, creationflags=0):
            captured["cmd"] = cmd
            captured["cwd"] = cwd
            out_idx = cmd.index("-o") + 1
            out_file = Path(cmd[out_idx])
            Image.new("RGBA", (400, 400), color=(0, 255, 0, 128)).save(out_file, "PNG")
            return _Proc()

        with patch("core.resizer.subprocess.run", side_effect=fake_run):
            out = engine.resize(src, (250, 250), mode="upscale")

        cmd = captured["cmd"]
        self.assertEqual(cmd[0], str(rt.binary_path))
        self.assertEqual(captured["cwd"], str(rt.binary_path.parent))
        self.assertIn("-s", cmd)
        self.assertEqual(cmd[cmd.index("-s") + 1], "4")
        self.assertEqual(cmd[cmd.index("-m") + 1], str(rt.models_dir))
        self.assertEqual(cmd[cmd.index("-n") + 1], rt.model_name)
        self.assertEqual(cmd[cmd.index("-f") + 1], "png")
        self.assertEqual(cmd[cmd.index("-t") + 1], "0")
        self.assertEqual(out.size, (250, 250))
        self.assertEqual(out.mode, "RGBA")

    def test_ai_resizer_engine_raises_on_vulkan_failure(self):
        rt = UpscaylRuntime(
            binary_path=self.temp_dir / "bin" / "upscayl-bin.exe",
            models_dir=self.temp_dir / "models",
            model_name=DEFAULT_MODEL_NAME,
            source="cache",
        )
        engine = AIResizerEngine(runtime=rt)
        src = Image.new("RGB", (64, 64), color="red")

        class _FailProc:
            returncode = 255
            stdout = ""
            stderr = "vkCreateInstance failed -9"

        with patch("core.resizer.subprocess.run", return_value=_FailProc()):
            with self.assertRaises(UpscaylError) as ctx:
                engine.resize(src, (256, 256), mode="upscale")
        self.assertIn("vkCreateInstance failed -9", str(ctx.exception))

    def test_process_image_with_ai_engine_formats(self):
        cache_dir = self.temp_dir / "rt_fmt"
        self._populate_cache(cache_dir)
        rt = detect_local_upscayl(cache_dir=cache_dir, system_candidates=[])
        engine = AIResizerEngine(runtime=rt)

        class _Proc:
            returncode = 0
            stdout = ""
            stderr = ""

        def fake_run(cmd, **kwargs):
            out_file = Path(cmd[cmd.index("-o") + 1])
            Image.new("RGBA", (400, 400), color=(20, 40, 60, 200)).save(out_file, "PNG")
            return _Proc()

        for ext in (".png", ".jpg", ".avif"):
            src_path = self.temp_dir / f"small{ext}"
            img = Image.new("RGB", (100, 100), color=(10, 20, 30))
            if ext == ".avif":
                img.save(src_path, "AVIF")
            else:
                img.save(src_path)

            with patch("core.resizer.subprocess.run", side_effect=fake_run):
                res = process_image(src_path, "upscale", 300, 300, engine=engine)

            self.assertEqual(res.status, "resized", f"Failed on {ext}: {res.error_message}")
            self.assertEqual(res.new_size, (300, 300))
            self.assertTrue(res.output_path.exists())
            with Image.open(res.output_path) as out_img:
                self.assertEqual(out_img.size, (300, 300))

    def test_tone_preserving_blend_prevents_contrast_shift_and_keeps_alpha(self):
        # Original mid-gray image
        orig = Image.new("RGBA", (64, 64), color=(128, 128, 128, 200))
        # Simulate an over-contrasty/shifted AI output (+50 brightness shift) with a sharp 2px detail line
        ai_img = Image.new("RGBA", (256, 256), color=(178, 178, 178, 200))
        draw = ImageDraw.Draw(ai_img)
        draw.rectangle((127, 120, 128, 136), fill=(138, 138, 138, 200))

        blended = _apply_tone_preserving_blend(ai_img, orig, (256, 256), ai_strength=0.80)
        self.assertEqual(blended.size, (256, 256))
        self.assertEqual(blended.mode, "RGBA")

        # Background brightness should stay close to original 128 rather than shifted 178
        bg_r, bg_g, bg_b, bg_a = blended.getpixel((10, 10))
        self.assertAlmostEqual(bg_r, 128, delta=4)
        self.assertAlmostEqual(bg_g, 128, delta=4)
        self.assertAlmostEqual(bg_b, 128, delta=4)
        self.assertEqual(bg_a, 200)

        # High-frequency 2px detail line must remain significantly darker than background
        inner_r, _, _, _ = blended.getpixel((127, 128))
        self.assertLess(inner_r, bg_r - 15)


if __name__ == "__main__":
    unittest.main()
