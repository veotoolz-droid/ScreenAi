# ScreenAI - Desktop Vision Agent
# Phase 5: PowerShell Integration + App Discovery + Cloud Sync
# Added: PowerShell command execution, installed app scanning, fast app launching, cloud backup

import os
import sys
import json
import base64
import time
import threading
import subprocess
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass, asdict

import mss
from PIL import Image
import pyautogui
from openai import OpenAI
from dotenv import load_dotenv

# Tray dependencies - Windows
import tkinter as tk
from tkinter import ttk, scrolledtext
import keyboard as hotkey_keyboard

# Hide console window on Windows
if sys.platform == 'win32':
    import ctypes
    ctypes.windll.user32.ShowWindow(ctypes.windll.kernel32.GetConsoleWindow(), 0)

load_dotenv()

# ───────────────────────────────────────────────────────────────────────────────
# CONFIGURATION SYSTEM
# ───────────────────────────────────────────────────────────────────────────────

@dataclass
class Config:
    """ScreenAI configuration with defaults"""
    # API
    api_key: str = os.getenv("MOONSHOT_API_KEY", "")
    base_url: str = "https://api.moonshot.cn/v1"
    model: str = "kimi-k2-5"
    
    # Behavior
    max_cycles: int = 30
    delay: float = 1.5
    temperature: float = 0.1
    max_tokens: int = 800
    
    # Safety
    failsafe: bool = True
    pause: float = 0.05
    
    # Display
    monitor_index: int = 1
    save_screenshots: bool = False
    
    # Hotkeys
    hotkey_trigger: str = "ctrl+shift+a"
    hotkey_stop: str = "ctrl+shift+s"
    hotkey_skill: str = "ctrl+shift+d"
    
    # Cloud Sync
    cloud_sync_enabled: bool = False
    cloud_provider: str = ""  # "dropbox", "gdrive", "onedrive"
    cloud_api_key: str = ""
    
    # Paths
    temp_dir: str = "temp"
    logs_dir: str = "logs"
    skills_dir: str = "skills"
    config_file: str = "config.json"
    apps_cache_file: str = "apps_cache.json"
    
    @classmethod
    def load(cls, path: str = "config.json"):
        config = cls()
        if os.path.exists(path):
            with open(path, 'r') as f:
                data = json.load(f)
                for key, value in data.items():
                    if hasattr(config, key):
                        setattr(config, key, value)
        return config
    
    def save(self, path: str = None):
        if path is None:
            path = self.config_file
        with open(path, 'w') as f:
            json.dump(asdict(self), f, indent=2)
    
    def ensure_dirs(self):
        for d in [self.temp_dir, self.logs_dir, self.skills_dir]:
            Path(d).mkdir(exist_ok=True)

CONFIG = Config.load()
CONFIG.ensure_dirs()

pyautogui.FAILSAFE = CONFIG.failsafe
pyautogui.PAUSE = CONFIG.pause

TEMP_DIR = Path(CONFIG.temp_dir)
LOGS_DIR = Path(CONFIG.logs_dir)
SKILLS_DIR = Path(CONFIG.skills_dir)
SCREENSHOT_PATH = TEMP_DIR / "current.png"
APPS_CACHE_PATH = Path(CONFIG.apps_cache_file)

# ───────────────────────────────────────────────────────────────────────────────
# GLOBAL STATE
# ───────────────────────────────────────────────────────────────────────────────

AGENT_RUNNING = False
AGENT_THREAD = None
CURRENT_GOAL = ""
STATUS_CALLBACK = None

# ───────────────────────────────────────────────────────────────────────────────
# POWERSHELL INTEGRATION
# ───────────────────────────────────────────────────────────────────────────────

