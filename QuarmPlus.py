import sys
import os
import subprocess
import shutil
import webbrowser
from quarmplus_instance import enforce_single_instance

# Acquire before settings, dependency dialogs, or any addon/game operations.
if __name__ == "__main__" and "--self-test" not in sys.argv:
    enforce_single_instance()

# Dependencies are installed at build/source setup time, never by a frozen EXE.
def _ensure_dependencies():
    missing = []
    for name in ('requests', 'py7zr', 'packaging', 'psutil'):
        try:
            __import__(name)
        except ImportError:
            missing.append(name)
    if not missing:
        from importlib.metadata import version as installed_version, PackageNotFoundError
        from packaging.version import Version, InvalidVersion
        for name, minimum in [('requests', '2.33.0'), ('py7zr', '1.1.3')]:
            try:
                if Version(installed_version(name)) < Version(minimum):
                    missing.append(name + '>=' + minimum)
            except (PackageNotFoundError, InvalidVersion):
                missing.append(name + ' (missing or invalid package metadata)')
    if missing:
        message = 'Missing dependencies: ' + ', '.join(missing) + '. '
        message += ('Rebuild this executable with all requirements.' if getattr(sys, 'frozen', False)
                    else 'Install with: python -m pip install -r requirements.txt')
        if '--self-test' not in sys.argv:
            try:
                from tkinter import messagebox
                messagebox.showerror('QuarmPlus cannot start', message)
            except Exception:
                if sys.stderr is not None:
                    print(message, file=sys.stderr)
        elif sys.stderr is not None:
            print(message, file=sys.stderr)
        raise SystemExit(1)

_ensure_dependencies()

import requests
import zipfile
import py7zr
import json
import configparser
import psutil
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, colorchooser, Menu, simpledialog
from packaging import version
from datetime import datetime, timedelta
import re
from urllib.parse import urlparse, parse_qs
import tempfile
from pathlib import Path
from quarmplus_beta import (
    fetch_beta_catalog, newest_catalog, read_json as read_beta_json, validate_manifest,
    read_release_manifest, exact_asset as exact_beta_asset, beta_tag_key,
    MANIFEST_NAME as BETA_MANIFEST, CACHE_NAME as BETA_CACHE, MAX_MANIFEST, MAX_CACHE,
)
from quarmplus_support import (
    canonical_release_tag, select_zip_asset, select_asset, fetch_release,
    install_release_zip, install_files, extract_archive, unwrap_single_directory,
    file_map, valid_folder, contained_path, data_directory, settings_paths, atomic_write,
    load_settings as read_settings, normalized_version, release_is_newer,
    SafeConfigParser, update_ini, ini_text, ini_bytes, write_log, exclusive_operation,
    file_sha256, zeal_archive_sha256, zeal_binary_record,
)

# Build-time startup check: validate bundled imports and metadata without a GUI
# or creating settings, logs, or changing game files.
if __name__ == '__main__' and '--self-test' in sys.argv:
    raise SystemExit(0)

settings_file = str(settings_paths(__file__)[0])
APP_VERSION = "v1.2"
QUARMPLUS_REPO = "AnarKyx01/QuarmPlus"
ANARKY_ZEAL_REPO = "AnarKyx01/Zeal"
ANARKY_BETA_PREFIX = "Anarky Beta: "
ANARKY_PRIVATE_PREFIX = "Anarky Beta (Private): "
CACHE_DURATION = 3600
ICON_FILE = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "quarmplus.ico")

# Set Windows taskbar icon to use QuarmPlus identity instead of default Python
try:
    import ctypes
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('AnarKyx01.quarmplus.launcher')
except Exception:
    pass


# =============================================================================
# Dialog helpers
# =============================================================================

class CustomMessageBox(tk.Toplevel):
    def __init__(self, parent, title, message):
        print(f"{title}: {message}")
        super().__init__(parent)
        self.title(title)
        self.configure(bg="black")
        self.transient(parent)
        self.grab_set()
        self.message_label = tk.Label(self, text=message, fg="white", bg="black", font=("Segoe UI", 10), justify="left")
        self.message_label.pack(padx=20, pady=20)
        tk.Button(self, text="OK", command=self.destroy, font=("Segoe UI", 10), fg="white", bg="#0078D4", activebackground="#106EBE").pack(pady=10)
        self.update_idletasks()
        lines = message.count('\n') + 1
        lh = self.message_label.winfo_reqheight() // max(lines, 1)
        mh = max(200, lh * lines + 60)
        mw = max(400, self.message_label.winfo_reqwidth() + 40)
        self.geometry(f"{mw}x{mh}")
        self.update_idletasks()
        self.geometry(f"{mw}x{mh}+{parent.winfo_x() + (parent.winfo_width() - mw) // 2}+{parent.winfo_y() + (parent.winfo_height() - mh) // 2}")


class AddCustomUIDialog(tk.Toplevel):
    def __init__(self, parent):
        super().__init__(parent)
        self.title("Add Custom UI")
        self.configure(bg="black")
        self.transient(parent)
        self.grab_set()
        self.result = None
        self.geometry("520x360")
        self.resizable(False, False)
        self.geometry(f"+{parent.winfo_x() + (parent.winfo_width() - 520) // 2}+{parent.winfo_y() + (parent.winfo_height() - 360) // 2}")
        main = tk.Frame(self, bg="black", padx=20, pady=15)
        main.pack(expand=True, fill="both")
        tk.Label(main, text="Add Custom UI", fg="white", bg="black", font=("Segoe UI", 14, "bold")).pack(anchor="w", pady=(0, 10))
        tk.Label(main, text="Paste a GitHub URL, eqinterface.com page or download link,\nor a direct .zip/.7z URL:", fg="#AAAAAA", bg="black", font=("Segoe UI", 9), wraplength=480, justify="left").pack(anchor="w", pady=(0, 5))
        tk.Label(main, text="Examples:\n  https://github.com/NilliP/NillipussUI_1080p\n  https://github.com/user-attachments/files/12345/MyUI.zip\n  https://www.eqinterface.com/downloads/fileinfo.php?id=6942\n  https://www.eqinterface.com/downloads/download.php?id=6942", fg="#777777", bg="black", font=("Segoe UI", 8), justify="left").pack(anchor="w", pady=(0, 10))
        tk.Label(main, text="URL:", fg="white", bg="black", font=("Segoe UI", 10)).pack(anchor="w")
        self.url_var = tk.StringVar()
        tk.Entry(main, textvariable=self.url_var, bg="#2A3435", fg="white", insertbackground="white", relief="flat", font=("Segoe UI", 10)).pack(fill="x", pady=5)
        tk.Label(main, text="Display Name (optional, auto-detected if blank):", fg="white", bg="black", font=("Segoe UI", 10)).pack(anchor="w", pady=(5, 0))
        self.name_var = tk.StringVar()
        tk.Entry(main, textvariable=self.name_var, bg="#2A3435", fg="white", insertbackground="white", relief="flat", font=("Segoe UI", 10)).pack(fill="x", pady=5)
        bf = tk.Frame(main, bg="black")
        bf.pack(pady=10)
        tk.Button(bf, text="Add", command=self._on_add, font=("Segoe UI", 10), fg="white", bg="#0078D4", activebackground="#106EBE").pack(side="left", padx=5)
        tk.Button(bf, text="Cancel", command=self.destroy, font=("Segoe UI", 10), fg="white", bg="#555555", activebackground="#777777").pack(side="left", padx=5)

    def _on_add(self):
        url = self.url_var.get().strip()
        if not url:
            CustomMessageBox(self, "Error", "Please enter a URL.")
            return
        self.result = {"url": url, "name": self.name_var.get().strip()}
        self.destroy()


class EditUIPathDialog(tk.Toplevel):
    def __init__(self, parent, custom_name, current_folder):
        super().__init__(parent)
        self.title("Edit UI Folder Name")
        self.configure(bg="black")
        self.transient(parent)
        self.grab_set()
        self.result = None
        self.geometry("420x200")
        self.resizable(False, False)
        self.geometry(f"+{parent.winfo_x() + (parent.winfo_width() - 420) // 2}+{parent.winfo_y() + (parent.winfo_height() - 200) // 2}")
        main = tk.Frame(self, bg="black", padx=20, pady=15)
        main.pack(expand=True, fill="both")
        tk.Label(main, text=f"Edit folder for: {custom_name}", fg="white", bg="black", font=("Segoe UI", 12, "bold")).pack(anchor="w", pady=(0, 10))
        tk.Label(main, text="Subfolder name inside uifiles/:", fg="#AAAAAA", bg="black", font=("Segoe UI", 9)).pack(anchor="w")
        self.folder_var = tk.StringVar(value=current_folder)
        tk.Entry(main, textvariable=self.folder_var, bg="#2A3435", fg="white", insertbackground="white", relief="flat", font=("Segoe UI", 10)).pack(fill="x", pady=5)
        bf = tk.Frame(main, bg="black")
        bf.pack(pady=10)
        tk.Button(bf, text="Save", command=self._on_save, font=("Segoe UI", 10), fg="white", bg="#0078D4", activebackground="#106EBE").pack(side="left", padx=5)
        tk.Button(bf, text="Cancel", command=self.destroy, font=("Segoe UI", 10), fg="white", bg="#555555", activebackground="#777777").pack(side="left", padx=5)

    def _on_save(self):
        v = self.folder_var.get().strip()
        if v:
            self.result = v
        self.destroy()


# =============================================================================
# Advanced Configurator (unchanged functionality)
# =============================================================================

