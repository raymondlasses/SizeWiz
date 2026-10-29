import os
import sys
import re
import json
import time
import urllib.request
import urllib.error
import subprocess
from pathlib import Path
from typing import Optional, NamedTuple, Callable, Tuple, List
from core.version import VERSION

GITHUB_REPO = "raymondlasses/SizeWiz"
RELEASES_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"

class ReleaseInfo(NamedTuple):
    tag_name: str
    version_str: str
    name: str
    body: str
    html_url: str
    asset_name: Optional[str]
    download_url: Optional[str]


def parse_version_tuple(ver_str: str) -> Tuple[int, ...]:
    """Extracts integer version components from strings like 'v1.0.0', 'v1', '1.2.3b'."""
    nums = re.findall(r"\d+", ver_str)
    return tuple(int(n) for n in nums) if nums else (0,)


def is_version_newer(latest_ver: str, current_ver: str) -> bool:
    """Returns True if latest_ver is strictly newer than current_ver."""
    try:
        from packaging import version
        return version.parse(latest_ver) > version.parse(current_ver)
    except Exception:
        # Fallback comparison by integer components with zero-padding
        t1 = parse_version_tuple(latest_ver)
        t2 = parse_version_tuple(current_ver)
        max_len = max(len(t1), len(t2))
        t1_pad = t1 + (0,) * (max_len - len(t1))
        t2_pad = t2 + (0,) * (max_len - len(t2))
        return t1_pad > t2_pad


def find_installer_asset(assets: List[dict]) -> Tuple[Optional[str], Optional[str]]:
    """
    Finds the setup installer executable in GitHub release assets.
    Prioritizes 'SizeWiz_*_Setup.exe', then any '*Setup*.exe', then any '.exe'.
    """
    for asset in assets:
        name = asset.get("name", "")
        if re.search(r"SizeWiz_.*Setup\.exe$", name, re.IGNORECASE):
            return name, asset.get("browser_download_url")

    for asset in assets:
        name = asset.get("name", "")
        if "setup" in name.lower() and name.lower().endswith(".exe"):
            return name, asset.get("browser_download_url")

    for asset in assets:
        name = asset.get("name", "")
        if name.lower().endswith(".exe"):
            return name, asset.get("browser_download_url")

    return None, None


def check_for_updates(
    current_version: str = VERSION,
    force: bool = False,
    timeout: float = 3.5
) -> Optional[ReleaseInfo]:
    """
    Queries GitHub API for the latest release.
    Returns ReleaseInfo if a newer release exists, otherwise None.
    Non-blocking, silent on network errors or rate limits.
    """
    try:
        req = urllib.request.Request(
            RELEASES_URL,
            headers={
                "User-Agent": "SizeWiz-App",
                "Accept": "application/vnd.github.v3+json"
            }
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return None
            data = json.loads(resp.read().decode("utf-8"))

        tag_name = data.get("tag_name", "").strip()
        if not tag_name:
            return None

        clean_ver = tag_name.lstrip("vV")
        if not is_version_newer(clean_ver, current_version.lstrip("vV")):
            return None

        asset_name, download_url = find_installer_asset(data.get("assets", []))

        return ReleaseInfo(
            tag_name=tag_name,
            version_str=clean_ver,
            name=data.get("name", tag_name),
            body=data.get("body", ""),
            html_url=data.get("html_url", f"https://github.com/{GITHUB_REPO}/releases"),
            asset_name=asset_name,
            download_url=download_url
        )
    except Exception:
        # Silently fail on offline, timeout, DNS error, or rate limits
        return None


def download_release_asset(
    download_url: str,
    dest_path: Optional[Path] = None,
    progress_callback: Optional[Callable[[float], None]] = None,
    chunk_size: int = 65536
) -> Path:
    """
    Downloads the release installer to a temporary file.
    Calls progress_callback with percentage (0.0 to 100.0).
    """
    if dest_path is None:
        import tempfile
        temp_dir = Path(tempfile.gettempdir())
        dest_path = temp_dir / "SizeWiz_Update_Setup.exe"

    req = urllib.request.Request(download_url, headers={"User-Agent": "SizeWiz-App"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        total_size = resp.headers.get("Content-Length")
        total_bytes = int(total_size) if total_size and total_size.isdigit() else 0
        downloaded = 0

        with open(dest_path, "wb") as f:
            while True:
                chunk = resp.read(chunk_size)
                if not chunk:
                    break
                f.write(chunk)
                downloaded += len(chunk)
                if total_bytes > 0 and progress_callback:
                    pct = min(100.0, (downloaded / total_bytes) * 100.0)
                    progress_callback(pct)

    if progress_callback:
        progress_callback(100.0)

    return dest_path


def launch_installer(installer_path: Path, current_app_dir: Optional[Path] = None):
    """
    Launches the downloaded installer executable in a detached process to overwrite
    the current installation cleanly.
    """
    args = [str(installer_path)]
    if current_app_dir:
        args.extend(["--update", str(current_app_dir)])

    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP

    subprocess.Popen(args, creationflags=flags, close_fds=True)
