"""Windows quick actions used by the Control Center tiles.

Toggles return True or False for their state, or None when unavailable.
"""

import ctypes
import os
import subprocess

from core.logging_config import get_logger

logger = get_logger(__name__)

_THEME_KEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
_awake = False


def _microphone():
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

    device = AudioUtilities.GetMicrophone()
    interface = device.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return interface.QueryInterface(IAudioEndpointVolume)


def mic_muted():
    try:
        return bool(_microphone().GetMute())
    except Exception:
        logger.debug("Could not read the microphone", exc_info=True)
        return None


def toggle_mic():
    try:
        mic = _microphone()
        mic.SetMute(not mic.GetMute(), None)
    except Exception:
        logger.warning("Could not change the microphone", exc_info=True)


def dark_mode():
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _THEME_KEY) as key:
            return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
    except (ImportError, OSError):
        return None


def toggle_dark_mode():
    state = dark_mode()
    if state is None:
        return
    try:
        import winreg

        light = 1 if state else 0
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, _THEME_KEY, 0, winreg.KEY_SET_VALUE
        ) as key:
            for name in ("AppsUseLightTheme", "SystemUsesLightTheme"):
                winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, light)
        # Tell open windows that the theme changed.
        ctypes.windll.user32.SendMessageTimeoutW(
            0xFFFF, 0x001A, 0, "ImmersiveColorSet", 0x0002, 200, None
        )
    except OSError:
        logger.warning("Could not change the Windows theme", exc_info=True)


def keep_awake():
    return _awake


def toggle_keep_awake():
    """Stop the PC and screen from sleeping while this is on."""
    global _awake
    flags = 0x80000000 | (0 if _awake else 0x00000001 | 0x00000002)
    try:
        if ctypes.windll.kernel32.SetThreadExecutionState(flags):
            _awake = not _awake
    except (AttributeError, OSError):
        logger.warning("Could not change the sleep setting", exc_info=True)


def _open(target):
    try:
        os.startfile(target)
    except (AttributeError, OSError):
        logger.warning("Could not open %s", target, exc_info=True)


def screenshot():
    _open("ms-screenclip:")


def lock():
    try:
        ctypes.windll.user32.LockWorkStation()
    except (AttributeError, OSError):
        logger.warning("Could not lock the PC", exc_info=True)


def project():
    try:
        subprocess.Popen(["DisplaySwitch.exe"])
    except OSError:
        logger.warning("Could not open the project menu", exc_info=True)


def task_manager():
    _open("taskmgr.exe")


def windows_settings():
    _open("ms-settings:")
