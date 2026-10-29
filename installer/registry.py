import os
import sys
import winreg
from pathlib import Path
import ctypes
from core.version import VERSION

IMAGE_EXTENSIONS = [".jpg", ".jpeg", ".png", ".webp", ".avif"]
APPLIES_TO_FILTER = " OR ".join([f"System.FileExtension:={ext}" for ext in IMAGE_EXTENSIONS])

def notify_shell_associations_changed():
    """Notifies Windows Explorer that file associations have been updated."""
    try:
        SHCNE_ASSOCCHANGED = 0x08000000
        SHCNF_IDLIST = 0x0000
        ctypes.windll.shell32.SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, None, None)
    except Exception:
        pass

def create_shortcut(target_exe: Path, shortcut_path: Path, description: str = "SizeWiz Image Resizer"):
    icon_file = target_exe.parent / "icon.ico"
    if not icon_file.exists():
        icon_file = target_exe.parent / "assets" / "icon.ico"
    icon_loc = str(icon_file) if icon_file.exists() else str(target_exe)

    try:
        import win32com.client
        shell = win32com.client.Dispatch("WScript.Shell")
        shortcut = shell.CreateShortCut(str(shortcut_path))
        shortcut.TargetPath = str(target_exe)
        shortcut.WorkingDirectory = str(target_exe.parent)
        shortcut.Description = description
        shortcut.IconLocation = icon_loc
        shortcut.Save()
    except Exception:
        import subprocess
        ps_cmd = (
            f"$ws = New-Object -ComObject WScript.Shell; "
            f"$s = $ws.CreateShortcut('{str(shortcut_path)}'); "
            f"$s.TargetPath = '{str(target_exe)}'; "
            f"$s.WorkingDirectory = '{str(target_exe.parent)}'; "
            f"$s.IconLocation = '{icon_loc}'; "
            f"$s.Save()"
        )
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_cmd],
            check=False,
            creationflags=flags
        )

def safe_delete_value(key, val_name):
    try:
        winreg.DeleteValue(key, val_name)
    except OSError:
        pass

def register_open_with(target_exe: Path):
    """
    Registers SizeWiz in Windows HKCU registry for:
    1. Direct Right-Click Context Menu ("Resize with SizeWiz").
    2. Windows "Open with" recommended applications list.
    3. Multi-file selection handling (MultiSelectModel="Player").
    4. Windows SendTo shortcut.
    """
    exe_str = f'"{str(target_exe)}" "%1"'
    
    icon_file = target_exe.parent / "icon.ico"
    if not icon_file.exists():
        icon_file = target_exe.parent / "assets" / "icon.ico"
    
    if icon_file.exists():
        icon_str = f'"{str(icon_file)}"'
    else:
        icon_str = f'"{str(target_exe)}",0'

    # --- 1. Direct Context Menu for All Images via SystemFileAssociations ---
    sfa_shell_path = r"Software\Classes\SystemFileAssociations\image\shell\SizeWiz"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, sfa_shell_path) as key:
        winreg.SetValue(key, "", winreg.REG_SZ, "Resize with SizeWiz")
        winreg.SetValueEx(key, "Icon", 0, winreg.REG_SZ, icon_str)
        winreg.SetValueEx(key, "MultiSelectModel", 0, winreg.REG_SZ, "Player")

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{sfa_shell_path}\command") as key:
        winreg.SetValue(key, "", winreg.REG_SZ, exe_str)

    # --- 2. Direct Context Menu via *\shell with AQS Filter (Only shows on images) ---
    all_shell_path = r"Software\Classes\*\shell\SizeWiz"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, all_shell_path) as key:
        winreg.SetValue(key, "", winreg.REG_SZ, "Resize with SizeWiz")
        winreg.SetValueEx(key, "Icon", 0, winreg.REG_SZ, icon_str)
        winreg.SetValueEx(key, "AppliesTo", 0, winreg.REG_SZ, APPLIES_TO_FILTER)
        winreg.SetValueEx(key, "MultiSelectModel", 0, winreg.REG_SZ, "Player")

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{all_shell_path}\command") as key:
        winreg.SetValue(key, "", winreg.REG_SZ, exe_str)

    # --- 3. Applications Key (For Open With list and Default Programs) ---
    app_base = r"Software\Classes\Applications\SizeWiz.exe"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, app_base) as key:
        winreg.SetValueEx(key, "FriendlyAppName", 0, winreg.REG_SZ, "SizeWiz")

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{app_base}\DefaultIcon") as key:
        winreg.SetValue(key, "", winreg.REG_SZ, icon_str)

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{app_base}\shell\open") as key:
        winreg.SetValue(key, "", winreg.REG_SZ, "Resize with SizeWiz")
        winreg.SetValueEx(key, "MultiSelectModel", 0, winreg.REG_SZ, "Player")

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{app_base}\shell\open\command") as key:
        winreg.SetValue(key, "", winreg.REG_SZ, exe_str)

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{app_base}\SupportedTypes") as key:
        for ext in IMAGE_EXTENSIONS:
            winreg.SetValueEx(key, ext, 0, winreg.REG_SZ, "")

    # SystemFileAssociations OpenWithList
    sfa_owl_path = r"Software\Classes\SystemFileAssociations\image\OpenWithList\SizeWiz.exe"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, sfa_owl_path) as key:
        winreg.SetValue(key, "", winreg.REG_SZ, "")

    # --- 4. Per-Extension Registrations ---
    for ext in IMAGE_EXTENSIONS:
        ext_sfa_shell = rf"Software\Classes\SystemFileAssociations\{ext}\shell\SizeWiz"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, ext_sfa_shell) as key:
            winreg.SetValue(key, "", winreg.REG_SZ, "Resize with SizeWiz")
            winreg.SetValueEx(key, "Icon", 0, winreg.REG_SZ, icon_str)
            winreg.SetValueEx(key, "MultiSelectModel", 0, winreg.REG_SZ, "Player")

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{ext_sfa_shell}\command") as key:
            winreg.SetValue(key, "", winreg.REG_SZ, exe_str)

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{ext}\OpenWithProgids") as key:
            winreg.SetValueEx(key, "SizeWiz.Image", 0, winreg.REG_SZ, "")

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{ext}\OpenWithList\SizeWiz.exe") as key:
            winreg.SetValue(key, "", winreg.REG_SZ, "")

    # --- 5. SizeWiz.Image ProgID ---
    progid_path = r"Software\Classes\SizeWiz.Image"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, progid_path) as key:
        winreg.SetValue(key, "", winreg.REG_SZ, "SizeWiz Image File")
        winreg.SetValueEx(key, "FriendlyTypeName", 0, winreg.REG_SZ, "SizeWiz Image File")

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{progid_path}\DefaultIcon") as key:
        winreg.SetValue(key, "", winreg.REG_SZ, icon_str)

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{progid_path}\shell\open") as key:
        winreg.SetValue(key, "", winreg.REG_SZ, "Resize with SizeWiz")
        winreg.SetValueEx(key, "MultiSelectModel", 0, winreg.REG_SZ, "Player")

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{progid_path}\shell\open\command") as key:
        winreg.SetValue(key, "", winreg.REG_SZ, exe_str)

    # --- 6. SendTo Shortcut (Provides instant multi-file right-click target) ---
    try:
        sendto_dir = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "SendTo"
        if sendto_dir.exists():
            create_shortcut(target_exe, sendto_dir / "SizeWiz.lnk", description="Resize with SizeWiz")
    except Exception:
        pass

    notify_shell_associations_changed()

