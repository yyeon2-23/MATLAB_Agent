"""Per-user login startup; no scheduled polling service or administrator rights."""
import subprocess
import sys
from .config import ROOT


def startup_command():
    if getattr(sys, 'frozen', False):
        args = [sys.executable]
    else:
        packaged = ROOT / 'dist/MATLABLocalAgentQLoRA/MATLABLocalAgentQLoRA.exe'
        args = [str(packaged)] if packaged.is_file() else [str(ROOT / '.venv/Scripts/pythonw.exe'), str(ROOT / 'scripts/launch.py')]
    return subprocess.list2cmdline(args)


def autostart(enabled):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Run') as key:
        if enabled: winreg.SetValueEx(key, 'MATLABLocalAgent', 0, winreg.REG_SZ, startup_command())
        else:
            try: winreg.DeleteValue(key, 'MATLABLocalAgent')
            except FileNotFoundError: pass
