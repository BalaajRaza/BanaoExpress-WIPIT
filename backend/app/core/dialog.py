import sys
import subprocess
from pathlib import Path
from typing import Optional


def pick_folder_dialog(title: str = "Select Repository Folder", initial_dir: Optional[str] = None) -> Optional[str]:
    """
    Open native Windows/macOS/Linux folder picker window in a dedicated subprocess
    so it runs with an active desktop GUI event loop.
    Returns the absolute path of the selected folder, or None if cancelled.
    """
    # 1. Tkinter via subprocess (instant Win32/macOS folder explorer dialog)
    code = f"""
import tkinter as tk
from tkinter import filedialog
root = tk.Tk()
root.withdraw()
root.attributes('-topmost', True)
root.focus_force()
root.update()
p = filedialog.askdirectory(
    parent=root,
    title={repr(title)},
    initialdir={repr(initial_dir) if initial_dir else 'None'}
)
root.destroy()
if p:
    print(p)
"""
    try:
        res = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=300,
            check=False
        )
        selected = res.stdout.strip()
        if selected:
            return str(Path(selected).resolve())
    except Exception:
        pass

    # 2. Fallback on Windows: PowerShell FolderBrowserDialog
    if sys.platform == "win32":
        try:
            ps_script = """
Add-Type -AssemblyName System.Windows.Forms
$dlg = New-Object System.Windows.Forms.FolderBrowserDialog
$dlg.Description = 'Select Repository Folder'
$dlg.ShowNewFolderButton = $true
$dlg.AutoUpgradeEnabled = $true
if ($dlg.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
    [Console]::WriteLine($dlg.SelectedPath)
}
"""
            res = subprocess.run(
                ["powershell", "-NoProfile", "-sta", "-Command", ps_script],
                capture_output=True,
                text=True,
                timeout=300,
                check=False
            )
            selected = res.stdout.strip()
            if selected:
                return str(Path(selected).resolve())
        except Exception:
            pass

    return None
