# ScreenAI - Desktop Vision Agent
# Phase 4: System Tray GUI + Hotkey Support
# Added: Tray icon, hotkey triggers, background mode, status window

import os
import sys
import json
import base64
import time
import threading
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
    hotkey_trigger: str = "ctrl+shift+a"  # Trigger agent
    hotkey_stop: str = "ctrl+shift+s"     # Emergency stop
    hotkey_skill: str = "ctrl+shift+d"    # Quick skill
    
    # Paths
    temp_dir: str = "temp"
    logs_dir: str = "logs"
    skills_dir: str = "skills"
    config_file: str = "config.json"
    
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

# ───────────────────────────────────────────────────────────────────────────────
# GLOBAL STATE
# ───────────────────────────────────────────────────────────────────────────────

AGENT_RUNNING = False
AGENT_THREAD = None
CURRENT_GOAL = ""
STATUS_CALLBACK = None  # Function to update status window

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
# VISION BRAIN
# ───────────────────────────────────────────────────────────────────────────────

def get_next_action(screenshot_b64, goal, history=None):
    client = OpenAI(api_key=CONFIG.api_key, base_url=CONFIG.base_url)
    
    with mss.mss() as sct:
        monitor = sct.monitors[CONFIG.monitor_index]
        screen_w = monitor["width"]
        screen_h = monitor["height"]
        offset_x = monitor["left"]
        offset_y = monitor["top"]
    
    system_prompt = f'''You are ScreenAI.

MONITOR: {screen_w}x{screen_h} pixels
OFFSET: ({offset_x}, {offset_y})

RESPONSE FORMAT (JSON):
{{
    "thought": "What you see",
    "action": "click|double_click|right_click|move|drag|scroll|type|hotkey|press|stop",
    "x": integer, "y": integer,
    "text": "for typing",
    "keys": ["ctrl", "c"],
    "amount": 3,
    "duration": 0.3,
    "button": "left",
    "stop": false,
    "reason": "if stopping"
}}'''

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
# ACTION EXECUTION
# ───────────────────────────────────────────────────────────────────────────────

def execute_action(action):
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
        return True, f"Unknown: {act}"
    except Exception as e:
        return True, f"Error: {str(e)}"

# ───────────────────────────────────────────────────────────────────────────────
# AGENT LOOP (Background Thread)
# ───────────────────────────────────────────────────────────────────────────────

def run_agent_background(goal, max_cycles=None, delay=None, status_cb=None):
    """Run agent in background thread with status callbacks"""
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
            
            action = get_next_action(screenshot_b64, goal, history)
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
    """Stop running agent"""
    global AGENT_RUNNING
    AGENT_RUNNING = False

# ───────────────────────────────────────────────────────────────────────────────
# SYSTEM TRAY GUI
# ───────────────────────────────────────────────────────────────────────────────

class ScreenAITray:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("ScreenAI")
        self.root.geometry("400x500")
        self.root.protocol("WM_DELETE_WINDOW", self.hide_window)
        
        # Status variables
        self.status_text = tk.StringVar(value="Ready")
        self.goal_text = tk.StringVar()
        
        self.build_ui()
        self.register_hotkeys()
        
        # Hide main window initially (tray only)
        self.root.withdraw()
    
    def build_ui(self):
        """Build the status window UI"""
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
                 padx=20, pady=5).pack(side=tk.LEFT, padx=5)
        
        tk.Button(btn_frame, text="⏹️ Stop", command=self.stop_agent,
                 bg="#c75450", fg="white", font=("Segoe UI", 10),
                 padx=20, pady=5).pack(side=tk.LEFT, padx=5)
        
        tk.Button(btn_frame, text="🔧 Skills", command=self.show_skills,
                 bg="#3c3c3c", fg="white", font=("Segoe UI", 10),
                 padx=20, pady=5).pack(side=tk.LEFT, padx=5)
        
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
        
        # Tray menu setup
        self.setup_tray()
    
    def setup_tray(self):
        """Setup system tray icon (Windows)"""
        try:
            from pystray import Icon, Menu, MenuItem
            from PIL import Image, ImageDraw
            
            # Create icon
            icon_image = self.create_tray_icon()
            
            menu = Menu(
                MenuItem("Show", self.show_window),
                MenuItem("Start Agent", self.start_agent),
                MenuItem("Stop Agent", self.stop_agent),
                Menu.SEPARATOR,
                MenuItem("Exit", self.exit_app)
            )
            
            self.tray_icon = Icon("ScreenAI", icon_image, "ScreenAI", menu)
            
            # Run tray in separate thread
            threading.Thread(target=self.tray_icon.run, daemon=True).start()
            
        except ImportError:
            self.log("⚠️ pystray not installed, tray icon disabled")
            self.log("   pip install pystray")
    
    def create_tray_icon(self):
        """Create a simple tray icon"""
        width = 64
        height = 64
        image = Image.new('RGB', (width, height), color='#2d2d2d')
        dc = ImageDraw.Draw(image)
        dc.ellipse([8, 8, width-8, height-8], fill='#0e639c', outline='#ffffff', width=2)
        dc.text((width//2-8, height//2-8), "AI", fill='white')
        return image
    
    def register_hotkeys(self):
        """Register global hotkeys"""
        try:
            hotkey_keyboard.add_hotkey(CONFIG.hotkey_trigger, self.start_agent)
            hotkey_keyboard.add_hotkey(CONFIG.hotkey_stop, self.stop_agent)
            hotkey_keyboard.add_hotkey(CONFIG.hotkey_skill, self.quick_skill)
        except Exception as e:
            self.log(f"⚠️ Hotkey error: {e}")
    
    def start_agent(self):
        """Start agent with current goal"""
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
        """Stop running agent"""
        stop_agent_func()
        self.log("🛑 Stopping agent...")
    
    def quick_skill(self):
        """Quick skill execution (hotkey)"""
        # Execute most recent skill or a default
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
        """Show skills window"""
        skills = SKILL_MANAGER.list_skills()
        self.log(f"🔧 Available skills: {len(skills)}")
        for skill in skills:
            self.log(f"  • {skill['name']}: {skill['description']}")
    
    def update_status(self, message):
        """Update status from agent thread"""
        self.status_text.set(message[:30])
        self.log(message)
    
    def log(self, message):
        """Add message to log"""
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log_text.insert(tk.END, f"[{timestamp}] {message}\n")
        self.log_text.see(tk.END)
    
    def show_window(self):
        """Show main window"""
        self.root.deiconify()
        self.root.lift()
    
    def hide_window(self):
        """Hide to tray"""
        self.root.withdraw()
    
    def exit_app(self):
        """Exit application"""
        stop_agent_func()
        if hasattr(self, 'tray_icon'):
            self.tray_icon.stop()
        self.root.quit()
        sys.exit(0)
    
    def run(self):
        """Main loop"""
        self.root.mainloop()

# ───────────────────────────────────────────────────────────────────────────────
# MAIN ENTRY
# ───────────────────────────────────────────────────────────────────────────────

def stop_agent_func():
    """Global stop function"""
    global AGENT_RUNNING
    AGENT_RUNNING = False

def main():
    # Check for CLI mode
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-"):
        # CLI mode - run once and exit
        goal = sys.argv[1]
        run_agent_background(goal, status_cb=print)
        return
    
    # GUI mode
    app = ScreenAITray()
    app.run()

if __name__ == "__main__":
    main()
