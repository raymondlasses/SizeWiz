import os
import re
import subprocess
import sys
import tempfile
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional, Tuple, NamedTuple, Any

from core.upscayl import UpscaylRuntime, UpscaylError, detect_local_upscayl

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".avif"}

class ResizeResult(NamedTuple):
    source_path: Path
    output_path: Optional[Path]
    status: str  # "resized", "skipped", "error"
    orig_size: Tuple[int, int]
    new_size: Optional[Tuple[int, int]]
    error_message: Optional[str] = None


class BaseResizerEngine(ABC):
    @abstractmethod
    def resize(self, image: Any, target_size: Tuple[int, int], mode: str = "downscale") -> Any:
        """Resize the given PIL Image to the target size."""
        pass


class LanczosResizerEngine(BaseResizerEngine):
    """
    Adaptive high-precision resampling engine:
    - Downscale: Lanczos (8-tap sinc filter for maximum anti-aliasing and sharpness)
    - Upscale: Bicubic (smooth, natural expansion without ringing artifacts, 2x faster)
    """
    def resize(self, image: Any, target_size: Tuple[int, int], mode: str = "downscale") -> Any:
        from PIL import Image
        filter_type = Image.Resampling.BICUBIC if mode == "upscale" else Image.Resampling.LANCZOS
        return image.resize(target_size, filter_type)


def _apply_tone_preserving_blend(
    ai_img: Any,
    orig_img: Any,
    target_size: Tuple[int, int],
    ai_strength: float = 0.80,
) -> Any:
    """
    Preserves the original image's low-frequency brightness, contrast, and color
    tone while keeping AI-reconstructed high-frequency detail, then gently blends
    with smooth Bicubic output to avoid harsh GAN over-sharpening.
    """
    from PIL import Image, ImageFilter, ImageMath

    strength = max(0.0, min(1.0, float(ai_strength)))
    bicubic = orig_img.resize(target_size, Image.Resampling.BICUBIC)

    has_alpha = ai_img.mode == "RGBA"
    ai_alpha = ai_img.getchannel("A") if has_alpha else None

    ai_rgb = ai_img.convert("RGB")
    bicubic_rgb = bicubic.convert("RGB")

    blur_radius = max(4.0, min(16.0, min(target_size) / 64.0))
    ai_low = ai_rgb.filter(ImageFilter.GaussianBlur(radius=blur_radius))
    base_low = bicubic_rgb.filter(ImageFilter.GaussianBlur(radius=blur_radius))

    locked_bands = [
        ImageMath.lambda_eval(
            lambda d: d["convert"](
                d["max"](
                    d["min"](
                        d["float"](d["a"]) + d["float"](d["bl"]) - d["float"](d["al"]),
                        255,
                    ),
                    0,
                ),
                "L",
            ),
            a=ca,
            al=cal,
            bl=cbl,
        )
        for ca, cal, cbl in zip(ai_rgb.split(), ai_low.split(), base_low.split())
    ]
    tone_locked = Image.merge("RGB", locked_bands)
    blended = Image.blend(bicubic_rgb, tone_locked, strength)

    if has_alpha and ai_alpha is not None:
        blended = blended.convert("RGBA")
        blended.putalpha(ai_alpha)

    return blended