def register_uninstall_entry(target_dir: Path, target_exe: Path):
    """
    Adds SizeWiz to Windows 'Installed Apps' / 'Add or Remove Programs' in Control Panel / Settings.
    """
    icon_file = target_dir / "icon.ico"
    if not icon_file.exists():
        icon_file = target_dir / "assets" / "icon.ico"
    display_icon = f'"{str(icon_file)}"' if icon_file.exists() else f'"{str(target_exe)}",0'

    uninstall_key_path = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\SizeWiz"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, uninstall_key_path) as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, "SizeWiz")
        winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, VERSION)
        winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, "SizeWiz")
        winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(target_dir))
        winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, f'"{str(target_exe)}" --uninstall')
        winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, display_icon)
        winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)

def unregister_all():
    """Removes all SizeWiz registry entries cleanly."""
    def delete_key_tree(root, subkey):
        try:
            with winreg.OpenKey(root, subkey, 0, winreg.KEY_ALL_ACCESS) as k:
                while True:
                    try:
                        child = winreg.EnumKey(k, 0)
                        delete_key_tree(k, child)
                    except OSError:
                        break
            winreg.DeleteKey(root, subkey)
        except OSError:
            pass

    for ext in IMAGE_EXTENSIONS:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{ext}\OpenWithProgids", 0, winreg.KEY_SET_VALUE) as key:
                try:
                    winreg.DeleteValue(key, "SizeWiz.Image")
                except OSError:
                    pass
        except OSError:
            pass

        delete_key_tree(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{ext}\OpenWithList\SizeWiz.exe")
        delete_key_tree(winreg.HKEY_CURRENT_USER, rf"Software\Classes\SystemFileAssociations\{ext}\shell\SizeWiz")
        delete_key_tree(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{ext}\shell\SizeWiz")

    delete_key_tree(winreg.HKEY_CURRENT_USER, r"Software\Classes\*\shell\SizeWiz")
    delete_key_tree(winreg.HKEY_CURRENT_USER, r"Software\Classes\SystemFileAssociations\image\shell\SizeWiz")
    delete_key_tree(winreg.HKEY_CURRENT_USER, r"Software\Classes\SystemFileAssociations\image\OpenWithList\SizeWiz.exe")
    delete_key_tree(winreg.HKEY_CURRENT_USER, r"Software\Classes\Applications\SizeWiz.exe")
    delete_key_tree(winreg.HKEY_CURRENT_USER, r"Software\Classes\SizeWiz.Image")
    delete_key_tree(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall\SizeWiz")

    # Clean up SendTo shortcut
    try:
        sendto_dir = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "SendTo"
        sendto_lnk = sendto_dir / "SizeWiz.lnk"
        if sendto_lnk.exists():
            sendto_lnk.unlink()
    except Exception:
        pass

    notify_shell_associations_changed()