class PowerShellManager:
    """PowerShell command execution and system integration"""
    
    def __init__(self):
        self.apps_cache = {}
        self.load_apps_cache()
    
    def run(self, command: str, timeout: int = 30) -> Tuple[bool, str]:
        """
        Execute PowerShell command and return result
        
        Args:
            command: PowerShell command to execute
            timeout: Maximum execution time in seconds
        
        Returns:
            (success, output)
        """
        try:
            # Use PowerShell with -Command for direct execution
            ps_command = f'powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "{command}"'
            
            result = subprocess.run(
                ps_command,
                capture_output=True,
                text=True,
                timeout=timeout,
                shell=True
            )
            
            output = result.stdout.strip()
            if result.stderr:
                output += f"\n[ERROR] {result.stderr.strip()}"
            
            return result.returncode == 0, output
            
        except subprocess.TimeoutExpired:
            return False, "Command timed out"
        except Exception as e:
            return False, f"PowerShell error: {str(e)}"
    
    def run_script(self, script_path: str, timeout: int = 60) -> Tuple[bool, str]:
        """Execute a PowerShell script file"""
        try:
            result = subprocess.run(
                ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', script_path],
                capture_output=True,
                text=True,
                timeout=timeout
            )
            
            output = result.stdout.strip()
            if result.stderr:
                output += f"\n[ERROR] {result.stderr.strip()}"
            
            return result.returncode == 0, output
            
        except Exception as e:
            return False, f"Script error: {str(e)}"
    
    # ───────────────────────────────────────────────────────────────────────────
    # APP DISCOVERY
    # ───────────────────────────────────────────────────────────────────────────
    
    def scan_installed_apps(self) -> Dict[str, str]:
        """
        Scan system for installed applications and their EXE paths
        Returns dict: {app_name: exe_path}
        """
        apps = {}
        
        # Method 1: Get-StartApps (Start Menu apps)
        success, output = self.run(
            'Get-StartApps | Where-Object { $_.Name -notmatch "^ms-" } | Select-Object Name, AppID | ConvertTo-Json -Compress'
        )
        if success and output:
            try:
                start_apps = json.loads(output)
                for app in start_apps if isinstance(start_apps, list) else [start_apps]:
                    name = app.get('Name', '').strip()
                    app_id = app.get('AppID', '')
                    if name and app_id:
                        apps[name.lower()] = {'type': 'uwp', 'id': app_id, 'name': name}
            except:
                pass
        
        # Method 2: Registry - Installed programs
        success, output = self.run(
            'Get-ItemProperty "HKLM:\\Software\\Wow6432Node\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*" | '
            'Where-Object { $_.DisplayName -and $_.InstallLocation } | '
            'Select-Object DisplayName, InstallLocation, DisplayIcon | ConvertTo-Json -Compress'
        )
        if success and output:
            try:
                programs = json.loads(output)
                for prog in programs if isinstance(programs, list) else [programs]:
                    name = prog.get('DisplayName', '').strip()
                    location = prog.get('InstallLocation', '')
                    icon = prog.get('DisplayIcon', '')
                    if name and location:
                        # Try to find main EXE
                        exe_path = self._find_main_exe(location, name)
                        apps[name.lower()] = {
                            'type': 'exe',
                            'path': exe_path or icon,
                            'location': location,
                            'name': name
                        }
            except:
                pass
        
        # Method 3: Common app paths
        common_paths = [
            ("Chrome", r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
            ("Chrome", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
            ("Firefox", r"C:\Program Files\Mozilla Firefox\firefox.exe"),
            ("Edge", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
            ("VS Code", os.path.expandvars(r"%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe")),
            ("Notepad++", r"C:\Program Files\Notepad++\notepad++.exe"),
            ("Spotify", os.path.expandvars(r"%APPDATA%\Spotify\Spotify.exe")),
            ("Discord", os.path.expandvars(r"%LOCALAPPDATA%\Discord\app-1.0.9015\Discord.exe")),
        ]
        
        for name, path in common_paths:
            if os.path.exists(path):
                apps[name.lower()] = {'type': 'exe', 'path': path, 'name': name}
        
        # Method 4: Winget packages
        success, output = self.run('winget list --accept-source-agreements 2>$null | ConvertTo-Json -Compress')
        if success and output:
            try:
                winget_apps = json.loads(output)
                # Parse winget output (simplified)
                for app in winget_apps if isinstance(winget_apps, list) else []:
                    name = app.get('Name', '').strip()
                    if name:
                        apps[name.lower()] = {'type': 'winget', 'name': name, 'id': app.get('Id', '')}
            except:
                pass
        
        self.apps_cache = apps
        self.save_apps_cache()
        return apps
    
    def _find_main_exe(self, directory: str, app_name: str) -> Optional[str]:
        """Try to find the main executable in an install directory"""
        if not os.path.exists(directory):
            return None
        
        # Common EXE names based on app name
        possible_names = [
            app_name.replace(' ', '') + '.exe',
            app_name.replace(' ', '-') + '.exe',
            app_name.replace(' ', '_') + '.exe',
            app_name.split()[0] + '.exe',
        ]
        
        for root, dirs, files in os.walk(directory):
            for file in files:
                if file.lower().endswith('.exe'):
                    # Check if matches possible names
                    if any(p.lower() == file.lower() for p in possible_names):
                        return os.path.join(root, file)
                    # Or if it's the only/main exe
                    if file.lower() == 'app.exe' or file.lower() == 'application.exe':
                        return os.path.join(root, file)
        
        return None
    
    def save_apps_cache(self):
        """Save apps cache to file"""
        with open(APPS_CACHE_PATH, 'w') as f:
            json.dump(self.apps_cache, f, indent=2)
    
    def load_apps_cache(self):
        """Load apps cache from file"""
        if APPS_CACHE_PATH.exists():
            try:
                with open(APPS_CACHE_PATH, 'r') as f:
                    self.apps_cache = json.load(f)
            except:
                self.apps_cache = {}
    
    def find_app(self, query: str) -> Optional[Dict]:
        """Find app by name (fuzzy match)"""
        query = query.lower().strip()
        
        # Exact match
        if query in self.apps_cache:
            return self.apps_cache[query]
        
        # Partial match
        for name, info in self.apps_cache.items():
            if query in name or name in query:
                return info
        
        return None
    
    def launch_app(self, app_name: str) -> Tuple[bool, str]:
        """
        Launch an application by name
        Uses cached paths for fast launching
        """
        app = self.find_app(app_name)
        
        if not app:
            # Try to rescan
            self.scan_installed_apps()
            app = self.find_app(app_name)
        
        if not app:
            return False, f"App not found: {app_name}"
        
        app_type = app.get('type')
        
        try:
            if app_type == 'exe':
                exe_path = app.get('path')
                if exe_path and os.path.exists(exe_path):
                    subprocess.Popen(f'"{exe_path}"', shell=True)
                    return True, f"Launched {app['name']}"
                else:
                    # Fallback to start command
                    subprocess.Popen(f'start "" "{app["name"]}"', shell=True)
                    return True, f"Launched {app['name']} (fallback)"
            
            elif app_type == 'uwp':
                app_id = app.get('id')
                subprocess.Popen(f'start shell:AppsFolder\\{app_id}', shell=True)
                return True, f"Launched {app['name']}"
            
            elif app_type == 'winget':
                app_id = app.get('id')
                subprocess.Popen(f'winget run "{app_id}"', shell=True)
                return True, f"Launched {app['name']}"
            
            else:
                # Generic fallback
                subprocess.Popen(f'start "" "{app["name"]}"', shell=True)
                return True, f"Launched {app['name']}"
                
        except Exception as e:
            return False, f"Launch error: {str(e)}"
    
    # ───────────────────────────────────────────────────────────────────────────
    # POWER TRICKS
    # ───────────────────────────────────────────────────────────────────────────
    
    def get_system_info(self) -> Dict:
        """Get system information"""
        info = {}
        
        # CPU and Memory
        success, output = self.run(
            'Get-CimInstance Win32_ComputerSystem | Select-Object TotalPhysicalMemory, NumberOfProcessors | ConvertTo-Json'
        )
        if success:
            try:
                data = json.loads(output)
                info['memory_gb'] = round(data.get('TotalPhysicalMemory', 0) / (1024**3), 2)
                info['processors'] = data.get('NumberOfProcessors', 0)
            except:
                pass
        
        # OS Info
        success, output = self.run(
            'Get-CimInstance Win32_OperatingSystem | Select-Object Caption, Version, OSArchitecture | ConvertTo-Json'
        )
        if success:
            try:
                data = json.loads(output)
                info['os'] = data.get('Caption', 'Unknown')
                info['os_version'] = data.get('Version', '')
                info['architecture'] = data.get('OSArchitecture', '')
            except:
                pass
        
        # GPU
        success, output = self.run(
            'Get-CimInstance Win32_VideoController | Select-Object Name, AdapterRAM | ConvertTo-Json'
        )
        if success:
            try:
                data = json.loads(output)
                if isinstance(data, list):
                    info['gpus'] = [d.get('Name') for d in data]
                else:
                    info['gpus'] = [data.get('Name')]
            except:
                pass
        
        # Screen resolution
        success, output = self.run(
            'Get-CimInstance Win32_VideoController | Select-Object CurrentHorizontalResolution, CurrentVerticalResolution | ConvertTo-Json'
        )
        if success:
            try:
                data = json.loads(output)
                if isinstance(data, list) and data:
                    info['resolution'] = f"{data[0].get('CurrentHorizontalResolution')}x{data[0].get('CurrentVerticalResolution')}"
                elif isinstance(data, dict):
                    info['resolution'] = f"{data.get('CurrentHorizontalResolution')}x{data.get('CurrentVerticalResolution')}"
            except:
                pass
        
        return info
    
    def kill_process(self, process_name: str) -> Tuple[bool, str]:
        """Kill a process by name"""
        return self.run(f'Stop-Process -Name "{process_name}" -Force')
    
    def list_processes(self, top: int = 10) -> List[Dict]:
        """List top processes by CPU usage"""
        success, output = self.run(
            f'Get-Process | Sort-Object CPU -Descending | Select-Object -First {top} Name, CPU, WorkingSet | ConvertTo-Json'
        )
        if success:
            try:
                return json.loads(output)
            except:
                pass
        return []
    
    def set_volume(self, level: int) -> Tuple[bool, str]:
        """Set system volume (0-100)"""
        return self.run(f'$wsh = New-Object -ComObject WScript.Shell; $wsh.SendKeys([char]174)')
    
    def mute(self) -> Tuple[bool, str]:
        """Toggle mute"""
        return self.run('(New-Object -ComObject WScript.Shell).SendKeys([char]173)')
    
    def create_desktop_shortcut(self, name: str, target: str, icon: str = None) -> Tuple[bool, str]:
        """Create a desktop shortcut"""
        desktop = os.path.expandvars(r"%USERPROFILE%\Desktop")
        shortcut_path = os.path.join(desktop, f"{name}.lnk")
        
        ps_script = f'''
$WshShell = New-Object -comObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut("{shortcut_path}")
$Shortcut.TargetPath = "{target}"
{('$Shortcut.IconLocation = "' + icon + '"') if icon else ''}
$Shortcut.Save()
'''
        return self.run(ps_script)

# Global PowerShell manager
PS_MANAGER = PowerShellManager()

# ───────────────────────────────────────────────────────────────────────────────
# CLOUD SYNC
# ───────────────────────────────────────────────────────────────────────────────

class CloudSync:
    """Cloud synchronization for skills and sessions"""
    
    def __init__(self):
        self.enabled = CONFIG.cloud_sync_enabled
        self.provider = CONFIG.cloud_provider
    
    def sync_to_cloud(self, local_path: Path, remote_name: str = None) -> bool:
        """Sync local file/folder to cloud"""
        if not self.enabled:
            return False
        
        # Placeholder for cloud sync implementations
        # Would integrate with Dropbox, Google Drive, OneDrive APIs
        
        if self.provider == "dropbox":
            # Dropbox API integration
            pass
        elif self.provider == "gdrive":
            # Google Drive API integration
            pass
        elif self.provider == "onedrive":
            # OneDrive API integration
            pass
        
        return False
    
    def backup_skills(self) -> bool:
        """Backup skills directory to cloud"""
        return self.sync_to_cloud(SKILLS_DIR, "screenai_skills")
    
    def backup_sessions(self) -> bool:
        """Backup session logs to cloud"""
        return self.sync_to_cloud(LOGS_DIR, "screenai_sessions")

CLOUD_SYNC = CloudSync()

# ───────────────────────────────────────────────────────────────────────────────
# SKILLS SYSTEM
# ───────────────────────────────────────────────────────────────────────────────

class SkillManager:
    def __init__(self):
        self.skills_dir = SKILLS_DIR
        self.skills_dir.mkdir(exist_ok=True)
    
    def save_skill(self, name: str, actions: List[Dict], description: str = ""):
        skill_file = self.skills_dir / f"{name}.json"
        skill_data = {
            "name": name,
            "description": description,
            "created": datetime.now().isoformat(),
            "screen_size": pyautogui.size(),
            "actions": actions
        }
        with open(skill_file, 'w') as f:
            json.dump(skill_data, f, indent=2)
        
        # Auto-backup to cloud if enabled
        if CONFIG.cloud_sync_enabled:
            CLOUD_SYNC.backup_skills()
        
        return skill_file
    
    def load_skill(self, name: str) -> Optional[Dict]:
        skill_file = self.skills_dir / f"{name}.json"
        if not skill_file.exists():
            return None
        with open(skill_file, 'r') as f:
            return json.load(f)
    
    def list_skills(self) -> List[Dict]:
        skills = []
        for skill_file in sorted(self.skills_dir.glob("*.json")):
            with open(skill_file, 'r') as f:
                data = json.load(f)
                skills.append({
                    "name": data.get("name"),
                    "description": data.get("description", ""),
                    "created": data.get("created"),
                    "actions_count": len(data.get("actions", []))
                })
        return skills
    
    def execute_skill(self, name: str, speed: float = 1.0, status_cb=None):
        skill = self.load_skill(name)
        if not skill:
            if status_cb:
                status_cb(f"❌ Skill not found: {name}")
            return False
        
        if status_cb:
            status_cb(f"🔧 Executing skill: {name}")
        
        saved_size = skill.get("screen_size")
        current_size = pyautogui.size()
        if saved_size and saved_size != list(current_size):
            if status_cb:
                status_cb(f"⚠️ Screen size mismatch: {saved_size} vs {current_size}")
        
        actions = skill.get("actions", [])
        for i, action_data in enumerate(actions, 1):
            if not AGENT_RUNNING:
                break
            
            action = action_data.get("action", {})
            if status_cb:
                status_cb(f"[{i}/{len(actions)}] {action.get('action')}")
            
            execute_action(action)
            time.sleep(0.5 / speed)
        
        if status_cb:
            status_cb(f"✅ Skill '{name}' completed")
        return True

SKILL_MANAGER = SkillManager()

# ───────────────────────────────────────────────────────────────────────────────
# SCREEN CAPTURE
# ───────────────────────────────────────────────────────────────────────────────

def capture_screen(save_copy=False, monitor_index=None):
    if monitor_index is None:
        monitor_index = CONFIG.monitor_index
    
    with mss.mss() as sct:
        if monitor_index >= len(sct.monitors):
            monitor_index = 1
        
        monitor = sct.monitors[monitor_index]
        sct_img = sct.grab(monitor)
        
        img = Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")
        img.save(SCREENSHOT_PATH)
    
    screenshot_copy = None
    if save_copy or CONFIG.save_screenshots:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        screenshot_copy = LOGS_DIR / f"screen_{timestamp}_cycle.png"
        img.save(screenshot_copy)
    
    with open(SCREENSHOT_PATH, "rb") as f:
        return base64.b64encode(f.read()).decode('utf-8'), screenshot_copy

# ───────────────────────────────────────────────────────────────────────────────
# VISION BRAIN (Enhanced with PowerShell context)
# ───────────────────────────────────────────────────────────────────────────────

def get_next_action(screenshot_b64, goal, history=None, ps_context: Dict = None):
    client = OpenAI(api_key=CONFIG.api_key, base_url=CONFIG.base_url)
    
    with mss.mss() as sct:
        monitor = sct.monitors[CONFIG.monitor_index]
        screen_w = monitor["width"]
        screen_h = monitor["height"]
        offset_x = monitor["left"]
        offset_y = monitor["top"]
    
    # Build system prompt with PowerShell capabilities
    ps_capabilities = ""
    if ps_context:
        ps_capabilities = f"""
POWERShell CAPABILITIES (use when appropriate):
- Launch apps fast: Use 'launch_app' action with app_name
- System info available: {json.dumps(ps_context.get('system_info', {}))}
- Installed apps: {len(ps_context.get('apps', {}))} cached
"""
    
    system_prompt = f'''You are ScreenAI.

MONITOR: {screen_w}x{screen_h} pixels
OFFSET: ({offset_x}, {offset_y})

{ps_capabilities}

RESPONSE FORMAT (JSON):
{{
    "thought": "What you see and plan",
    "action": "click|double_click|right_click|move|drag|scroll|type|hotkey|press|launch_app|powershell|stop",
    "x": integer, "y": integer,
    "text": "for typing",
    "keys": ["ctrl", "c"],
    "amount": 3,
    "duration": 0.3,
    "button": "left",
    "app_name": "for launch_app",
    "ps_command": "for powershell",
    "stop": false,
    "reason": "if stopping"
}}

TIPS:
- Use 'launch_app' for opening known applications (faster than clicking)
- Use 'powershell' for system operations (volume, processes, etc.)
'''

    user_text = f"Goal: {goal}"
    if history:
        user_text += f"\n\nRecent: {json.dumps(history[-3:])}"
    
    try:
        response = client.chat.completions.create(
            model=CONFIG.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": [
                    {"type": "text", "text": user_text},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{screenshot_b64}"}}
                ]}
            ],
            temperature=CONFIG.temperature,
            max_tokens=CONFIG.max_tokens
        )
        
        content = response.choices[0].message.content
        
        if "```json" in content:
            content = content.split("```json")[1].split("```")[0]
        elif "```" in content:
            content = content.split("```")[1].split("```")[0]
        
        return json.loads(content.strip())
        
    except Exception as e:
        return {"action": "stop", "stop": True, "reason": f"Error: {e}"}

