import os
import urllib.request
from pathlib import Path
from typing import Callable, List, NamedTuple, Optional, Tuple


class UpscaylError(RuntimeError):
    """Raised when the Upscayl AI binary or runtime fails."""


class UpscaylDownloadError(UpscaylError):
    """Raised when downloading Upscayl runtime assets fails."""


class UpscaylRuntime(NamedTuple):
    binary_path: Path
    models_dir: Path
    model_name: str
    source: str  # "cache" or "system"


DEFAULT_MODEL_NAME = "4xLSDIRCompactC3"
SYSTEM_MODEL_NAMES = (
    "4xLSDIRCompactC3",
    "high-fidelity-4x",
    "ultramix-balanced-4x",
    "upscayl-standard-4x",
    "upscayl-lite-4x",
)
FALLBACK_MODEL_NAMES = SYSTEM_MODEL_NAMES

UPSCAYL_ASSET_URLS: Tuple[Tuple[str, str, int], ...] = (
    (
        "bin/upscayl-bin.exe",
        "https://raw.githubusercontent.com/upscayl/upscayl/main/resources/win/bin/upscayl-bin.exe",
        6467072,
    ),
    (
        "bin/vcomp140.dll",
        "https://raw.githubusercontent.com/upscayl/upscayl/main/resources/win/bin/vcomp140.dll",
        196688,
    ),
    (
        "models/4xLSDIRCompactC3.bin",
        "https://raw.githubusercontent.com/upscayl/custom-models/main/models/4xLSDIRCompactC3.bin",
        1247368,
    ),
    (
        "models/4xLSDIRCompactC3.param",
        "https://raw.githubusercontent.com/upscayl/custom-models/main/models/4xLSDIRCompactC3.param",
        2767,
    ),
)


def get_ai_cache_dir() -> Path:
    """Returns SizeWiz's local AI runtime cache directory (%APPDATA%\\SizeWiz\\ai)."""
    app_data = os.environ.get("APPDATA")
    if app_data:
        base_dir = Path(app_data) / "SizeWiz" / "ai"
    else:
        base_dir = Path.home() / ".sizewiz" / "ai"
    base_dir.mkdir(parents=True, exist_ok=True)
    return base_dir


def _is_nonempty_file(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def _has_valid_model(models_dir: Path, model_name: str) -> bool:
    """Checks that both .bin and .param files exist and are non-empty."""
    return _is_nonempty_file(models_dir / f"{model_name}.bin") and _is_nonempty_file(
        models_dir / f"{model_name}.param"
    )


def _find_model_in_dir(models_dir: Path) -> Optional[str]:
    """Returns the preferred available model name in models_dir, or None."""
    if not models_dir.is_dir():
        return None
    for name in SYSTEM_MODEL_NAMES:
        if _has_valid_model(models_dir, name):
            return name
    return None


def get_system_upscayl_candidates() -> List[Path]:
    """Returns standard Windows Upscayl Desktop resource directories."""
    candidates: List[Path] = []
    for env_var, suffix in (
        ("LOCALAPPDATA", ("Programs", "Upscayl", "resources")),
        ("ProgramFiles", ("Upscayl", "resources")),
        ("ProgramFiles(x86)", ("Upscayl", "resources")),
    ):
        root = os.environ.get(env_var)
        if root:
            candidates.append(Path(root).joinpath(*suffix))
    return candidates


def detect_local_upscayl(
    cache_dir: Optional[Path] = None,
    system_candidates: Optional[List[Path]] = None,
) -> Optional[UpscaylRuntime]:
    """
    Detects an already-available Upscayl NCNN binary and model directory.
    Checks SizeWiz's local AI cache first, then standard Upscayl Desktop installations.
    """
    cache = Path(cache_dir) if cache_dir is not None else get_ai_cache_dir()
    cache_bin = cache / "bin" / "upscayl-bin.exe"
    cache_dll = cache / "bin" / "vcomp140.dll"
    cache_models = cache / "models"
    if _is_nonempty_file(cache_bin) and _is_nonempty_file(cache_dll):
        if _has_valid_model(cache_models, DEFAULT_MODEL_NAME):
            return UpscaylRuntime(
                binary_path=cache_bin,
                models_dir=cache_models,
                model_name=DEFAULT_MODEL_NAME,
                source="cache",
            )

    candidates = (
        system_candidates
        if system_candidates is not None
        else get_system_upscayl_candidates()
    )
    for res_dir in candidates:
        res_path = Path(res_dir)
        sys_bin = res_path / "bin" / "upscayl-bin.exe"
        sys_models = res_path / "models"
        if _is_nonempty_file(sys_bin):
            model_name = _find_model_in_dir(sys_models)
            if model_name:
                return UpscaylRuntime(
                    binary_path=sys_bin,
                    models_dir=sys_models,
                    model_name=model_name,
                    source="system",
                )

    return None


def download_upscayl_runtime(
    cache_dir: Optional[Path] = None,
    progress_callback: Optional[Callable[[float, str], None]] = None,
    timeout: float = 30.0,
    chunk_size: int = 65536,
) -> UpscaylRuntime:
    """
    Downloads the minimal Upscayl NCNN CLI binary, OpenMP runtime DLL, and
    upscayl-lite-4x model into cache_dir atomically.
    """
    cache = Path(cache_dir) if cache_dir is not None else get_ai_cache_dir()
    (cache / "bin").mkdir(parents=True, exist_ok=True)
    (cache / "models").mkdir(parents=True, exist_ok=True)

    missing_assets = [
        (rel_path, url, approx_size)
        for rel_path, url, approx_size in UPSCAYL_ASSET_URLS
        if not _is_nonempty_file(cache / rel_path)
    ]

    total_expected = sum(item[2] for item in missing_assets) or 1
    downloaded_total = 0

    for rel_path, url, approx_size in missing_assets:
        dest = cache / rel_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        part_path = dest.with_suffix(dest.suffix + ".part")

        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "SizeWiz-App"}
            )
            file_bytes = 0
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                with open(part_path, "wb") as f:
                    while True:
                        chunk = resp.read(chunk_size)
                        if not chunk:
                            break
                        f.write(chunk)
                        chunk_len = len(chunk)
                        file_bytes += chunk_len
                        downloaded_total += chunk_len
                        if progress_callback:
                            pct = min(99.0, (downloaded_total / total_expected) * 100.0)
                            progress_callback(pct, f"Downloading AI engine: {pct:.0f}%")

            if file_bytes <= 0:
                raise UpscaylDownloadError(f"Downloaded empty file for {rel_path}")

            os.replace(part_path, dest)
        except Exception as exc:
            try:
                if part_path.exists():
                    part_path.unlink()
            except OSError:
                pass
            if isinstance(exc, UpscaylDownloadError):
                raise
            raise UpscaylDownloadError(f"Failed to download {rel_path}: {exc}") from exc

    if progress_callback:
        progress_callback(100.0, "AI engine ready")

    return UpscaylRuntime(
        binary_path=cache / "bin" / "upscayl-bin.exe",
        models_dir=cache / "models",
        model_name=DEFAULT_MODEL_NAME,
        source="cache",
    )


def ensure_upscayl_runtime(
    cache_dir: Optional[Path] = None,
    progress_callback: Optional[Callable[[float, str], None]] = None,
) -> UpscaylRuntime:
    """Returns a local Upscayl runtime, downloading it on demand if missing."""
    runtime = detect_local_upscayl(cache_dir=cache_dir)
    if runtime is not None:
        return runtime
    return download_upscayl_runtime(
        cache_dir=cache_dir, progress_callback=progress_callback
    )