class AIResizerEngine(BaseResizerEngine):
    """Local Upscayl NCNN super-resolution upscaler with exact target-dimension fit."""

    def __init__(
        self,
        runtime: Optional[UpscaylRuntime] = None,
        model_path: Optional[str] = None,
        tile_size: int = 0,
        timeout: int = 180,
        ai_strength: float = 0.80,
    ):
        self.runtime = runtime
        self.model_path = model_path
        self.tile_size = tile_size
        self.timeout = timeout
        self.ai_strength = ai_strength

    def resize(self, image: Any, target_size: Tuple[int, int], mode: str = "downscale") -> Any:
        if mode != "upscale":
            return LanczosResizerEngine().resize(image, target_size, mode=mode)

        from PIL import Image

        rt = self.runtime or detect_local_upscayl()
        if rt is None:
            raise UpscaylError("Upscayl AI runtime is not installed.")

        if "models" not in str(rt.models_dir):
            raise UpscaylError(
                f"Upscayl models directory must contain 'models': {rt.models_dir}"
            )

        with tempfile.TemporaryDirectory(prefix="sizewiz_ai_") as tmpdir:
            tmp_path = Path(tmpdir)
            in_path = tmp_path / "input.png"
            out_path = tmp_path / "output.png"

            prep_img = image
            if prep_img.mode not in ("RGB", "RGBA"):
                has_alpha = ("A" in prep_img.getbands()) or (
                    prep_img.mode == "P" and "transparency" in prep_img.info
                )
                prep_img = prep_img.convert("RGBA" if has_alpha else "RGB")
            prep_img.save(in_path, format="PNG", compress_level=1)

            cmd = [
                str(rt.binary_path),
                "-i",
                str(in_path),
                "-o",
                str(out_path),
                "-s",
                "4",
                "-m",
                str(rt.models_dir),
                "-n",
                rt.model_name,
                "-f",
                "png",
                "-t",
                str(self.tile_size),
            ]
            creationflags = (
                getattr(subprocess, "CREATE_NO_WINDOW", 0)
                if sys.platform == "win32"
                else 0
            )

            try:
                proc = subprocess.run(
                    cmd,
                    cwd=str(rt.binary_path.parent),
                    capture_output=True,
                    text=True,
                    timeout=self.timeout,
                    creationflags=creationflags,
                )
            except subprocess.TimeoutExpired as exc:
                raise UpscaylError(f"Upscayl AI timed out after {self.timeout}s") from exc
            except OSError as exc:
                raise UpscaylError(f"Failed to launch Upscayl AI: {exc}") from exc

            if proc.returncode != 0 or not out_path.is_file():
                detail = (proc.stderr or proc.stdout or "").strip().splitlines()
                snippet = detail[-1] if detail else f"exit code {proc.returncode}"
                raise UpscaylError(f"Upscayl AI failed: {snippet}")

            with Image.open(out_path) as upscaled:
                upscaled.load()
                result = upscaled.copy()

        if result.size != target_size:
            resample = (
                Image.Resampling.LANCZOS
                if result.size[0] >= target_size[0] and result.size[1] >= target_size[1]
                else Image.Resampling.BICUBIC
            )
            result = result.resize(target_size, resample)

        return _apply_tone_preserving_blend(
            result, image, target_size, ai_strength=self.ai_strength
        )


def calculate_target_dimensions(
    orig_w: int,
    orig_h: int,
    mode: str,
    target_w: Optional[int],
    target_h: Optional[int]
) -> Optional[Tuple[int, int]]:
    """
    Calculates the new dimensions while strictly preserving aspect ratio.
    Returns None if the image already satisfies the constraints (skip conversion).
    """
    if orig_w <= 0 or orig_h <= 0:
        return None

    # Filter out empty or non-positive targets
    req_w = target_w if (target_w is not None and target_w > 0) else None
    req_h = target_h if (target_h is not None and target_h > 0) else None

    if req_w is None and req_h is None:
        return None

    if mode == "downscale":
        # Check if already within limits
        w_ok = (req_w is None) or (orig_w <= req_w)
        h_ok = (req_h is None) or (orig_h <= req_h)
        if w_ok and h_ok:
            return None  # Already obeys max dimensions!

        # Scale down to fit within bounding box
        scales = []
        if req_w is not None:
            scales.append(req_w / orig_w)
        if req_h is not None:
            scales.append(req_h / orig_h)
        
        s = min(scales)
        new_w = max(1, round(orig_w * s))
        new_h = max(1, round(orig_h * s))

        # Precision guard to ensure neither dimension exceeds limit due to rounding
        if req_w is not None and new_w > req_w:
            new_w = req_w
            new_h = max(1, round(orig_h * (req_w / orig_w)))
        if req_h is not None and new_h > req_h:
            new_h = req_h
            new_w = max(1, round(orig_w * (req_h / orig_h)))

        return new_w, new_h

    elif mode == "upscale":
        # Check if already meets or exceeds minimums
        w_ok = (req_w is None) or (orig_w >= req_w)
        h_ok = (req_h is None) or (orig_h >= req_h)
        if w_ok and h_ok:
            return None  # Already obeys min dimensions!

        # Scale up to satisfy both minimums
        scales = []
        if req_w is not None:
            scales.append(req_w / orig_w)
        if req_h is not None:
            scales.append(req_h / orig_h)

        s = max(scales)
        new_w = max(1, round(orig_w * s))
        new_h = max(1, round(orig_h * s))

        # Guard to ensure both minimums are satisfied
        if req_w is not None and new_w < req_w:
            new_w = req_w
        if req_h is not None and new_h < req_h:
            new_h = req_h

        return new_w, new_h

    return None