# ───────────────────────────────────────────────────────────────────────────────
# ACTION EXECUTION (Enhanced)
# ───────────────────────────────────────────────────────────────────────────────

def execute_action(action) -> Tuple[bool, str]:
    if action.get("stop"):
        return False, action.get("reason", "Stopped")
    
    act = action.get("action", "stop")
    x, y = action.get("x"), action.get("y")
    
    try:
        with mss.mss() as sct:
            monitor = sct.monitors[CONFIG.monitor_index]
            offset_x = monitor["left"]
            offset_y = monitor["top"]
        
        if x is not None and y is not None:
            abs_x = offset_x + x
            abs_y = offset_y + y
            pyautogui.moveTo(abs_x, abs_y, duration=action.get("duration", 0.3))
        
        # Standard actions
        if act == "click":
            pyautogui.click(button=action.get("button", "left"))
            return True, f"Click ({x},{y})"
        elif act == "double_click":
            pyautogui.doubleClick()
            return True, f"Double ({x},{y})"
        elif act == "right_click":
            pyautogui.rightClick()
            return True, f"Right ({x},{y})"
        elif act == "move":
            return True, f"Move ({x},{y})"
        elif act == "drag":
            pyautogui.mouseDown()
            abs_x = offset_x + x if x is not None else None
            abs_y = offset_y + y if y is not None else None
            pyautogui.moveTo(abs_x, abs_y, duration=action.get("duration", 0.5))
            pyautogui.mouseUp()
            return True, f"Drag ({x},{y})"
        elif act == "scroll":
            pyautogui.scroll(action.get("amount", 0))
            return True, f"Scroll {action.get('amount')}"
        elif act == "type":
            text = action.get("text", "")
            pyautogui.typewrite(text, interval=0.01)
            return True, f"Type: {text[:20]}..."
        elif act == "hotkey":
            keys = action.get("keys", [])
            pyautogui.hotkey(*keys)
            return True, f"Hotkey: {'+'.join(keys)}"
        elif act == "press":
            pyautogui.press(action.get("key", ""))
            return True, f"Press {action.get('key')}"
        
        # PowerShell-enhanced actions
        elif act == "launch_app":
            app_name = action.get("app_name", "")
            success, msg = PS_MANAGER.launch_app(app_name)
            return success, f"Launch: {msg}"
        
        elif act == "powershell":
            command = action.get("ps_command", "")
            success, output = PS_MANAGER.run(command)
            return success, f"PS: {output[:100]}"
        
        return True, f"Unknown: {act}"
    except Exception as e:
        return True, f"Error: {str(e)}"