class AdvancedConfiguratorWindow(tk.Toplevel):
    def __init__(self, parent, zeal_dir):
        super().__init__(parent)
        self.title("Advanced Configurator")
        self.geometry("500x600")
        self.resizable(False, False)
        self.configure(bg="black")
        self.zeal_dir = zeal_dir
        self.parent = parent
        self.transient(parent)
        self.grab_set()
        self.geometry(f"+{parent.winfo_x() + (parent.winfo_width() - 500) // 2}+{parent.winfo_y() + (parent.winfo_height() - 600) // 2}")
        self.main_frame = tk.Frame(self, bg="black", padx=20, pady=15)
        self.main_frame.pack(expand=True, fill="both")
        tk.Label(self.main_frame, text="Advanced Configurator", fg="white", bg="black", font=("Segoe UI", 14, "bold")).pack(anchor="w", pady=(0, 10))
        self.eqclient_path = os.path.join(zeal_dir, 'eqclient.ini')
        self.config = SafeConfigParser()
        self.config.optionxform = str
        if os.path.exists(self.eqclient_path):
            self.config.read(self.eqclient_path)
        else:
            for s in ['VideoMode', 'Defaults', 'Options', 'EqwGeneral']:
                self.config[s] = {}
        nb = ttk.Notebook(self.main_frame)
        nb.pack(fill="both", expand=True)
        # Video
        vf = tk.Frame(nb, bg="black"); nb.add(vf, text="Video")
        self.windowed_var = tk.BooleanVar(value=self.config.getboolean('Defaults', 'WindowedMode', fallback=False))
        tk.Checkbutton(vf, text="Windowed Mode", variable=self.windowed_var, fg="white", bg="black", selectcolor="black", activebackground="black", activeforeground="white", font=("Segoe UI", 10)).pack(anchor="w", pady=5)
        tk.Label(vf, text="Resolution (WxH):", fg="white", bg="black", font=("Segoe UI", 10)).pack(anchor="w", pady=(10, 2))
        native_w = str(parent.winfo_screenwidth())
        native_h = str(parent.winfo_screenheight())
        self.resolution_var = tk.StringVar(value=f"{self.config.get('VideoMode', 'Width', fallback=native_w)}x{self.config.get('VideoMode', 'Height', fallback=native_h)}")
        tk.Entry(vf, textvariable=self.resolution_var, bg="#2A3435", fg="white", insertbackground="white", relief="flat").pack(fill="x", pady=2)
        tk.Label(vf, text="Bits Per Pixel:", fg="white", bg="black", font=("Segoe UI", 10)).pack(anchor="w", pady=(10, 2))
        self.bpp_var = tk.StringVar(value=self.config.get('VideoMode', 'BitsPerPixel', fallback="32"))
        tk.Entry(vf, textvariable=self.bpp_var, bg="#2A3435", fg="white", insertbackground="white", relief="flat").pack(fill="x", pady=2)
        tk.Label(vf, text="Refresh Rate:", fg="white", bg="black", font=("Segoe UI", 10)).pack(anchor="w", pady=(10, 2))
        self.refresh_var = tk.StringVar(value=self.config.get('VideoMode', 'RefreshRate', fallback="60"))
        tk.Entry(vf, textvariable=self.refresh_var, bg="#2A3435", fg="white", insertbackground="white", relief="flat").pack(fill="x", pady=2)
        self.gamma_ramp_var = tk.BooleanVar(value=self.config.get('EqwGeneral', 'EnableGammaRamp', fallback="FALSE").upper() == "TRUE")
        tk.Checkbutton(vf, text="Enable Gamma Ramp", variable=self.gamma_ramp_var, fg="white", bg="black", selectcolor="black", activebackground="black", activeforeground="white", font=("Segoe UI", 10)).pack(anchor="w", pady=5)
        # FPS
        ff = tk.Frame(nb, bg="black"); nb.add(ff, text="FPS")
        for lbl, key, fb in [("Max FPS:", 'MaxFPS', "60"), ("Max Background FPS:", 'MaxBGFPS', "30"), ("Max Mouselook FPS:", 'MaxMouseLookFPS', "60")]:
            tk.Label(ff, text=lbl, fg="white", bg="black", font=("Segoe UI", 10)).pack(anchor="w", pady=(10, 2))
            sv = tk.StringVar(value=self.config.get('Options', key, fallback=fb))
            tk.Entry(ff, textvariable=sv, bg="#2A3435", fg="white", insertbackground="white", relief="flat").pack(fill="x", pady=2)
            setattr(self, f"{key.lower()}_var", sv)
        self.no_fps_limit_var = tk.BooleanVar(value=self.config.getboolean('Options', 'NoFPSLimiter', fallback=False))
        tk.Checkbutton(ff, text="Disable FPS Limiter", variable=self.no_fps_limit_var, fg="white", bg="black", selectcolor="black", activebackground="black", activeforeground="white", font=("Segoe UI", 10)).pack(anchor="w", pady=5)
        # Graphics
        gf = tk.Frame(nb, bg="black"); nb.add(gf, text="Graphics")
        self.texture_mapping = {"1": "Low", "2": "Medium", "3": "High"}
        self.texture_var = tk.StringVar(value=self.texture_mapping.get(self.config.get('Defaults', 'TextureQuality', fallback="3"), "High"))
        tk.Label(gf, text="Texture Quality:", fg="white", bg="black", font=("Segoe UI", 10)).pack(anchor="w", pady=(10, 2))
        ttk.Combobox(gf, textvariable=self.texture_var, values=["Low", "Medium", "High"], state='readonly').pack(fill="x", pady=2)
        self.useumbra_var = tk.StringVar(value=self.config.get('Defaults', 'UseUmbra', fallback="TRUE"))
        tk.Label(gf, text="Use Umbra:", fg="white", bg="black", font=("Segoe UI", 10)).pack(anchor="w", pady=(10, 2))
        ttk.Combobox(gf, textvariable=self.useumbra_var, values=["TRUE", "FALSE"], state='readonly').pack(fill="x", pady=2)
        self.models_var = tk.StringVar(value="Modern" if self.config.get('Defaults', 'UseLuclinHumanMale', fallback="FALSE").upper() == "TRUE" else "Classic")
        tk.Label(gf, text="Models:", fg="white", bg="black", font=("Segoe UI", 10)).pack(anchor="w", pady=(10, 2))
        ttk.Combobox(gf, textvariable=self.models_var, values=["Classic", "Modern"], state='readonly').pack(fill="x", pady=2)
        # UI
        uf = tk.Frame(nb, bg="black"); nb.add(uf, text="UI")
        self.newui_var = tk.BooleanVar(value=self.config.getboolean('Defaults', 'NewUI', fallback=True))
        self.oldui_var = tk.BooleanVar(value=self.config.getboolean('Defaults', 'OldUI', fallback=False))
        tk.Checkbutton(uf, text="Enable New UI", variable=self.newui_var, fg="white", bg="black", selectcolor="black", activebackground="black", activeforeground="white", font=("Segoe UI", 10), command=lambda: self.oldui_var.set(False) if self.newui_var.get() else None).pack(anchor="w", pady=5)
        tk.Checkbutton(uf, text="Enable Old UI", variable=self.oldui_var, fg="white", bg="black", selectcolor="black", activebackground="black", activeforeground="white", font=("Segoe UI", 10), command=lambda: self.newui_var.set(False) if self.oldui_var.get() else None).pack(anchor="w", pady=5)
        self.log_var = tk.BooleanVar(value=self.config.getboolean('Defaults', 'Log', fallback=True))
        tk.Checkbutton(uf, text="Enable Chat Logging", variable=self.log_var, fg="white", bg="black", selectcolor="black", activebackground="black", activeforeground="white", font=("Segoe UI", 10)).pack(anchor="w", pady=5)
        # Gameplay
        gpf = tk.Frame(nb, bg="black"); nb.add(gpf, text="Gameplay")
        self.attackassist_var = tk.BooleanVar(value=self.config.getboolean('Defaults', 'AttackOnAssist', fallback=False))
        tk.Checkbutton(gpf, text="Attack on Assist", variable=self.attackassist_var, fg="white", bg="black", selectcolor="black", activebackground="black", activeforeground="white", font=("Segoe UI", 10)).pack(anchor="w", pady=5)
        self.combatmusic_var = tk.BooleanVar(value=self.config.getboolean('Defaults', 'CombatMusic', fallback=True))
        tk.Checkbutton(gpf, text="Combat Music", variable=self.combatmusic_var, fg="white", bg="black", selectcolor="black", activebackground="black", activeforeground="white", font=("Segoe UI", 10)).pack(anchor="w", pady=5)
        self.nameplatedistance_var = tk.BooleanVar(value=self.config.getboolean('Defaults', 'EnableExtendedNameplateDistance', fallback=True))
        tk.Checkbutton(gpf, text="Extended Nameplate Distance", variable=self.nameplatedistance_var, fg="white", bg="black", selectcolor="black", activebackground="black", activeforeground="white", font=("Segoe UI", 10)).pack(anchor="w", pady=5)
        self._initial_fields = {k: v.get() for k, v in self.__dict__.items() if k.endswith("_var") and hasattr(v, "get")}
        # Buttons
        btf = tk.Frame(self.main_frame, bg="black"); btf.pack(pady=10)
        tk.Button(btf, text="Save", command=self.save_config, font=("Segoe UI", 10), fg="white", bg="#0078D4", activebackground="#106EBE").pack(side="left", padx=5)
        tk.Button(btf, text="Cancel", command=self.destroy, font=("Segoe UI", 10), fg="white", bg="#555555", activebackground="#777777").pack(side="left", padx=5)

    def save_config(self):
        try:
            changed = lambda name: getattr(self, name).get() != self._initial_fields.get(name)
            changes = {}
            direct = {
                'windowed_var': ('Defaults', 'WindowedMode', lambda x: str(x).upper()),
                'gamma_ramp_var': ('EqwGeneral', 'EnableGammaRamp', lambda x: str(x).upper()),
                'no_fps_limit_var': ('Options', 'NoFPSLimiter', lambda x: '1' if x else '0'),
                'texture_var': ('Defaults', 'TextureQuality', lambda x: {'Low':'1','Medium':'2','High':'3'}[x]),
                'useumbra_var': ('Defaults', 'UseUmbra', str),
                'newui_var': ('Defaults', 'NewUI', lambda x: str(x).upper()),
                'oldui_var': ('Defaults', 'OldUI', lambda x: str(x).upper()),
                'log_var': ('Defaults', 'Log', lambda x: str(x).upper()),
                'attackassist_var': ('Defaults', 'AttackOnAssist', lambda x: '1' if x else '0'),
                'combatmusic_var': ('Defaults', 'CombatMusic', lambda x: '1' if x else '0'),
                'nameplatedistance_var': ('Defaults', 'EnableExtendedNameplateDistance', lambda x: '1' if x else '0')}
            for name, (section, key, convert) in direct.items():
                if changed(name): changes[(section, key)] = convert(getattr(self, name).get())
            if changed('resolution_var'):
                match = re.fullmatch(r'(\d+)\s*[xX]\s*(\d+)', self.resolution_var.get().strip())
                if not match or any(not 16 <= int(v) <= 32768 for v in match.groups()):
                    raise ValueError('Resolution must be a positive Width x Height.')
                changes[('VideoMode', 'Width')], changes[('VideoMode', 'Height')] = match.groups()
            for name, key, low, high in [('bpp_var','BitsPerPixel',16,32), ('refresh_var','RefreshRate',1,1000),
                ('maxfps_var','MaxFPS',0,1000), ('maxbgfps_var','MaxBGFPS',0,1000), ('maxmouselookfps_var','MaxMouseLookFPS',0,1000)]:
                if changed(name):
                    value = getattr(self, name).get().strip()
                    if not value.isdigit() or not low <= int(value) <= high or (name == 'bpp_var' and int(value) not in (16,24,32)):
                        raise ValueError(f'{key} must be a valid number between {low} and {high}.')
                    changes[('VideoMode' if name in ('bpp_var','refresh_var') else 'Options', key)] = value
            if changed('models_var'):
                enabled = 'TRUE' if self.models_var.get() == 'Modern' else 'FALSE'
                races = ['Human','Barbarian','Erudite','WoodElf','HighElf','DarkElf','HalfElf','Dwarf','Troll','Ogre','Halfling','Gnome','Iksar','VahShir']
                for race in races:
                    for gender in ['Male','Female']: changes[('Defaults', 'UseLuclin' + race + gender)] = enabled
                changes[('Defaults','UseLuclinElementals')] = enabled
            if changes: update_ini(self.eqclient_path, changes)
            self.parent.log_message('Configuration saved.' if changes else 'No settings changed.', 'green')
            self.destroy()
        except Exception as error:
            self.parent.log_message(f'Configuration was not saved: {error}', 'red')


class ChangesDialog(tk.Toplevel):
    def __init__(self, parent, title, changes):
        super().__init__(parent)
        self.title(title); self.configure(bg="black"); self.transient(parent); self.grab_set()
        mh = max(150, len(changes) * 20 + 60)
        fr = tk.Frame(self, bg="black"); fr.pack(padx=10, pady=10, fill=tk.BOTH, expand=True)
        ta = tk.Text(fr, bg="black", fg="white", font=("Segoe UI", 10), wrap=tk.WORD, height=min(len(changes), 12), width=50)
        ta.pack(fill=tk.BOTH, expand=True); ta.insert(tk.END, "\n".join(changes)); ta.config(state=tk.DISABLED)
        tk.Button(self, text="OK", command=self.destroy, font=("Segoe UI", 10), fg="white", bg="#0078D4", activebackground="#106EBE").pack(pady=5)
        self.geometry(f"400x{mh}+{parent.winfo_rootx() + parent.winfo_width() // 2 - 200}+{parent.winfo_rooty() + parent.winfo_height() // 2 - mh // 2}")