def sanitize_folder_name(name: Optional[str]) -> str:
    """Sanitizes folder name by stripping characters prohibited on Windows filesystems."""
    if not name:
        return "SizeWiz"
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', str(name)).strip(". ")
    return cleaned if cleaned else "SizeWiz"


def get_available_output_path(
    source_path: Path,
    mode: str,
    bundle_in_folder: bool,
    bundle_folder_name: str = "SizeWiz"
) -> Path:
    """
    Generates a unique destination path adhering to naming rules and collision counters.
    Example:
      photo.png -> photo_down.png
      If photo_down.png exists -> photo_down_1.png -> photo_down_2.png
    """
    suffix_tag = "down" if mode == "downscale" else "upsc"
    clean_folder = sanitize_folder_name(bundle_folder_name)
    parent_dir = source_path.parent / clean_folder if bundle_in_folder else source_path.parent
    parent_dir.mkdir(parents=True, exist_ok=True)

    stem = source_path.stem
    ext = source_path.suffix

    candidate = parent_dir / f"{stem}_{suffix_tag}{ext}"
    if not candidate.exists():
        return candidate

    counter = 1
    while True:
        candidate = parent_dir / f"{stem}_{suffix_tag}_{counter}{ext}"
        if not candidate.exists():
            return candidate
        counter += 1


def process_image(
    source_path: Path,
    mode: str,
    target_w: Optional[int],
    target_h: Optional[int],
    bundle_in_folder: bool = False,
    bundle_folder_name: str = "SizeWiz",
    engine: Optional[BaseResizerEngine] = None
) -> ResizeResult:
    """Processes a single image file."""
    if engine is None:
        engine = LanczosResizerEngine()

    source_path = Path(source_path)
    if not source_path.is_file():
        return ResizeResult(source_path, None, "error", (0, 0), None, "File does not exist")

    if source_path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        return ResizeResult(
            source_path, None, "error", (0, 0), None,
            f"Unsupported format {source_path.suffix}"
        )

    try:
        from PIL import Image, ImageOps
        with Image.open(source_path) as img:
            # Handle orientation from EXIF metadata (e.g. phone camera photos)
            img = ImageOps.exif_transpose(img)
            orig_size = img.size

            target_size = calculate_target_dimensions(
                orig_size[0], orig_size[1], mode, target_w, target_h
            )

            # If image already obeys dimensions, skip without saving
            if target_size is None:
                return ResizeResult(source_path, None, "skipped", orig_size, None)

            # Perform the resize
            resized_img = engine.resize(img, target_size, mode=mode)

            output_path = get_available_output_path(
                source_path, mode, bundle_in_folder, bundle_folder_name
            )

            # Preserve format and metadata
            ext = source_path.suffix.lower()
            save_kwargs = {}
            exif = img.info.get("exif")
            if exif:
                save_kwargs["exif"] = exif

            if ext in {".jpg", ".jpeg"}:
                save_kwargs.update({"quality": 95})
                if resized_img.mode in ("RGBA", "LA", "P"):
                    # Flatten alpha onto pure white background for JPEG
                    bg = Image.new("RGB", resized_img.size, (255, 255, 255))
                    alpha = resized_img.convert("RGBA").split()[-1]
                    bg.paste(resized_img, mask=alpha)
                    resized_img = bg
                elif resized_img.mode != "RGB":
                    resized_img = resized_img.convert("RGB")
            elif ext == ".png":
                # Standard fast zlib compression (lossless, up to 6x faster than exhaustive optimize=True)
                save_kwargs.update({"compress_level": 6})
            elif ext == ".webp":
                # Method 4 provides optimal balance of visual fidelity and high-speed encoding
                save_kwargs.update({"quality": 95, "method": 4})
            elif ext == ".avif":
                save_kwargs.update({"quality": 95})

            resized_img.save(output_path, **save_kwargs)
            return ResizeResult(source_path, output_path, "resized", orig_size, target_size)

    except Exception as e:
        return ResizeResult(source_path, None, "error", (0, 0), None, str(e))