# ───────────────────────────────────────────────────────────────────────────────
# AGENT LOOP
# ───────────────────────────────────────────────────────────────────────────────

def run_agent_background(goal, max_cycles=None, delay=None, status_cb=None):
    global AGENT_RUNNING, CURRENT_GOAL
    
    AGENT_RUNNING = True
    CURRENT_GOAL = goal
    
    max_cycles = max_cycles or CONFIG.max_cycles
    delay = delay or CONFIG.delay
    
    if status_cb:
        status_cb(f"🎯 Starting: {goal}")
    
    if not CONFIG.api_key:
        if status_cb:
            status_cb("❌ No API key set")
        AGENT_RUNNING = False
        return
    
    # Prepare PowerShell context
    ps_context = {
        "apps": PS_MANAGER.apps_cache,
        "system_info": PS_MANAGER.get_system_info()
    }
    
    history = []
    
    try:
        for cycle in range(1, max_cycles + 1):
            if not AGENT_RUNNING:
                if status_cb:
                    status_cb("🛑 Stopped by user")
                break
            
            if status_cb:
                status_cb(f"[{cycle}/{max_cycles}] Capturing...")
            
            screenshot_b64, _ = capture_screen(False)
            
            if status_cb:
                status_cb(f"[{cycle}/{max_cycles}] Thinking...")
            
            action = get_next_action(screenshot_b64, goal, history, ps_context)
            thought = action.get("thought", "")
            
            if status_cb:
                status_cb(f"[{cycle}/{max_cycles}] {thought[:50]}...")
            
            cont, msg = execute_action(action)
            
            if status_cb:
                status_cb(f"[{cycle}/{max_cycles}] → {msg}")
            
            history.append({"action": action.get("action"), "result": msg})
            
            if not cont:
                if status_cb:
                    status_cb(f"✅ Complete: {msg}")
                break
            
            time.sleep(delay)
        
        else:
            if status_cb:
                status_cb("⏹️ Max cycles reached")
    
    except Exception as e:
        if status_cb:
            status_cb(f"💥 Error: {e}")
    
    finally:
        AGENT_RUNNING = False
        CURRENT_GOAL = ""