# =============================================================================
# Main Application
# =============================================================================

class ModernLoadingScreen(tk.Tk):

    # -- Import the large file inline to keep it in one .py --

    def __init__(self):
        super().__init__()
        self.title(f"QuarmPlus {APP_VERSION}")
        self.configure(bg="black")
        self.geometry("820x820")
        self.resizable(False, False)
        try:
            if os.path.exists(ICON_FILE): self.iconbitmap(ICON_FILE)
        except Exception:
            pass
        self.protocol("WM_DELETE_WINDOW", self.on_closing)

        self.zeal_update_button = self.quarmtool_update_button = self.patcher_button = self.quarmplus_update_button = self.kaichofx_button = self.pqcompanion_button = None
        self.version_cache = {}
        self.check_errors = []
        self._operation_busy = False
        self.zeal_versions = []
        self.anarky_beta_tag = None
        self.anarky_private_tag = None
        self.anarky_beta_fingerprints = []
        self.quarmtool_versions = []
        self.selected_zeal_version = tk.StringVar(value="Latest")
        self.selected_quarmtool_version = tk.StringVar(value="Latest")
        self.quarmplus_version_var = tk.StringVar(value="Unknown")
        self.latest_full = "Unknown"

        self.settings = self.load_settings()
        self.zeal_dir = tk.StringVar(value=self.settings.get("zeal_dir", ""))
        self.quarmtool_dir = tk.StringVar(value=self.settings.get("quarmtool_dir", ""))
        self.pqcompanion_dir = tk.StringVar(value=self.settings.get("pqcompanion_dir", ""))
        self.zeal_version_var = tk.StringVar(value="Unknown")
        self.quarmtool_version_var = tk.StringVar(value="Unknown")
        self.ui_versions = self.settings.get("ui_versions", {})
        self.section_states = self.settings.get("section_states", {})
        self.custom_uis = self.settings.get("custom_uis", {})
        self.section_frames = {}

        # Layout
        self.main_frame = tk.Frame(self, bg="black", padx=20, pady=10)
        self.main_frame.pack(expand=True, fill="both")

        # Scrollable left panel
        lo = tk.Frame(self.main_frame, bg="black", width=270)
        lo.pack(side=tk.LEFT, padx=(0, 10), fill=tk.Y)
        lo.pack_propagate(False)
        self.left_canvas = tk.Canvas(lo, bg="black", highlightthickness=0, width=255)
        style = ttk.Style()
        style.theme_use('default')
        style.configure("Dark.Vertical.TScrollbar", background="#222222", troughcolor="black", bordercolor="black", arrowcolor="#555555", darkcolor="black", lightcolor="black")
        style.map("Dark.Vertical.TScrollbar", background=[('active', '#444444')])
        sb = ttk.Scrollbar(lo, orient="vertical", command=self.left_canvas.yview, style="Dark.Vertical.TScrollbar")
        self.left_frame = tk.Frame(self.left_canvas, bg="black")
        self.left_frame.bind("<Configure>", lambda e: self.left_canvas.configure(scrollregion=self.left_canvas.bbox("all")))
        self.left_canvas.create_window((0, 0), window=self.left_frame, anchor="nw")
        self.left_canvas.configure(yscrollcommand=sb.set)
        self.left_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.left_canvas.bind("<Enter>", lambda e: self.bind_all("<MouseWheel>", lambda ev: self.left_canvas.yview_scroll(int(-1 * (ev.delta / 120)), "units")))
        self.left_canvas.bind("<Leave>", lambda e: self.unbind_all("<MouseWheel>"))

        self.right_frame = tk.Frame(self.main_frame, bg="black")
        self.right_frame.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)
        self.center_frame = tk.Frame(self.right_frame, bg="black")
        self.center_frame.pack(fill=tk.BOTH, expand=True)

        self.create_sections()

        ascii_art = '''                                                           
                         $$$$$&&&&&&                        
                       $$$X:::xxx$&&&                       
               $$$$$.......:::xxxxxxxxxxx&&&&               
          $$$$$.....:::;&&&&&&&&&&&&&xxxxxxxx&&&&&          
     $$$$$......:;&&&&&&xXXXXX$$$$$$$&&&&Xxxxxxxxx&&&&&     
     $$....:&&&&&&$X;;XXxxxxxxxxxxXX$$$$$&&&&&&&$xxxx&&     
     $$.:::;&&&xxxxxxxxxXXXXXXXXXxxxxXXXX$$$$&&&$xxxx&&     
     $$.:X&&$$$....;xXXXX$$$$$$&&&&XxxxxXXXXX&&&&&&xx&&     
     $$::X&&xXx..XXXXx$$........:;;&&XXxxxxxX$$$&&&xx&&     
     $$::X&&xxxXXxXX$$....:;;;.....;;&&XXxxxx$$$&&&xx&&     
     $$::X&&xxX..x$$....;;x&&&&&:....xx&&&XXx$$$&&&xx&&     
     $$::X&&xxXxxX$$..:;&&&&&&&&&&X..xx&&&$xX$$$&&&xx&&     
     $$::X&&xxxXXX$$..;;&&&xxxXX&&X..xx&&&$XX$$$&&&xx&&     
     $$::X&&xxxxXX$$..;;&&&xXxxx&&X..xx&&&$Xx$$$&&&xx&&     
     $$::X&&xxXxxX$$..;;&&&xxXxx&&X..xx&&&$Xx$$$&&&xx&&     
     $$::X&&xxxXXX$$..;;&&&XxxXx&&X..xx&&&$Xx$$$&&&xx&&     
     $$::X&&XXXxxX$$..;;&&&xx$$$$&X..xx&&&$XX$$$&&&xx&&     
     $$::X&&$XxXX$$..:;&&&x$$xxxx;::xx&&&$XX$&&&&$xx&&     
       &:::&XxxXX$$$...;&&&X&$.....xx$$&&&$$$$$$&&xx&       
        &&:;&&&xx$&$::..&$$&&&:::....&&&&&$$$&&&$x&&        
         &:;&&&xxXX$&&....:$$$&&;....;;$&&$x$$$$$&$&        
         &::;$&&XxxX&&;;......;;xXx....;;$$$$$$$X&&&        
          &&:;;&&xxxx$&&:;;xxxxxxxXXx.;xX$$X.$$$$$$&&       
          &&XX::&&&XxXx$&&&&&&&&&&&&&;;X;.$$$$...$$$&&&     
             &&:;&&&xxxXXXXXXX$$$$$$$&&$:.$X.......$&&&&&   
               &xx;x&&&&xxXXXx$$$$$$$&&$:.$X.......$&&&&&   
               &&&;;;;;&&&&xXX$$&&&&&&&$$$$$$$...&&&&&&     
                  &&;;;;;;x&&&&&&&xxxxX&&&$$$$$$$&&&&&&     
                    &&&;;;;XXX$$$$xx&&& $&&&&&&&&&&&&       
                       &&&;;;;xxx$&&&       &&&&&&&         
                       &&&&&&&&&&&&&&                  

                  You're in our world now.
                                                            '''
        tk.Label(self.center_frame, text=ascii_art, font=('Courier New', 8), fg="lightgray", bg="black", justify=tk.LEFT).pack()
        self.logger_label = tk.Label(self.center_frame, text="Initializing QuarmPlus...", fg="white", bg="black", font=("Segoe UI", 10), wraplength=420, justify="left")
        self.logger_label.pack()
        if getattr(self, "_settings_notice", None): self.log_message(self._settings_notice, "yellow")
        self.status_label = tk.Label(self.center_frame, text="", fg="white", bg="black", font=("Segoe UI", 10), wraplength=420)
        self.status_label.pack(pady=(5, 0))
        self.progress_var = tk.DoubleVar()
        ttk.Progressbar(self.center_frame, variable=self.progress_var, maximum=100, length=420).pack(pady=(0, 20))
        bf = tk.Frame(self.center_frame, bg="black"); bf.pack(pady=5)
        rf = tk.Frame(bf, bg="black"); rf.pack()
        tk.Button(rf, text="Run QuarmTool", command=self.run_quarmtool, font=("Segoe UI", 10), fg="white", bg="#0078D4", activebackground="#106EBE").pack(side=tk.LEFT, padx=5)
        tk.Button(rf, text="Run Patcher", command=self.run_quarm_patcher, font=("Segoe UI", 10), fg="white", bg="#0078D4", activebackground="#106EBE").pack(side=tk.LEFT, padx=5)
        self.run_pqcompanion_button = tk.Button(rf, text="Run PQ Companion", command=self.run_pq_companion, font=("Segoe UI", 10), fg="white", bg="#0078D4", activebackground="#106EBE")
        if self.is_pqcompanion_installed(): self.run_pqcompanion_button.pack(side=tk.LEFT, padx=5)
        uf = tk.Frame(bf, bg="black"); uf.pack(pady=(5, 0))
        tk.Button(uf, text="Run Quarm", command=self.run_project_quarm, font=("Segoe UI", 10), fg="white", bg="#0078D4", activebackground="#106EBE").pack(side=tk.LEFT, padx=5)
        tk.Button(uf, text="Check for Updates", command=self.check_and_install_updates, font=("Segoe UI", 10), fg="white", bg="#0078D4", activebackground="#106EBE").pack(side=tk.LEFT, padx=5)

        self.center_window_with_padding()
        self.after(100, self.perform_initial_setup)

    def on_closing(self):
        if getattr(self, '_operation_busy', False):
            self.log_message('Wait for the current operation before closing.', 'yellow')
            return
        self.save_settings()
        self.destroy()
    def log_message(self, msg, color="white"):
        try: write_log(msg, color)
        except OSError: pass
        if hasattr(self, 'logger_label'): self.logger_label.config(text=msg, fg=color)
    def update_progress(self, v): self.progress_var.set(v); self.update_idletasks()
    def center_window_with_padding(self):
        self.update_idletasks(); w, h = self.winfo_width(), self.winfo_height()
        self.geometry(f"{w}x{h}+{(self.winfo_screenwidth()-w)//2}+{(self.winfo_screenheight()-h)//2}")

    # -- Settings --
    def load_settings(self):
        defaults = {"QuarmPlus Version": APP_VERSION, "zeal_dir": "", "quarmtool_dir": "", "pqcompanion_dir": "", "ui_versions": {}, "section_states": {}, "custom_uis": {}}
        _, legacy = settings_paths(__file__)
        result, notice = read_settings(settings_file, defaults, legacy)
        self._settings_notice = notice
        migrated = self.migrate_settings(result, defaults)
        if migrated != result:
            atomic_write(settings_file, json.dumps(migrated, indent=4))
        return migrated

    def migrate_settings(self, old, defs):
        m = defs.copy()
        for k in ["zeal_dir", "quarmtool_dir", "pqcompanion_dir", "ui_versions", "section_states", "custom_uis"]:
            if k in old: m[k] = old[k]
        m.setdefault("custom_uis", {})
        # Migrate "Install/Update" section state to "Addons"
        ss = dict(m.get("section_states", {}))
        m["section_states"] = ss
        if "Install/Update" in ss:
            ss["Addons"] = ss.pop("Install/Update")
        m["QuarmPlus Version"] = APP_VERSION; return m

    def save_settings(self):
        try:
            value = {"QuarmPlus Version": APP_VERSION, "zeal_dir": self.zeal_dir.get(), "quarmtool_dir": self.quarmtool_dir.get(), "pqcompanion_dir": self.pqcompanion_dir.get(), "ui_versions": self.ui_versions, "section_states": self.section_states, "custom_uis": self.custom_uis}
            atomic_write(settings_file, json.dumps(value, indent=4))
            return True
        except Exception as e:
            self.log_message(f"Settings were not saved: {e}", 'red')
            return False

    # -- Startup --
    def perform_initial_setup(self):
        self.initialize_ui_versions(); self.initial_version_check(); self.check_for_updates_on_start()
        self.update_zeal_button(); self.update_quarmtool_button(); self.update_quarmplus_button(); self.update_patcher_button(); self.update_kaichofx_button(); self.update_pqcompanion_button(); self.update_dir_buttons(); self.update_ui_selection()

    def initialize_ui_versions(self):
        self.refresh_zeal_binary_version()
        # Existing files are not evidence of which remote release was installed.
        for name in ['NillipussUI_1080p', 'NillipussUI_1440p']:
            record = self.ui_versions.get(name)
            if record and record.get('normalized') == '0.0.0':
                self.ui_versions.pop(name, None)

    def fetch_anarky_beta(self):
        catalog, issues = fetch_beta_catalog(requests)
        for message in issues:
            self.check_errors.append(message)
            self.log_message(message, 'yellow')
        return catalog

    def refresh_anarky_beta(self, force=False):
        if force:
            self.version_cache.pop('anarky_beta', None)
        live = self.get_cached_version('anarky_beta', self.fetch_anarky_beta) or []
        self.anarky_beta_tag = live[0]['tag'] if live else None
        self.anarky_private_tag = next((m['tag'] for m in live if 'private' in m['builds']), None)
        # The sidecar is optional for unpublished builds; remote catalog wins for
        # published tags. Cache only public fingerprints, never local game paths.
        directory = Path(settings_file).parent
        cached, local = [], []
        try:
            path = directory / BETA_CACHE
            if path.is_file():
                value = read_beta_json(path, MAX_CACHE)
                if not isinstance(value, list):
                    raise ValueError('Invalid fingerprint cache.')
                cached = newest_catalog(value)
        except Exception:
            self.log_message('Ignoring invalid Zeal fingerprint cache.', 'yellow')
        try:
            path = directory / BETA_MANIFEST
            if path.is_file():
                local = [validate_manifest(read_beta_json(path, MAX_MANIFEST))]
        except Exception:
            self.log_message('Ignoring invalid local Zeal build manifest.', 'yellow')
        public = newest_catalog(cached, live)
        self.anarky_beta_fingerprints = newest_catalog(local, public)
        if live and public != cached:
            try:
                atomic_write(directory / BETA_CACHE, json.dumps(public, indent=2) + '\n')
            except OSError:
                self.log_message('Could not save the Zeal fingerprint cache.', 'yellow')

    def select_default_zeal(self):
        record = self.ui_versions.get('Zeal', {})
        if record.get('repo') == ANARKY_ZEAL_REPO:
            if record.get('variant') == 'private':
                # Internal builds cannot be installed from public GitHub.
                self.selected_zeal_version.set(ANARKY_PRIVATE_PREFIX + record.get('raw', 'Unknown'))
            else:
                tag = record.get('raw', 'Unknown')
                if self.anarky_beta_tag:
                    try:
                        if beta_tag_key(self.anarky_beta_tag) >= beta_tag_key(tag):
                            tag = self.anarky_beta_tag
                    except ValueError:
                        tag = self.anarky_beta_tag
                self.selected_zeal_version.set(ANARKY_BETA_PREFIX + tag)
        elif not self.selected_zeal_version.get().startswith(ANARKY_BETA_PREFIX):
            self.selected_zeal_version.set(self.latest_full)

    def initial_version_check(self):
        self.refresh_anarky_beta()
        z = self.get_cached_version('zeal_versions', lambda: self.fetch_versions('CoastalRedwood/Zeal'))
        self.zeal_versions = z['full']
        self.refresh_zeal_binary_version(self.zeal_versions[0] if self.zeal_versions else None)
        self.latest_full = self.zeal_versions[0] if self.zeal_versions else 'Unknown'
        self.select_default_zeal()
        self.quarmtool_versions = self.get_cached_version('quarmtool_versions', lambda: self.fetch_versions('EJWellman/QuarmTool'))
        self.selected_quarmtool_version.set(self.quarmtool_versions[0] if self.quarmtool_versions else 'Unknown')
        self.update_zeal_button(); self.update_quarmtool_button()

    def check_for_updates_on_start(self):
        self.check_and_install_updates()

    def _check_all_updates(self):
        self.check_errors = []
        updates = []
        self.refresh_anarky_beta(force=True)
        for key, repo, name, installed in [
            ('zeal_versions', 'CoastalRedwood/Zeal', 'Zeal', self.is_zeal_installed()),
            ('quarmtool_versions', 'EJWellman/QuarmTool', 'QuarmTool', self.is_quarmtool_installed())]:
            self.version_cache.pop(key, None)
            value = self.get_cached_version(key, lambda repo=repo: self.fetch_versions(repo))
            tags = value['full'] if name == 'Zeal' else value
            if name == 'Zeal':
                self.zeal_versions = tags; self.latest_full = tags[0] if tags else 'Unknown'
                self.refresh_zeal_binary_version(tags[0] if tags else None)
            else: self.quarmtool_versions = tags
            if tags:
                if name == 'Zeal' and installed and self.ui_versions.get(name, {}).get('detection') == 'unknown':
                    self.check_errors.append('Zeal is installed, but its binary version could not be verified.')
                elif name == 'Zeal' and self.ui_versions.get(name, {}).get('repo') == ANARKY_ZEAL_REPO:
                    pass  # Compare beta releases independently below.
                elif not installed or release_is_newer(tags[0], self.ui_versions.get(name, {})):
                    updates.append(name)
                if name == 'Zeal': self.select_default_zeal()
                else: self.selected_quarmtool_version.set(tags[0])
            elif not installed: updates.append(name)
        zeal_record = self.ui_versions.get('Zeal', {})
        if self.is_zeal_installed() and zeal_record.get('repo') == ANARKY_ZEAL_REPO:
            self.select_default_zeal()
            if zeal_record.get('variant') == 'private':
                latest = self.anarky_private_tag
                try:
                    if latest and beta_tag_key(latest) > beta_tag_key(zeal_record['raw']):
                        updates.append('Anarky Beta (Private) — newer internal build; install manually')
                except ValueError:
                    pass
            elif self.anarky_beta_tag:
                try:
                    if beta_tag_key(self.anarky_beta_tag) > beta_tag_key(zeal_record['raw']):
                        updates.append('Anarky Beta')
                except ValueError:
                    if self.anarky_beta_tag != zeal_record.get('raw'):
                        updates.append('Anarky Beta')
        try:
            release = fetch_release(requests, QUARMPLUS_REPO)
            self.quarmplus_version_var.set(release['tag_name'])
        except Exception as e: self.check_errors.append(str(e))
        if self.is_kaichofx_installed():
            try:
                release = fetch_release(requests, 'IraLeePNG/KaichoFX_quarm_spellparticles')
                self.version_cache['kaichofx'] = (release, time.time())
                if release_is_newer(release['tag_name'], self.ui_versions.get('KaichoFX', {})): updates.append('KaichoFX')
            except Exception as e: self.check_errors.append(str(e))
        return updates

    def refresh_zeal_binary_version(self, latest_tag=None):
        binary = Path(self.zeal_dir.get()) / 'zeal.asi'
        if not self.zeal_dir.get() or not binary.is_file():
            return
        old = self.ui_versions.get('Zeal', {})
        try:
            record = zeal_binary_record(binary, old, getattr(self, 'anarky_beta_fingerprints', []))
            if record['detection'] != 'binary_sha256' and latest_tag:
                digest = file_sha256(binary)
                key = (str(binary.resolve()), digest, latest_tag)
                checked = getattr(self, '_zeal_binary_checks', set())
                if key not in checked:
                    # Read an official archive only; never install it during detection.
                    release = fetch_release(requests, 'CoastalRedwood/Zeal', latest_tag)
                    asset = select_zip_asset(release)
                    with tempfile.TemporaryDirectory(prefix='quarmplus-zeal-verify-') as temporary:
                        archive = self._download_asset(asset, temporary)
                        expected = zeal_archive_sha256(archive)
                    if file_sha256(binary) == expected:
                        record.pop('variant', None)
                        record['repo'] = 'CoastalRedwood/Zeal'
                        record.update(raw=release['tag_name'], normalized=self.normalize_version(release['tag_name']),
                                      binary_sha256=expected, detection='binary_sha256')
                    checked.add(key)
                    self._zeal_binary_checks = checked
            if record != old:
                self.ui_versions['Zeal'] = record
                self.save_settings()
            if record['detection'] == 'settings_json':
                self.log_message('Zeal binary version unverified; using the saved version record.', 'yellow')
        except Exception as error:
            if 'record' in locals() and record != old:
                self.ui_versions['Zeal'] = record
                self.save_settings()
            self.log_message('Zeal binary verification unavailable; using locally detected or saved information: ' + str(error), 'yellow')

    # -- Buttons --
    def update_zeal_button(self):
        if not self.zeal_update_button: return
        zd = self.get_cached_version("zeal_versions", lambda: self.fetch_versions("CoastalRedwood/Zeal"))
        lat = zd["full"][0] if zd["full"] else "Unknown"; ln = self.normalize_version(lat) if lat != "Unknown" else "0.0.0"
        sel = self.selected_zeal_version.get(); cur = self.ui_versions.get("Zeal", {}).get("raw", "Unknown"); cn = self.normalize_version(cur)
        if sel == "Latest": sel = lat; self.selected_zeal_version.set(sel)
        record = self.ui_versions.get("Zeal", {})
        if sel.startswith(ANARKY_PRIVATE_PREFIX):
            tag = sel[len(ANARKY_PRIVATE_PREFIX):]
            current = (self.is_zeal_installed() and record.get('repo') == ANARKY_ZEAL_REPO
                       and record.get('variant') == 'private' and cur == tag
                       and record.get('detection') == 'binary_sha256')
            self.zeal_update_button.config(text=f'Private: {tag}' + (' ☑' if current else ''),
                                           bg='#0078D4', fg='white')
            return
        if sel.startswith(ANARKY_BETA_PREFIX):
            tag = sel[len(ANARKY_BETA_PREFIX):]
            installed = (self.is_zeal_installed() and record.get('repo') == ANARKY_ZEAL_REPO
                         and record.get('variant') != 'private')
            current = installed and cur == tag and record.get('detection') == 'binary_sha256'
            label = ('Anarky Beta: ' + tag + ' ☑') if current else ('Install Beta: ' + tag)
            self.zeal_update_button.config(text=label, bg='#0078D4' if current else 'yellow',
                                           fg='white' if current else 'black')
            return
        if self.is_zeal_installed() and record.get('repo') == ANARKY_ZEAL_REPO and sel not in ("Unknown", "Loading...", ""):
            self.zeal_update_button.config(text=f"Install Zeal ({sel})", bg="#FF9913", fg="black", activebackground="#FF9913")
            return
        if not self.is_zeal_installed(): self.zeal_update_button.config(text=f"Install Zeal ({sel})", bg="yellow", fg="black", activebackground="yellow")
        elif cur == "Unknown": self.zeal_update_button.config(text="Zeal (version unknown)", bg="#0078D4", fg="white", activebackground="#106EBE")
        elif sel in ("Unknown", "Loading...", ""): self.zeal_update_button.config(text="Zeal (?)", bg="#0078D4", fg="white", activebackground="#106EBE")
        else:
            sn = self.normalize_version(sel); sr, cr, lr = sel.lstrip("v"), cur.lstrip("v"), lat.lstrip("v")
            if cn == ln and cr == lr and sn == cn: self.zeal_update_button.config(text=f"Zeal ({cur}) \u2611", bg="#0078D4", fg="white", activebackground="#106EBE")
            elif sn == cn and sr == cr: self.zeal_update_button.config(text=f"Zeal ({cur})", bg="#FF4040", fg="white", activebackground="#CC3333")
            elif version.parse(sn) < version.parse(cn): self.zeal_update_button.config(text=f"Install Zeal ({sel})", bg="#FF9913", fg="black", activebackground="#FF9913")
            else: self.zeal_update_button.config(text=f"Install Zeal ({sel})", bg="yellow", fg="black", activebackground="yellow")

    def update_quarmtool_button(self):
        if not self.quarmtool_update_button: return
        sel = self.selected_quarmtool_version.get(); cur = self.ui_versions.get("QuarmTool", {}).get("raw", "Unknown"); cn = self.normalize_version(cur)
        lq = self.quarmtool_versions[0] if self.quarmtool_versions else "Unknown"; ln = self.normalize_version(lq) if lq != "Unknown" else "0.0.0"
        if not self.is_quarmtool_installed():
            if sel in ("Unknown", "Loading...", ""): sel = lq; self.selected_quarmtool_version.set(sel)
            self.quarmtool_update_button.config(text=f"Install QuarmTool ({sel})", bg="yellow", fg="black", activebackground="yellow")
        elif sel in ("Unknown", "Loading...", ""): self.quarmtool_update_button.config(text="QuarmTool (?)", bg="#0078D4", fg="white", activebackground="#106EBE")
        else:
            sn = self.normalize_version(sel); sr, cr, lr = sel.lstrip("v"), cur.lstrip("v"), lq.lstrip("v")
            if sn == cn and sr == cr and cn == ln: self.quarmtool_update_button.config(text=f"QuarmTool ({cur}) \u2611", bg="#0078D4", fg="white", activebackground="#106EBE")
            elif sn == cn and sr == cr: self.quarmtool_update_button.config(text=f"QuarmTool ({cur})", bg="#FF4040", fg="white", activebackground="#CC3333")
            elif version.parse(sn) < version.parse(cn): self.quarmtool_update_button.config(text=f"Install QuarmTool ({sel})", bg="#FF9913", fg="black", activebackground="#FF9913")
            else: self.quarmtool_update_button.config(text=f"Install QuarmTool ({sel})", bg="yellow", fg="black", activebackground="yellow")

    def update_quarmplus_button(self):
        if self.quarmplus_update_button:
            self.quarmplus_update_button.config(text=f'QuarmPlus {APP_VERSION}', bg='#0078D4', fg='white')

    def update_patcher_button(self):
        if not self.patcher_button: return
        inst = self.is_quarm_patcher_installed()
        self.patcher_button.config(text="Quarm Patcher \u2611" if inst else "Install Quarm Patcher", fg="white", bg="#0078D4" if inst else "#FF4040", activebackground="#106EBE" if inst else "#FF4040")

    def update_kaichofx_button(self):
        if not self.kaichofx_button: return
        current = self.ui_versions.get('KaichoFX', {}).get('raw', 'Unknown')
        cached = self.version_cache.get('kaichofx')
        newer = bool(cached and release_is_newer(cached[0]['tag_name'], self.ui_versions.get('KaichoFX', {})))
        text = 'Install KaichoFX' if not self.is_kaichofx_installed() else ('Update KaichoFX' if newer else f'KaichoFX ({current})')
        self.kaichofx_button.config(text=text, bg='yellow' if newer else '#0078D4')

    def update_pqcompanion_button(self):
        if not self.pqcompanion_button: return
        inst = self.is_pqcompanion_installed()
        self.pqcompanion_button.config(text="PQ Companion \u2611" if inst else "Install PQ Companion", fg="white", bg="#0078D4" if inst else "#FF4040", activebackground="#106EBE" if inst else "#FF4040")

    def update_dir_buttons(self):
        entries = [
            ('dir_zeal_button', 'Select Zeal Directory', self.zeal_dir.get(), 'eqgame.exe'),
            ('dir_quarmtool_button', 'Select QuarmTool Directory', self.quarmtool_dir.get(), None),
            ('dir_pqcompanion_button', 'Select PQ Companion', self.pqcompanion_dir.get(), None),
        ]
        for attribute, label, directory, required_file in entries:
            button = getattr(self, attribute, None)
            if button is None:
                continue
            selected = bool(directory and Path(directory).is_dir()
                            and (required_file is None or (Path(directory) / required_file).is_file()))
            button.config(text=label + (' \u2611' if selected else ''),
                          bg='#0078D4' if selected else '#FFD700',
                          fg='white' if selected else 'black',
                          activebackground='#106EBE' if selected else '#FFE44D',
                          activeforeground='white' if selected else 'black')

    def update_ui_selection(self):
        if "UI Selection" not in self.section_frames: return
        cm, cc = self.logger_label.cget("text"), self.logger_label.cget("fg")
        h, cf = self.section_frames["UI Selection"]; cf.destroy()
        cf = tk.Frame(h.master, bg="black")
        if self.section_states.get("UI Selection", True): cf.pack(fill=tk.X, pady=(5, 0))
        self.section_frames["UI Selection"] = (h, cf)
        for label in ["NillipussUI_1080p", "NillipussUI_1440p"]:
            inst = self.is_ui_installed(label, self.zeal_dir.get())
            tk.Button(cf, text=label, command=lambda l=label: self.install_ui_files_for_update(l), font=("Segoe UI", 10), fg="white" if inst else "black", bg="#008000" if inst else "#0078D4", activebackground="#008000" if inst else "#106EBE").pack(fill=tk.X, pady=2)
        for cn in list(self.custom_uis.keys()):
            inst = self._is_custom_ui_installed(cn)
            row = tk.Frame(cf, bg="black"); row.pack(fill=tk.X, pady=2)
            tk.Button(row, text=f"\u2605 {cn}", command=lambda n=cn: self.install_custom_ui(n), font=("Segoe UI", 10), fg="white" if inst else "black", bg="#008000" if inst else "#0078D4", activebackground="#008000" if inst else "#106EBE").pack(side=tk.LEFT, fill=tk.X, expand=True)
            tk.Button(row, text="\u270E", command=lambda n=cn: self.edit_custom_ui_path(n), font=("Segoe UI", 9), fg="white", bg="#555555", activebackground="#777777", width=2).pack(side=tk.RIGHT)
            tk.Button(row, text="\u2715", command=lambda n=cn: self.remove_custom_ui(n), font=("Segoe UI", 9), fg="white", bg="#AA0000", activebackground="#CC0000", width=2).pack(side=tk.RIGHT)
        tk.Button(cf, text="+ Add Custom UI...", command=self.add_custom_ui_dialog, font=("Segoe UI", 10, "italic"), fg="#AAAAAA", bg="#1A1A1A", activebackground="#333333", activeforeground="white").pack(fill=tk.X, pady=(5, 2))
        # Show cleanup button only if incompatible UIs are detected
        if self._has_incompatible_uis():
            tk.Button(cf, text="\u26A0 Remove Incompatible UIs", command=self.remove_incompatible_uis, font=("Segoe UI", 9), fg="#FF6666", bg="#1A1A1A", activebackground="#333333", activeforeground="#FF4444").pack(fill=tk.X, pady=(2, 2))
        self.log_message(cm, cc)

    def open_addon_page(self, repository):
        url = 'https://github.com/' + repository
        try:
            if webbrowser.open_new_tab(url):
                self.log_message('Opened ' + url, 'green')
            else:
                self.log_message('Could not open your browser: ' + url, 'yellow')
        except Exception as error:
            self.log_message('Could not open ' + url + ': ' + str(error), 'red')

    def addon_row(self, parent, repository):
        # Preserve the sidebar footprint while reserving space for the globe.
        row = tk.Frame(parent, bg='black', width=190, height=29)
        row.pack(fill=tk.X, pady=2)
        row.pack_propagate(False)
        globe = tk.Canvas(row, width=26, height=27, bg='#0078D4',
                          highlightthickness=0, cursor='hand2', takefocus=True)
        globe.pack(side=tk.RIGHT, padx=(3, 0))
        # Draw the globe so it does not depend on emoji fonts being installed.
        globe.create_oval(5, 5, 21, 21, outline='white', width=1)
        globe.create_oval(10, 5, 16, 21, outline='white', width=1)
        globe.create_line(5, 13, 21, 13, fill='white')
        globe.create_arc(5, 9, 21, 17, start=0, extent=180, outline='white', style=tk.ARC)
        action = lambda event=None: self.open_addon_page(repository)
        globe.bind('<Button-1>', action)
        globe.bind('<Return>', action)
        globe.bind('<space>', action)
        globe.bind('<Enter>', lambda event: globe.configure(bg='#106EBE'))
        globe.bind('<Leave>', lambda event: globe.configure(bg='#0078D4'))
        globe.bind('<FocusIn>', lambda event: globe.configure(highlightthickness=1, highlightbackground='white'))
        globe.bind('<FocusOut>', lambda event: globe.configure(highlightthickness=0))
        content = tk.Frame(row, bg='black')
        content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        return content

    # -- Sections --
    def create_sections(self):
        for w in self.left_frame.winfo_children(): w.destroy()
        self.section_frames.clear()
        for sn, items in [("Directory Selection", [("Select Zeal Directory", self.select_zeal_dir, "dir_zeal"), ("Select QuarmTool Directory", self.select_quarmtool_dir, "dir_quarmtool"), ("Select PQ Companion", self.select_pqcompanion_dir, "dir_pqcompanion")]),
                          ("Addons", [("Zeal", self.update_zeal, "zeal_install_button"), ("QuarmTool", self.update_quarmtool, "quarmtool_install_button"), ("PQ Companion", self.install_pqcompanion, "pqcompanion_button"), ("QuarmPlus", self.update_quarmplus, "quarmplus_install_button"), ("Quarm Patcher", self.install_quarm_patcher, "patcher_button"), ("KaichoFX", self.install_kaichofx, "kaichofx_button")]),
                          ("UI Selection", [("NillipussUI_1080p", lambda: self.install_ui_files_for_update("NillipussUI_1080p")), ("NillipussUI_1440p", lambda: self.install_ui_files_for_update("NillipussUI_1440p"))]),
                          ("Utilities", [("Apply WASD Shortcuts", self.apply_wasd_shortcuts), ("Optimize Settings", self.optimize_settings), ("Advanced Configurator", self.open_advanced_configurator)]),
                          ("Links", [("Quarm Server GIT", lambda: self.open_addon_page("SecretsOTheP/EQMacEmu")), ("Quarm Database GIT", lambda: self.open_addon_page("SecretsOTheP/quests"))])]:
            sf = tk.Frame(self.left_frame, bg="black"); sf.pack(fill=tk.X, padx=5, pady=5)
            st = self.section_states.get(sn, True)
            hdr = tk.Label(sf, text=f"{chr(0x25BC) if st else chr(0x25B6)} {sn}", font=("Segoe UI", 12, "bold"), fg="white", bg="black", cursor="hand2")
            hdr.pack(anchor="w", padx=5, pady=2); hdr.bind("<Button-1>", lambda e, n=sn: self.toggle_section(n))
            cf = tk.Frame(sf, bg="black")
            if st: cf.pack(fill=tk.X)
            self.section_frames[sn] = (hdr, cf)
            for it in items:
                if len(it) == 3:
                    _, cmd, cid = it
                    if sn == 'Addons':
                        repository = {
                            'zeal_install_button': 'CoastalRedwood/Zeal',
                            'quarmtool_install_button': 'EJWellman/QuarmTool',
                            'pqcompanion_button': 'jasonsoprovich/pq-companion',
                            'quarmplus_install_button': QUARMPLUS_REPO,
                            'patcher_button': 'blastlaster/pqdi4all',
                            'kaichofx_button': 'IraLeePNG/KaichoFX_quarm_spellparticles',
                        }[cid]
                        ifr = self.addon_row(cf, repository)
                    else:
                        ifr = tk.Frame(cf, bg="black"); ifr.pack(fill=tk.X, pady=2)
                    if cid == "dir_zeal":
                        self.dir_zeal_button = tk.Button(ifr, text="Select Zeal Directory", command=cmd, font=("Segoe UI", 10), fg="white", bg="#0078D4", activebackground="#106EBE"); self.dir_zeal_button.pack(fill=tk.X)
                    elif cid == "dir_quarmtool":
                        self.dir_quarmtool_button = tk.Button(ifr, text="Select QuarmTool Directory", command=cmd, font=("Segoe UI", 10), fg="white", bg="#0078D4", activebackground="#106EBE"); self.dir_quarmtool_button.pack(fill=tk.X)
                    elif cid == "dir_pqcompanion":
                        self.dir_pqcompanion_button = tk.Button(ifr, text="Select PQ Companion", command=cmd, font=("Segoe UI", 10), fg="white", bg="#0078D4", activebackground="#106EBE"); self.dir_pqcompanion_button.pack(fill=tk.X)
                    elif cid == "zeal_install_button":
                        zf = tk.Frame(ifr, bg="black"); zf.pack(fill=tk.X)
                        self.zeal_update_button = tk.Button(zf, text="Zeal (?)", command=cmd, width=1, font=("Segoe UI", 9), fg="white", bg="#0078D4", activebackground="#106EBE"); self.zeal_update_button.pack(side=tk.LEFT, fill=tk.X, expand=True)
                        tk.Button(zf, text="\u25BC", command=lambda: self.show_version_dropdown("Zeal", zf), font=("Segoe UI", 9), fg="white", bg="#0078D4", activebackground="#106EBE", width=1, padx=1).pack(side=tk.RIGHT)
                    elif cid == "quarmtool_install_button":
                        qf = tk.Frame(ifr, bg="black"); qf.pack(fill=tk.X)
                        self.quarmtool_update_button = tk.Button(qf, text="QuarmTool (?)", command=cmd, width=1, font=("Segoe UI", 9), fg="white", bg="#0078D4", activebackground="#106EBE"); self.quarmtool_update_button.pack(side=tk.LEFT, fill=tk.X, expand=True)
                        tk.Button(qf, text="\u25BC", command=lambda: self.show_version_dropdown("QuarmTool", qf), font=("Segoe UI", 9), fg="white", bg="#0078D4", activebackground="#106EBE", width=1, padx=1).pack(side=tk.RIGHT)
                    elif cid == "pqcompanion_button":
                        self.pqcompanion_button = tk.Button(ifr, text="Install PQ Companion", command=cmd, font=("Segoe UI", 9), fg="white", bg="#0078D4", activebackground="#106EBE"); self.pqcompanion_button.pack(fill=tk.X)
                    elif cid == "quarmplus_install_button":
                        self.quarmplus_update_button = tk.Button(ifr, text=f"QuarmPlus {APP_VERSION}", command=cmd, font=("Segoe UI", 9), fg="white", bg="#0078D4", activebackground="#106EBE"); self.quarmplus_update_button.pack(fill=tk.X)
                    elif cid == "patcher_button":
                        self.patcher_button = tk.Button(ifr, text="Install Quarm Patcher", command=cmd, font=("Segoe UI", 9), fg="white", bg="#0078D4", activebackground="#106EBE"); self.patcher_button.pack(fill=tk.X)
                    elif cid == "kaichofx_button":
                        self.kaichofx_button = tk.Button(ifr, text="Install KaichoFX", command=cmd, font=("Segoe UI", 9), fg="white", bg="#0078D4", activebackground="#106EBE"); self.kaichofx_button.pack(fill=tk.X)
                else:
                    lb, cmd = it; tk.Button(cf, text=lb, command=cmd, font=("Segoe UI", 10), fg="white", bg="#0078D4", activebackground="#106EBE").pack(fill=tk.X, pady=2)

        self.update_dir_buttons()

    def toggle_section(self, n):
        h, cf = self.section_frames[n]; cur = self.section_states.get(n, True); nw = not cur; self.section_states[n] = nw
        h.config(text=f"{chr(0x25BC) if nw else chr(0x25B6)} {n}")
        cf.pack(fill=tk.X) if nw else cf.pack_forget(); self.save_settings()

    def show_version_dropdown(self, app, pf):
        vs = self.zeal_versions if app == "Zeal" else self.quarmtool_versions
        if app == "Zeal":
            self.refresh_anarky_beta()
        if not vs and app != "Zeal": self.log_message(f"No versions for {app}.", "yellow"); return
        m = tk.Menu(self, tearoff=0, bg="black", fg="white", font=("Segoe UI", 10))
        record = self.ui_versions.get(app, {})
        cv = record.get("raw")
        if app == "Zeal":
            beta = self.anarky_beta_tag
            if beta:
                label = ANARKY_BETA_PREFIX + beta
                checked = (record.get('repo') == ANARKY_ZEAL_REPO and record.get('variant') != 'private'
                           and cv == beta and record.get('detection') == 'binary_sha256')
                m.add_command(label=label + (' *' if checked else ''),
                              command=lambda ver=label: self.select_version(app, ver))
            else:
                m.add_command(label=ANARKY_BETA_PREFIX + 'Unavailable', state='disabled')
            if record.get('repo') == ANARKY_ZEAL_REPO and record.get('variant') == 'private' and cv:
                label = ANARKY_PRIVATE_PREFIX + cv
                marker = ' * (internal)' if record.get('detection') == 'binary_sha256' else ' (internal, unverified)'
                m.add_command(label=label + marker,
                              command=lambda ver=label: self.select_version(app, ver))
            if vs: m.add_separator()
            if record.get('repo') == ANARKY_ZEAL_REPO: cv = None
        for v in vs:
            lb = f"{v} *" if cv and v.lstrip("v") == cv.lstrip("v") else v
            m.add_command(label=lb, command=lambda ver=v: self.select_version(app, ver))
        try:
            b = pf.winfo_children()[-1]; m.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height())
        except tk.TclError: pass

    @exclusive_operation
    def select_version(self, app, v):
        (self.selected_zeal_version if app == "Zeal" else self.selected_quarmtool_version).set(v)
        (self.update_zeal_button if app == "Zeal" else self.update_quarmtool_button)()

    # -- Directory (triggers version check) --
    @exclusive_operation
    def select_zeal_dir(self):
        folder = filedialog.askdirectory(title='Select EverQuest game folder')
        if not folder: return
        path = Path(folder).resolve()
        if not (path / 'eqgame.exe').is_file(): raise ValueError('That folder does not contain eqgame.exe.')
        if str(path) != self.zeal_dir.get():
            # Local versions cannot be inferred for a different installation.
            self.ui_versions = {k: v for k, v in self.ui_versions.items() if k == 'QuarmTool'}
            self.zeal_dir.set(str(path))
        self.save_settings(); self.version_cache.pop('zeal_versions', None)
        self.update_dir_buttons()
        self.initial_version_check(); self.update_patcher_button(); self.update_kaichofx_button(); self.update_dir_buttons(); self.update_ui_selection()

    @exclusive_operation
    def select_quarmtool_dir(self):
        folder = filedialog.askdirectory(title='Select QuarmTool directory')
        if not folder: return
        path = str(Path(folder).resolve())
        if path != self.quarmtool_dir.get(): self.ui_versions.pop('QuarmTool', None)
        self.quarmtool_dir.set(path); self.save_settings()
        self.version_cache.pop('quarmtool_versions', None)
        self.update_dir_buttons()
        self.initial_version_check(); self.update_dir_buttons()

    @exclusive_operation
    def select_pqcompanion_dir(self):
        d = filedialog.askdirectory(title="Select PQ Companion Directory")
        if d:
            self.pqcompanion_dir.set(d); self.save_settings()
            if self.is_pqcompanion_installed():
                self.log_message(f"PQ Companion dir: {d}", "green")
                self.run_pqcompanion_button.pack(side=tk.LEFT, padx=5)
            else:
                self.log_message(f"PQ Companion.exe not found in {d}", "yellow")
                self.run_pqcompanion_button.pack_forget()
            self.update_dir_buttons(); self.update_pqcompanion_button()

    # -- Run --
    def run_quarmtool(self):
        d = self.quarmtool_dir.get()
        if not d: self.log_message("Set QuarmTool directory.", "red"); return
        p = os.path.join(d, "QuarmTool.exe")
        if not os.path.exists(p): self.log_message("QuarmTool.exe not found.", "red"); return
        try: subprocess.Popen([p], cwd=d); self.log_message("Started QuarmTool", "green")
        except Exception as e: self.log_message(str(e), "red")

    def run_project_quarm(self):
        d = self.zeal_dir.get()
        if not d: self.log_message("Set Zeal directory.", "red"); return
        p = os.path.join(d, "eqgame.exe")
        if not os.path.exists(p): self.log_message("eqgame.exe not found.", "red"); return
        try: subprocess.Popen([p], cwd=d); self.log_message("Started Project Quarm", "green")
        except Exception as e: self.log_message(str(e), "red")

    def run_quarm_patcher(self):
        d = self.zeal_dir.get()
        if not d: self.log_message("Set Zeal directory.", "red"); return
        p = os.path.join(d, "eqemupatcher.exe")
        if not os.path.exists(p): self.log_message("Patcher not installed.", "red"); return
        try: subprocess.Popen([p], cwd=d, creationflags=subprocess.CREATE_NO_WINDOW); self.log_message("Started Patcher", "green")
        except Exception as e: self.log_message(str(e), "red")

    def run_pq_companion(self):
        d = self.pqcompanion_dir.get()
        if not d: self.log_message("Set PQ Companion directory.", "red"); return
        p = os.path.join(d, "PQ Companion.exe")
        if not os.path.exists(p): self.log_message("PQ Companion.exe not found.", "red"); return
        try: subprocess.Popen([p], cwd=d); self.log_message("Started PQ Companion", "green")
        except Exception as e: self.log_message(str(e), "red")

    # -- Updates --
    @exclusive_operation
    def check_and_install_updates(self):
        self.log_message('Checking for updates...'); self.update_progress(0)
        try:
            updates = self._check_all_updates()
            message = ('Updates available: ' + ', '.join(updates)) if updates else 'No newer releases found.'
            if self.check_errors:
                self.log_message(message + ' Some checks failed: ' + '; '.join(self.check_errors), 'yellow')
            else: self.log_message(message, '#ADD8E6' if updates else 'green')
        except Exception as e: self.log_message(f'Update check failed: {e}', 'red')
        finally:
            self.update_progress(100); self.update_zeal_button(); self.update_quarmtool_button(); self.update_quarmplus_button(); self.update_patcher_button(); self.update_kaichofx_button(); self.update_pqcompanion_button(); self.update_dir_buttons(); self.update_ui_selection()

    @exclusive_operation
    def update_zeal(self):
        folder = self.zeal_dir.get(); selected = self.selected_zeal_version.get()
        if not folder: self.log_message('Set Zeal directory.', 'red'); return
        if selected in ('Unknown', 'Loading...', ''): self.log_message('Select a release after a successful update check.', 'red'); return
        if selected.startswith(ANARKY_PRIVATE_PREFIX):
            self.log_message('Private builds are internal. Install the private ZIP manually; QuarmPlus will verify its fingerprint.', 'yellow')
            return
        beta = selected.startswith(ANARKY_BETA_PREFIX)
        repo = ANARKY_ZEAL_REPO if beta else 'CoastalRedwood/Zeal'
        if beta:
            selected = selected[len(ANARKY_BETA_PREFIX):]
            if not selected or selected == 'Unknown':
                self.log_message('No Anarky Beta release selected.', 'red'); return
        if self.check_and_update('Zeal', selected, repo, folder):
            tag = self.last_installed_tag
            self.ui_versions['Zeal'] = {'raw': tag, 'normalized': self.normalize_version(tag),
                                        'binary_sha256': file_sha256(Path(folder) / 'zeal.asi'),
                                        'detection': 'binary_sha256', 'repo': repo}
            if beta: self.ui_versions['Zeal']['variant'] = 'standard'
            self.selected_zeal_version.set(ANARKY_BETA_PREFIX + tag if beta else tag)
            if self.save_settings(): self.log_message(f'Updated Zeal to {tag}', 'green')
        else: self.log_message('Zeal update failed: ' + self.last_update_error, 'red')
        self.update_progress(100); self.update_zeal_button()

    @exclusive_operation
    def update_quarmtool(self):
        folder = self.quarmtool_dir.get(); selected = self.selected_quarmtool_version.get()
        if not folder: self.log_message('Set QuarmTool directory.', 'red'); return
        if selected in ('Unknown', 'Loading...', ''): self.log_message('Select a QuarmTool release.', 'red'); return
        if self.check_and_update('QuarmTool', selected, 'EJWellman/QuarmTool', folder):
            tag = self.last_installed_tag
            self.ui_versions['QuarmTool'] = {'raw': tag, 'normalized': self.normalize_version(tag)}
            self.selected_quarmtool_version.set(tag)
            if self.save_settings(): self.log_message(f'Updated QuarmTool to {tag}', 'green')
        else: self.log_message('QuarmTool update failed: ' + self.last_update_error, 'red')
        self.update_progress(100); self.update_quarmtool_button()

    def update_quarmplus(self):
        self.clipboard_clear(); self.clipboard_append(f"https://github.com/{QUARMPLUS_REPO}/releases/latest")
        self.log_message("QuarmPlus releases URL copied.", "green")

    @exclusive_operation
    def install_quarm_patcher(self):
        folder = self._require_game_directory()
        asset = {'name': 'QuarmPatcher.zip', 'browser_download_url': 'https://github.com/blastlaster/pqdi4all/releases/download/0.2/QuarmPatcher.zip'}
        with tempfile.TemporaryDirectory(prefix='quarmplus-patcher-') as temp:
            archive = self._download_asset(asset, temp)
            install_release_zip(archive, folder, 'Patcher')
        self.log_message('Quarm Patcher installed. Existing installs can be repaired with this button.', 'green')
        self.update_patcher_button(); self.update_progress(100)

    def install_pqcompanion(self):
        self.clipboard_clear(); self.clipboard_append("https://github.com/jasonsoprovich/pq-companion/releases/latest")
        self.log_message("PQ Companion URL copied! Download the latest .exe installer and run it.", "green")

    @exclusive_operation
    def install_kaichofx(self):
        folder = self._require_game_directory()
        release = fetch_release(requests, 'IraLeePNG/KaichoFX_quarm_spellparticles')
        asset = select_asset(release, ('.zip', '.7z'))
        with tempfile.TemporaryDirectory(prefix='quarmplus-effects-') as temp:
            temp = Path(temp)
            archive = self._download_asset(asset, temp)
            root = unwrap_single_directory(extract_archive(archive, temp / 'stage'))
            if (root / 'SpellEffects').is_dir(): root = root / 'SpellEffects'
            plan = file_map(root, Path('SpellEffects'))
            for filename, changes in [('eqclient.ini', {('Defaults', 'ShowSpellEffects'): '1'}),
                ('Zeal.ini', {('SpellEffects', 'DisableSprites'): 'TRUE', ('SpellEffects', 'BardEffects'): '2'})]:
                staged = temp / ('updated-' + filename)
                staged.write_bytes(ini_bytes(folder / filename, changes))
                plan[Path(filename)] = staged
            install_files(folder, plan)
        self.ui_versions['KaichoFX'] = {'raw': release['tag_name'], 'normalized': self.normalize_version(release['tag_name'])}
        if self.save_settings(): self.log_message(f'Installed KaichoFX ({release["tag_name"]})', 'green')
        self.update_kaichofx_button(); self.update_progress(100)

    # -- Built-in UI --
    @exclusive_operation
    def install_ui_files_for_update(self, name):
        self._require_game_directory()
        repos = {'NillipussUI_1080p': 'NilliP/NillipussUI_1080p', 'NillipussUI_1440p': 'NilliP/NillipussUI_1440p'}
        if name not in repos: raise ValueError('Unknown built-in UI.')
        release = fetch_release(requests, repos[name])
        asset = select_asset(release, ('.zip', '.7z'))
        with tempfile.TemporaryDirectory(prefix='quarmplus-ui-') as temp:
            archive = self._download_asset(asset, temp)
            folders = self._install_ui_archive(archive, name, Path(temp), custom=False)
        self.ui_versions[name] = {'raw': release['tag_name'], 'normalized': self.normalize_version(release['tag_name']), 'folders': folders}
        if self.save_settings(): self.log_message(f'Installed {name} ({release["tag_name"]})', 'green')
        self.update_ui_selection(); self.update_progress(100)

    # -- Custom UI --
    @exclusive_operation
    def add_custom_ui_dialog(self):
        dlg = AddCustomUIDialog(self); self.wait_window(dlg)
        if not dlg.result: return
        info = self._parse_custom_ui_url(dlg.result["url"], dlg.result["name"])
        if not info: self.log_message("Could not parse URL.", "red"); return
        valid_folder(info["name"])
        self.custom_uis[info["name"]] = {"url": info["url"], "type": info["type"], "repo": info.get("repo", ""), "folder": info["name"]}
        self.save_settings(); self.log_message(f"Added: {info['name']}", "green"); self.update_ui_selection()

    def _parse_custom_ui_url(self, url, dn):
        url = url.strip(); lo = url.lower()
        m = re.match(r'https?://github\.com/user-attachments/files/\d+/(.+)$', url, re.IGNORECASE)
        if m: fn = m.group(1); return {"name": dn or self._name_from_filename(fn), "url": url, "type": f"direct_{self._ext_from_filename(fn)}"}
        m = re.match(r'https?://github\.com/[^/]+/[^/]+/releases/download/[^/]+/(.+)$', url, re.IGNORECASE)
        if m: fn = m.group(1); return {"name": dn or self._name_from_filename(fn), "url": url, "type": f"direct_{self._ext_from_filename(fn)}"}
        if 'github.com' in lo and '?raw=true' in lo:
            fn = os.path.basename(urlparse(url).path); return {"name": dn or self._name_from_filename(fn), "url": url, "type": f"direct_{self._ext_from_filename(fn)}"}
        m = re.match(r'https?://github\.com/([^/]+)/([^/]+?)(?:\.git)?(?:/(?:tree|blob|releases)?.*)?$', url)
        if m and m.group(1).lower() != "user-attachments":
            o, rp = m.group(1), m.group(2); return {"name": dn or rp, "url": f"https://api.github.com/repos/{o}/{rp}/releases/latest", "type": "github", "repo": f"{o}/{rp}"}
        if 'eqinterface.com' in lo:
            p = urlparse(url); dl = url.replace('fileinfo.php', 'download.php') if 'fileinfo.php' in p.path else url
            eid = parse_qs(p.query).get('id', [''])[0]; return {"name": dn or (f"EQInterface-{eid}" if eid else "EQInterface UI"), "url": dl, "type": "eqinterface"}
        pl = urlparse(url).path.lower()
        if pl.endswith('.zip'): return {"name": dn or self._name_from_url(url), "url": url, "type": "direct_zip"}
        if pl.endswith('.7z'): return {"name": dn or self._name_from_url(url), "url": url, "type": "direct_7z"}
        if dn: return {"name": dn, "url": url, "type": "direct_zip"}
        return None

    @staticmethod
    def _ext_from_filename(filename):
        return '7z' if urlparse(filename).path.lower().endswith('.7z') else 'zip'
    @staticmethod
    def _name_from_filename(fn):
        n = os.path.splitext(fn)[0]; return re.sub(r'[-_]?(latest|release|final)$', '', n, flags=re.IGNORECASE).strip('-_ ') or "CustomUI"
    def _name_from_url(self, url): return self._name_from_filename(os.path.basename(urlparse(url).path))

    def _is_custom_ui_installed(self, name):
        if not self.zeal_dir.get() or name not in self.custom_uis: return False
        try:
            folder = valid_folder(self.custom_uis[name].get('folder', name))
            path = contained_path(Path(self.zeal_dir.get()) / 'uifiles', folder)
            return path.is_dir() and any(path.iterdir())
        except (ValueError, OSError): return False

    @exclusive_operation
    def install_custom_ui(self, name):
        self._require_game_directory()
        if name not in self.custom_uis: return
        info = self.custom_uis[name]
        valid_folder(info.get('folder', name))
        tag = None
        if info['type'] == 'github':
            release = fetch_release(requests, info['repo'])
            asset = select_asset(release, ('.zip', '.7z'))
            tag = release['tag_name']
        else:
            url = info['url']
            path = urlparse(url).path.lower()
            ext = '.7z' if path.endswith('.7z') or info['type'] == 'direct_7z' else '.zip'
            asset = {'name': 'custom' + ext, 'browser_download_url': url}
        with tempfile.TemporaryDirectory(prefix='quarmplus-custom-ui-') as temp:
            archive = self._download_asset(asset, temp)
            folders = self._install_ui_archive(archive, name, Path(temp), custom=True)
        self.ui_versions[name] = {'raw': tag or 'manual', 'normalized': self.normalize_version(tag or 'manual'), 'folders': folders}
        if self.save_settings(): self.log_message(f'Installed {name}', 'green')
        self.update_ui_selection(); self.update_progress(100)

    @exclusive_operation
    def edit_custom_ui_path(self, name):
        if name not in self.custom_uis: return
        info = self.custom_uis[name]; old = valid_folder(info.get('folder', name))
        dialog = EditUIPathDialog(self, name, old); self.wait_window(dialog)
        if not dialog.result or dialog.result == old: return
        new = valid_folder(dialog.result)
        folder = self._require_game_directory() / 'uifiles'
        source = contained_path(folder, old); target = contained_path(folder, new)
        if target.exists(): raise ValueError('That UI destination already exists; nothing was changed.')
        moved = source.is_dir()
        if moved: source.rename(target)
        info['folder'] = new
        if not self.save_settings():
            info['folder'] = old
            if moved: target.rename(source)
            return
        self.log_message('UI folder changed to ' + new, 'green')
        self.update_ui_selection()

    @exclusive_operation
    def remove_custom_ui(self, cn):
        self.custom_uis.pop(cn, None); self.ui_versions.pop(cn, None); self.save_settings(); self.log_message(f"Removed: {cn}", "yellow"); self.update_ui_selection()

    INCOMPATIBLE_UIS = ["Nemesis", "poweroftwo", "QQ", "TK_Steamworks", "vert", "WizModRyo"]

    def _has_incompatible_uis(self):
        """Check if any known incompatible UI folders exist in uifiles/."""
        zd = self.zeal_dir.get()
        if not zd: return False
        uifiles = os.path.join(zd, "uifiles")
        if not os.path.isdir(uifiles): return False
        existing = {d.lower() for d in os.listdir(uifiles) if os.path.isdir(os.path.join(uifiles, d))}
        return any(name.lower() in existing for name in self.INCOMPATIBLE_UIS)

    @exclusive_operation
    def remove_incompatible_uis(self):
        game = self._require_game_directory()
        folder = game / 'uifiles'
        if not folder.is_dir(): return
        existing = {p.name.lower(): p for p in folder.iterdir() if p.is_dir()}
        targets = [existing[name.lower()] for name in self.INCOMPATIBLE_UIS if name.lower() in existing]
        if not targets:
            self.log_message('No known incompatible UIs found.', 'green'); return
        backup = game / ('QuarmPlus-UI-Backup-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
        backup.mkdir()
        for target in targets: target.rename(backup / target.name)
        self.log_message('Incompatible UIs moved out of uifiles. Recovery copies: ' + str(backup), 'green')
        self.update_ui_selection()
    def get_cached_version(self, key, fetch):
        if key in self.version_cache:
            value, when = self.version_cache[key]
            if time.time() - when < CACHE_DURATION: return value
        try:
            value = fetch()
            self.version_cache[key] = (value, time.time())
            return value
        except Exception as e:
            if not hasattr(self, 'check_errors'): self.check_errors = []
            self.check_errors.append(str(e))
            self.log_message(str(e), 'yellow')
            return {'full': [], 'beta': []} if key == 'zeal_versions' else []

    def fetch_versions(self, repo):
        response = requests.get(f'https://api.github.com/repos/{repo}/releases', timeout=(10, 30))
        if response.status_code != 200:
            raise RuntimeError(f'GitHub release check for {repo} failed: HTTP {response.status_code}')
        data = response.json()
        if not isinstance(data, list): raise ValueError('Invalid GitHub release list.')
        tags = [r['tag_name'] for r in data if not r.get('prerelease') and not r.get('draft') and r.get('tag_name') and not any(x in r['tag_name'].lower() for x in ('alpha', 'beta', '-rc'))]
        return {'full': tags, 'beta': []} if repo == 'CoastalRedwood/Zeal' else tags

    def normalize_version(self, text):
        return normalized_version(text)

    # -- Download --
    def download_with_retry(self, url, path, retries=3):
        if urlparse(url).scheme.lower() != 'https':
            self.log_message('Download rejected: an HTTPS URL is required.', 'red'); return False
        for attempt in range(retries):
            try:
                self.log_message(f'Downloading ({attempt + 1}/{retries})...')
                with requests.get(url, stream=True, timeout=(10, 30), allow_redirects=True) as response:
                    if response.status_code != 200: raise RuntimeError(f'HTTP {response.status_code}')
                    if urlparse(response.url).scheme.lower() != 'https': raise RuntimeError('Download redirected to an insecure URL.')
                    total = int(response.headers.get('content-length', 0))
                    limit = 1024 ** 3
                    if total > limit: raise RuntimeError('Archive download exceeds the 1 GiB limit.')
                    downloaded = 0
                    with open(path, 'wb') as output:
                        for chunk in response.iter_content(65536):
                            if chunk:
                                downloaded += len(chunk)
                                if downloaded > limit: raise RuntimeError('Archive download exceeds the 1 GiB limit.')
                                output.write(chunk)
                                if total: self.update_progress(downloaded / total * 100)
                    if total and downloaded != total: raise RuntimeError('Incomplete download.')
                    if not downloaded: raise RuntimeError('Downloaded file is empty.')
                return True
            except Exception as error:
                self.log_message(f'Download attempt {attempt + 1} failed: {error}', 'red')
                Path(path).unlink(missing_ok=True)
                if attempt + 1 == retries: return False
                time.sleep(min(2 ** attempt, 4))
        return False

    def check_and_update(self, app, selected, repo, folder):
        self.last_update_error = ''
        try:
            if app == 'Zeal': self._require_game_directory()
            release = fetch_release(requests, repo, selected)
            manifest = read_release_manifest(requests, release) if repo == ANARKY_ZEAL_REPO else None
            build = manifest['builds']['standard'] if manifest else None
            asset = exact_beta_asset(release, build['asset']) if build else select_zip_asset(release)
            with tempfile.TemporaryDirectory(prefix='quarmplus-download-') as temp:
                archive = self._download_asset(asset, temp)
                if build and (file_sha256(archive) != build['zip_sha256'] or zeal_archive_sha256(archive) != build['zeal_sha256']):
                    raise ValueError('Standard beta ZIP or binary hash does not match its release manifest.')
                install_release_zip(archive, folder, app)
            self.last_installed_tag = release['tag_name']
            return True
        except Exception as e:
            self.last_update_error = str(e)
            self.log_message(f'{app} update error: {e}', 'red')
            return False

    def _require_game_directory(self):
        folder = Path(self.zeal_dir.get())
        if not self.zeal_dir.get() or not (folder / 'eqgame.exe').is_file():
            raise ValueError('Select the EverQuest folder containing eqgame.exe.')
        return folder.resolve()

    def _download_asset(self, asset, directory):
        url = asset['browser_download_url']
        if not url.startswith('https://'): raise ValueError('Downloads require an HTTPS URL.')
        ext = '.7z' if asset['name'].lower().endswith('.7z') else '.zip'
        path = Path(directory) / ('download' + ext)
        if not self.download_with_retry(url, str(path)):
            raise RuntimeError('Download failed after retries. See the persistent log for details.')
        return path

    def _install_ui_archive(self, archive, name, temporary, custom=False):
        game = self._require_game_directory()
        raw = extract_archive(archive, temporary / 'stage')
        root = raw
        if (root / 'uifiles').is_dir():
            root = root / 'uifiles'
        if not any(p.suffix.lower() == '.xml' for p in root.rglob('*') if p.is_file()):
            raise ValueError('UI archive contains no XML files.')
        if custom:
            direct_xml = any(p.is_file() and p.suffix.lower() == '.xml' for p in root.iterdir())
            ui_roots = [p for p in root.iterdir() if p.is_dir()
                        and any(f.is_file() and f.suffix.lower() == '.xml' for f in p.rglob('*'))]
            if not direct_xml and len(ui_roots) != 1:
                raise ValueError('Custom UI package must contain one identifiable UI folder.')
            payload = root if direct_xml else ui_roots[0]
            # Peel packaging-only wrappers, keeping texture/font siblings inside the UI.
            while not any(p.is_file() and p.suffix.lower() == '.xml' for p in payload.iterdir()):
                children = list(payload.iterdir())
                if len(children) != 1 or not children[0].is_dir():
                    raise ValueError('Ambiguous nested custom UI package layout.')
                payload = children[0]
            folder = valid_folder(self.custom_uis[name].get('folder', name))
            folders = [folder]
            plan = file_map(payload, Path('uifiles') / folder)
        elif any(p.is_file() and p.suffix.lower() == '.xml' for p in root.iterdir()):
            folder = valid_folder(name)
            folders = [folder]
            plan = file_map(root, Path('uifiles') / folder)
        else:
            folders = [valid_folder(p.name) for p in root.iterdir() if p.is_dir()
                       and any(f.is_file() and f.suffix.lower() == '.xml' for f in p.rglob('*'))]
            if not folders: raise ValueError('UI archive contains no folders.')
            plan = file_map(root, Path('uifiles'))
        config = game / 'eqclient.ini'
        if config.exists():
            staged = temporary / 'updated-eqclient.ini'
            staged.write_bytes(ini_bytes(config, {}, [('Options', 'EQOptionsWindow')]))
            plan[Path('eqclient.ini')] = staged
        install_files(game, plan)
        return folders

    # -- State --
    def is_ui_installed(self, name, folder):
        if not folder: return False
        stored = self.ui_versions.get(name, {}).get('folders', [])
        names = stored or {'NillipussUI_1080p': ['Nillipuss UI 1080p', 'NillipussUI_1080p'], 'NillipussUI_1440p': ['Nillipuss UI 1440p', 'NillipussUI_1440p']}.get(name, [name])
        try:
            paths = [contained_path(Path(folder) / 'uifiles', valid_folder(n)) for n in names]
            return bool(paths) and all(p.is_dir() and any(p.iterdir()) for p in paths) if stored else any(p.is_dir() and any(p.iterdir()) for p in paths)
        except (OSError, ValueError): return False

    def is_zeal_installed(self):
        zd = self.zeal_dir.get(); return bool(zd) and all(os.path.exists(os.path.join(zd, f)) for f in ["zeal.asi", "eqgame.exe"])
    def is_quarmtool_installed(self):
        d = self.quarmtool_dir.get(); return bool(d) and os.path.exists(os.path.join(d, "QuarmTool.exe"))
    def is_quarm_patcher_installed(self):
        zd = self.zeal_dir.get(); return bool(zd) and os.path.exists(os.path.join(zd, "eqemupatcher.exe"))
    def is_kaichofx_installed(self):
        zd = self.zeal_dir.get()
        if not zd: return False
        return os.path.isdir(os.path.join(zd, "SpellEffects")) and "KaichoFX" in self.ui_versions
    def is_pqcompanion_installed(self):
        d = self.pqcompanion_dir.get(); return bool(d) and os.path.exists(os.path.join(d, "PQ Companion.exe"))

    def delete_equi_options_window(self, folder):
        update_ini(Path(folder) / 'eqclient.ini', {}, [('Options', 'EQOptionsWindow')])

    # -- Utilities --
    @exclusive_operation
    def open_advanced_configurator(self):
        folder = self._require_game_directory()
        try: AdvancedConfiguratorWindow(self, str(folder))
        except Exception as error: self.log_message(f'Cannot open configurator: {error}', 'red')

    @exclusive_operation
    def apply_wasd_shortcuts(self):
        folder = self._require_game_directory()
        values = {'KEYMAP_FORWARD': 'w', 'KEYMAP_BACK': 's', 'KEYMAP_RIGHT': 'd', 'KEYMAP_LEFT': 'a', 'KEYMAP_AUTOPRIM': 'q', 'KEYMAP_DUCK': 'l', 'KEYMAP_AUTORUN': '\\', 'KEYMAP_CycleTargetNPC': 'TAB', 'KEYMAP_CycleTargetPC': 'F1', 'KEYMAP_TARGETME': 'F3', 'KEYMAP_TARGETPC': 'F2', 'KEYMAP_SIT_STAND': 'x', 'KEYMAP_JUMP': 'SPACE'}
        update_ini(folder / 'eqclient.ini', {('KeyMaps', k): v for k, v in values.items()})
        self.log_message('WASD shortcuts applied; previous file retained as eqclient.ini.bak.', 'green')

    @exclusive_operation
    def optimize_settings(self):
        folder = self._require_game_directory()
        changes = {('VideoMode', 'Width'): str(self.winfo_screenwidth()), ('VideoMode', 'Height'): str(self.winfo_screenheight()),
            ('VideoMode', 'BitsPerPixel'): '32', ('VideoMode', 'RefreshRate'): '60',
            ('Defaults', 'NewUI'): 'TRUE', ('Defaults', 'OldUI'): 'FALSE', ('Defaults', 'TextureCache'): 'FALSE',
            ('Options', 'MaxFPS'): '144', ('Options', 'MaxBGFPS'): '60', ('Options', 'NoFPSLimiter'): 'FALSE'}
        update_ini(folder / 'eqclient.ini', changes)
        self.log_message('Video/FPS preset applied. Zeal map, raid, fonts, and nameplate preferences were preserved.', 'green')


if __name__ == "__main__":
    app = ModernLoadingScreen()
    app.mainloop()