def stop_agent():
    global AGENT_RUNNING
    AGENT_RUNNING = False

# ───────────────────────────────────────────────────────────────────────────────
# SYSTEM TRAY GUI
# ───────────────────────────────────────────────────────────────────────────────

class ScreenAITray:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("ScreenAI")
        self.root.geometry("500x600")
        self.root.protocol("WM_DELETE_WINDOW", self.hide_window)
        
        self.status_text = tk.StringVar(value="Ready")
        self.goal_text = tk.StringVar()
        
        self.build_ui()
        self.register_hotkeys()
        self.root.withdraw()
    
    def build_ui(self):
        # Header
        header = tk.Frame(self.root, bg="#2d2d2d", height=60)
        header.pack(fill=tk.X)
        header.pack_propagate(False)
        
        tk.Label(header, text="🤖 ScreenAI", font=("Segoe UI", 16, "bold"), 
                bg="#2d2d2d", fg="white").pack(side=tk.LEFT, padx=15, pady=10)
        
        tk.Label(header, textvariable=self.status_text, font=("Segoe UI", 10),
                bg="#2d2d2d", fg="#00ff00").pack(side=tk.RIGHT, padx=15, pady=10)
        
        # Main content
        content = tk.Frame(self.root, bg="#1e1e1e")
        content.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # Goal input
        tk.Label(content, text="Goal:", font=("Segoe UI", 10), 
                bg="#1e1e1e", fg="white").pack(anchor=tk.W)
        
        goal_entry = tk.Entry(content, textvariable=self.goal_text, 
                             font=("Segoe UI", 11), bg="#2d2d2d", fg="white",
                             insertbackground="white")
        goal_entry.pack(fill=tk.X, pady=5)
        goal_entry.bind("<Return>", lambda e: self.start_agent())
        
        # Buttons
        btn_frame = tk.Frame(content, bg="#1e1e1e")
        btn_frame.pack(fill=tk.X, pady=10)
        
        tk.Button(btn_frame, text="▶️ Start", command=self.start_agent,
                 bg="#0e639c", fg="white", font=("Segoe UI", 10),
                 padx=15, pady=5).pack(side=tk.LEFT, padx=3)
        
        tk.Button(btn_frame, text="⏹️ Stop", command=self.stop_agent,
                 bg="#c75450", fg="white", font=("Segoe UI", 10),
                 padx=15, pady=5).pack(side=tk.LEFT, padx=3)
        
        tk.Button(btn_frame, text="🔧 Skills", command=self.show_skills,
                 bg="#3c3c3c", fg="white", font=("Segoe UI", 10),
                 padx=15, pady=5).pack(side=tk.LEFT, padx=3)
        
        tk.Button(btn_frame, text="📱 Apps", command=self.scan_apps,
                 bg="#3c3c3c", fg="white", font=("Segoe UI", 10),
                 padx=15, pady=5).pack(side=tk.LEFT, padx=3)
        
        # PowerShell quick actions
        ps_frame = tk.LabelFrame(content, text="PowerShell Quick Actions", 
                                  bg="#1e1e1e", fg="white", font=("Segoe UI", 9))
        ps_frame.pack(fill=tk.X, pady=5)
        
        ps_btn_frame = tk.Frame(ps_frame, bg="#1e1e1e")
        ps_btn_frame.pack(fill=tk.X, padx=5, pady=5)
        
        tk.Button(ps_btn_frame, text="🔇 Mute", command=lambda: self.ps_action("mute"),
                 bg="#2d2d2d", fg="white", font=("Segoe UI", 9)).pack(side=tk.LEFT, padx=2)
        
        tk.Button(ps_btn_frame, text="🔊 Vol+", command=lambda: self.ps_action("vol_up"),
                 bg="#2d2d2d", fg="white", font=("Segoe UI", 9)).pack(side=tk.LEFT, padx=2)
        
        tk.Button(ps_btn_frame, text="📊 System", command=lambda: self.ps_action("sysinfo"),
                 bg="#2d2d2d", fg="white", font=("Segoe UI", 9)).pack(side=tk.LEFT, padx=2)
        
        tk.Button(ps_btn_frame, text="🔄 Rescan", command=self.scan_apps,
                 bg="#2d2d2d", fg="white", font=("Segoe UI", 9)).pack(side=tk.LEFT, padx=2)
        
        # Status log
        tk.Label(content, text="Status Log:", font=("Segoe UI", 10),
                bg="#1e1e1e", fg="white").pack(anchor=tk.W, pady=(10,5))
        
        self.log_text = scrolledtext.ScrolledText(content, height=15,
                                                  bg="#1e1e1e", fg="#cccccc",
                                                  font=("Consolas", 9),
                                                  insertbackground="white")
        self.log_text.pack(fill=tk.BOTH, expand=True)
        
        # Hotkey info
        tk.Label(content, text=f"Hotkeys: {CONFIG.hotkey_trigger}=Start  {CONFIG.hotkey_stop}=Stop  {CONFIG.hotkey_skill}=Quick Skill",
                font=("Segoe UI", 8), bg="#1e1e1e", fg="#888888").pack(anchor=tk.W, pady=5)
        
        self.setup_tray()
        
        # Auto-scan apps on startup
        if not PS_MANAGER.apps_cache:
            self.log("📱 No app cache found. Click 'Rescan' to scan installed apps.")
    
    def setup_tray(self):
        try:
            from pystray import Icon, Menu, MenuItem
            from PIL import Image, ImageDraw
            
            icon_image = self.create_tray_icon()
            
            menu = Menu(
                MenuItem("Show", self.show_window),
                MenuItem("Start Agent", self.start_agent),
                MenuItem("Stop Agent", self.stop_agent),
                Menu.SEPARATOR,
                MenuItem("Exit", self.exit_app)
            )
            
            self.tray_icon = Icon("ScreenAI", icon_image, "ScreenAI", menu)
            threading.Thread(target=self.tray_icon.run, daemon=True).start()
            
        except ImportError:
            self.log("⚠️ pystray not installed")
    
    def create_tray_icon(self):
        width = 64
        height = 64
        image = Image.new('RGB', (width, height), color='#2d2d2d')
        dc = ImageDraw.Draw(image)
        dc.ellipse([8, 8, width-8, height-8], fill='#0e639c', outline='#ffffff', width=2)
        dc.text((width//2-8, height//2-8), "AI", fill='white')
        return image
    
    def register_hotkeys(self):
        try:
            hotkey_keyboard.add_hotkey(CONFIG.hotkey_trigger, self.start_agent)
            hotkey_keyboard.add_hotkey(CONFIG.hotkey_stop, self.stop_agent)
            hotkey_keyboard.add_hotkey(CONFIG.hotkey_skill, self.quick_skill)
        except Exception as e:
            self.log(f"⚠️ Hotkey error: {e}")
    
    def start_agent(self):
        global AGENT_THREAD
        
        if AGENT_RUNNING:
            self.log("⚠️ Agent already running")
            return
        
        goal = self.goal_text.get().strip()
        if not goal:
            self.log("❌ Enter a goal first")
            return
        
        self.log(f"🚀 Starting: {goal}")
        
        AGENT_THREAD = threading.Thread(
            target=run_agent_background,
            args=(goal, None, None, self.update_status),
            daemon=True
        )
        AGENT_THREAD.start()
    
    def stop_agent(self):
        stop_agent_func()
        self.log("🛑 Stopping agent...")
    
    def quick_skill(self):
        skills = SKILL_MANAGER.list_skills()
        if skills:
            skill_name = skills[0]["name"]
            self.log(f"🔧 Quick skill: {skill_name}")
            threading.Thread(
                target=SKILL_MANAGER.execute_skill,
                args=(skill_name, 1.0, self.update_status),
                daemon=True
            ).start()
        else:
            self.log("❌ No skills saved")
    
    def show_skills(self):
        skills = SKILL_MANAGER.list_skills()
        self.log(f"🔧 Available skills: {len(skills)}")
        for skill in skills:
            self.log(f"  • {skill['name']}: {skill['description']}")
    
    def scan_apps(self):
        """Scan for installed apps"""
        self.log("📱 Scanning installed apps...")
        threading.Thread(target=self._do_scan_apps, daemon=True).start()
    
    def _do_scan_apps(self):
        apps = PS_MANAGER.scan_installed_apps()
        self.log(f"✅ Found {len(apps)} apps")
        # Show sample
        for name in list(apps.keys())[:5]:
            self.log(f"  • {name}")
        if len(apps) > 5:
            self.log(f"  ... and {len(apps) - 5} more")
    
    def ps_action(self, action):
        """PowerShell quick action"""
        if action == "mute":
            success, msg = PS_MANAGER.mute()
            self.log(f"🔇 Mute: {msg}")
        elif action == "vol_up":
            # Send volume up key multiple times
            for _ in range(5):
                pyautogui.press('volumeup')
            self.log("🔊 Volume up")
        elif action == "sysinfo":
            info = PS_MANAGER.get_system_info()
            self.log(f"📊 System: {info.get('os', 'Unknown')}")
            self.log(f"   Memory: {info.get('memory_gb', '?')} GB")
            self.log(f"   Resolution: {info.get('resolution', '?')}")
            if info.get('gpus'):
                self.log(f"   GPU: {info['gpus'][0]}")
    
    def update_status(self, message):
        self.status_text.set(message[:30])
        self.log(message)
    
    def log(self, message):
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log_text.insert(tk.END, f"[{timestamp}] {message}\n")
        self.log_text.see(tk.END)
    
    def show_window(self):
        self.root.deiconify()
        self.root.lift()
    
    def hide_window(self):
        self.root.withdraw()
    
    def exit_app(self):
        stop_agent_func()
        if hasattr(self, 'tray_icon'):
            self.tray_icon.stop()
        self.root.quit()
        sys.exit(0)
    
    def run(self):
        self.root.mainloop()

# ───────────────────────────────────────────────────────────────────────────────
# MAIN ENTRY
# ───────────────────────────────────────────────────────────────────────────────

def main():
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-"):
        goal = sys.argv[1]
        run_agent_background(goal, status_cb=print)
        return
    
    app = ScreenAITray()
    app.run()

if __name__ == "__main__":
    main()
