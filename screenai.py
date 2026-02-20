# ScreenAI - Desktop Vision Agent
# Phase 3: Skills System + Config File + Multi-Monitor Support

import os
import json
import base64
import time
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass, asdict

import mss
from PIL import Image
import pyautogui
from openai import OpenAI
from dotenv import load_dotenv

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
    monitor_index: int = 1  # 1 = primary, 2+ = additional monitors
    save_screenshots: bool = False
    
    # Paths
    temp_dir: str = "temp"
    logs_dir: str = "logs"
    skills_dir: str = "skills"
    config_file: str = "config.json"
    
    @classmethod
    def load(cls, path: str = "config.json"):
        """Load config from JSON file, merge with defaults"""
        config = cls()
        if os.path.exists(path):
            with open(path, 'r') as f:
                data = json.load(f)
                # Only update fields that exist in dataclass
                for key, value in data.items():
                    if hasattr(config, key):
                        setattr(config, key, value)
        return config
    
    def save(self, path: str = None):
        """Save config to JSON file"""
        if path is None:
            path = self.config_file
        with open(path, 'w') as f:
            json.dump(asdict(self), f, indent=2)
    
    def ensure_dirs(self):
        """Create necessary directories"""
        for d in [self.temp_dir, self.logs_dir, self.skills_dir]:
            Path(d).mkdir(exist_ok=True)

# Global config instance
CONFIG = Config.load()
CONFIG.ensure_dirs()

# Apply PyAutoGUI settings
pyautogui.FAILSAFE = CONFIG.failsafe
pyautogui.PAUSE = CONFIG.pause

# Paths
TEMP_DIR = Path(CONFIG.temp_dir)
LOGS_DIR = Path(CONFIG.logs_dir)
SKILLS_DIR = Path(CONFIG.skills_dir)
SCREENSHOT_PATH = TEMP_DIR / "current.png"

# ───────────────────────────────────────────────────────────────────────────────
# SKILLS SYSTEM
# ───────────────────────────────────────────────────────────────────────────────

class SkillManager:
    """Save and replay successful action sequences without AI calls"""
    
    def __init__(self):
        self.skills_dir = SKILLS_DIR
        self.skills_dir.mkdir(exist_ok=True)
    
    def save_skill(self, name: str, actions: List[Dict], description: str = ""):
        """Save an action sequence as a reusable skill"""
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
        """Load a skill by name"""
        skill_file = self.skills_dir / f"{name}.json"
        if not skill_file.exists():
            return None
        with open(skill_file, 'r') as f:
            return json.load(f)
    
    def list_skills(self) -> List[Dict]:
        """List all available skills"""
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
    
    def execute_skill(self, name: str, speed: float = 1.0):
        """Execute a saved skill"""
        skill = self.load_skill(name)
        if not skill:
            print(f"❌ Skill not found: {name}")
            return False
        
        print(f"\n🔧 Executing skill: {name}")
        print(f"   Description: {skill.get('description', 'N/A')}")
        print(f"   Actions: {len(skill.get('actions', []))}")
        
        # Check screen size compatibility
        saved_size = skill.get("screen_size")
        current_size = pyautogui.size()
        if saved_size and saved_size != list(current_size):
            print(f"   ⚠️  Screen size mismatch! Saved: {saved_size}, Current: {current_size}")
            print(f"   Coordinates may be incorrect.")
        
        actions = skill.get("actions", [])
        for i, action_data in enumerate(actions, 1):
            action = action_data.get("action", {})
            print(f"   [{i}/{len(actions)}] {action.get('action')}...", end=" ")
            
            cont, msg = execute_action(action)
            print(msg)
            
            time.sleep(0.5 / speed)
        
        print(f"✅ Skill '{name}' completed")
        return True
    
    def extract_from_session(self, session_file: str, name: str, description: str = ""):
        """Extract actions from a logged session and save as skill"""
        session_path = LOGS_DIR / session_file if not os.path.exists(session_file) else Path(session_file)
        
        if not session_path.exists():
            print(f"❌ Session not found: {session_file}")
            return None
        
        actions = []
        with open(session_path, 'r') as f:
            for line in f:
                data = json.loads(line)
                if data.get("type") == "cycle":
                    actions.append({
                        "action": data.get("action", {}),
                        "result": data.get("result", "")
                    })
        
        skill_file = self.save_skill(name, actions, description)
        print(f"✅ Extracted {len(actions)} actions to skill: {skill_file}")
        return skill_file

# Global skill manager
SKILL_MANAGER = SkillManager()

# ───────────────────────────────────────────────────────────────────────────────
# MULTI-MONITOR SUPPORT
# ───────────────────────────────────────────────────────────────────────────────

def list_monitors():
    """List all available monitors"""
    with mss.mss() as sct:
        print(f"\n{'='*50}")
        print("  🖥️  Available Monitors")
        print(f"{'='*50}\n")
        
        for i, monitor in enumerate(sct.monitors):
            if i == 0:
                print(f"{i}. All Monitors (combined)")
            else:
                print(f"{i}. Monitor {i}: {monitor['width']}x{monitor['height']} at ({monitor['left']}, {monitor['top']})")
        
        print(f"\nCurrent config: monitor_index = {CONFIG.monitor_index}")
        return sct.monitors

def capture_screen(save_copy=False, monitor_index=None):
    """
    Capture screen from specified monitor.
    monitor_index: None = use config, 1 = primary, 2+ = additional
    """
    if monitor_index is None:
        monitor_index = CONFIG.monitor_index
    
    with mss.mss() as sct:
        # Validate monitor index
        if monitor_index >= len(sct.monitors):
            print(f"⚠️  Monitor {monitor_index} not found, using primary (1)")
            monitor_index = 1
        
        monitor = sct.monitors[monitor_index]
        sct_img = sct.grab(monitor)
        
        img = Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")
        img.save(SCREENSHOT_PATH)
    
    # Optional screenshot copy
    screenshot_copy = None
    if save_copy or CONFIG.save_screenshots:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        screenshot_copy = LOGS_DIR / f"screen_{timestamp}_cycle.png"
        img.save(screenshot_copy)
    
    with open(SCREENSHOT_PATH, "rb") as f:
        return base64.b64encode(f.read()).decode('utf-8'), screenshot_copy

# ───────────────────────────────────────────────────────────────────────────────
# SESSION LOGGER (from Phase 2)
# ───────────────────────────────────────────────────────────────────────────────

class SessionLogger:
    def __init__(self):
        self.session_file = None
        self.session_start = None
        self.cycle_count = 0
    
    def start_session(self, goal):
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.session_file = LOGS_DIR / f"session_{timestamp}.jsonl"
        self.session_start = time.time()
        self.cycle_count = 0
        
        self._write({
            "type": "session_start",
            "timestamp": timestamp,
            "goal": goal,
            "model": CONFIG.model,
            "screen_size": pyautogui.size(),
            "monitor": CONFIG.monitor_index
        })
        return self.session_file
    
    def log_cycle(self, cycle_num, thought, action, result, screenshot_path=None):
        self.cycle_count = cycle_num
        self._write({
            "type": "cycle",
            "cycle": cycle_num,
            "timestamp": datetime.now().isoformat(),
            "thought": thought,
            "action": action,
            "result": result,
            "screenshot": str(screenshot_path) if screenshot_path else None
        })
    
    def end_session(self, reason, success=True):
        duration = time.time() - self.session_start if self.session_start else 0
        self._write({
            "type": "session_end",
            "timestamp": datetime.now().isoformat(),
            "reason": reason,
            "success": success,
            "total_cycles": self.cycle_count,
            "duration_seconds": round(duration, 2)
        })
    
    def _write(self, data):
        with open(self.session_file, 'a', encoding='utf-8') as f:
            f.write(json.dumps(data, ensure_ascii=False) + '\n')

# ───────────────────────────────────────────────────────────────────────────────
# VISION BRAIN
# ───────────────────────────────────────────────────────────────────────────────

def get_next_action(screenshot_b64, goal, history=None):
    """Send screenshot to Kimi and get next action."""
    client = OpenAI(api_key=CONFIG.api_key, base_url=CONFIG.base_url)
    
    # Get monitor dimensions for context
    with mss.mss() as sct:
        monitor = sct.monitors[CONFIG.monitor_index]
        screen_w = monitor["width"]
        screen_h = monitor["height"]
        offset_x = monitor["left"]
        offset_y = monitor["top"]
    
    system_prompt = f'''You are ScreenAI, a desktop automation agent.

MONITOR: {screen_w}x{screen_h} pixels
OFFSET: ({offset_x}, {offset_y}) from primary
COORDINATES: Relative to current monitor, top-left is (0,0)

RESPONSE FORMAT (JSON):
{{
    "thought": "What you see and plan",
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
        print(f"AI Error: {e}")
        return {"action": "stop", "stop": True, "reason": f"Error: {e}"}

# ───────────────────────────────────────────────────────────────────────────────
# ACTION EXECUTION
# ───────────────────────────────────────────────────────────────────────────────

def execute_action(action):
    """Execute a single action. Returns (continue, message)"""
    if action.get("stop"):
        return False, action.get("reason", "Stopped")
    
    act = action.get("action", "stop")
    x, y = action.get("x"), action.get("y")
    
    try:
        # Adjust coordinates for multi-monitor offset
        with mss.mss() as sct:
            monitor = sct.monitors[CONFIG.monitor_index]
            offset_x = monitor["left"]
            offset_y = monitor["top"]
        
        if x is not None and y is not None:
            # Convert relative coords to absolute for PyAutoGUI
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
            return True, f"Type: {text[:20]}{'...' if len(text) > 20 else ''}"
        
        elif act == "hotkey":
            keys = action.get("keys", [])
            pyautogui.hotkey(*keys)
            return True, f"Hotkey: {'+'.join(keys)}"
        
        elif act == "press":
            key = action.get("key", "")
            pyautogui.press(key)
            return True, f"Press {key}"
        
        return True, f"Unknown: {act}"
        
    except Exception as e:
        return True, f"Error: {str(e)}"

# ───────────────────────────────────────────────────────────────────────────────
# SESSION REPLAY (from Phase 2)
# ───────────────────────────────────────────────────────────────────────────────

def list_sessions():
    sessions = sorted(LOGS_DIR.glob("session_*.jsonl"), reverse=True)
    
    if not sessions:
        print("No sessions found.")
        return
    
    print(f"\n{'='*60}")
    print("  📁 Recorded Sessions")
    print(f"{'='*60}\n")
    
    for i, session_file in enumerate(sessions[:10], 1):
        with open(session_file, 'r') as f:
            lines = f.readlines()
            if not lines:
                continue
            
            start = json.loads(lines[0])
            end = json.loads(lines[-1]) if len(lines) > 1 else None
            
            goal = start.get('goal', 'Unknown')[:40]
            cycles = sum(1 for l in lines if json.loads(l).get('type') == 'cycle')
            
            print(f"{i}. {session_file.name}")
            print(f"   Goal: {goal}...")
            print(f"   Cycles: {cycles}")
            print(f"   Monitor: {start.get('monitor', 1)}")
            if end and end.get('type') == 'session_end':
                print(f"   Duration: {end.get('duration_seconds', '?')}s")
                print(f"   Result: {'✅' if end.get('success') else '❌'} {end.get('reason', '')}")
            print()

def replay_session(session_file, speed=1.0):
    print(f"\n{'='*60}")
    print(f"  ▶️  Replaying: {session_file}")
    print(f"{'='*60}\n")
    
    with open(session_file, 'r') as f:
        for line in f:
            data = json.loads(line)
            
            if data.get('type') == 'cycle':
                action = data.get('action', {})
                thought = data.get('thought', '')
                
                print(f"Cycle {data.get('cycle')}: {thought[:50]}...")
                print(f"  Action: {action.get('action')} → {data.get('result')}")
                
                execute_action(action)
                time.sleep(1.0 / speed)
                print()
            
            elif data.get('type') == 'session_end':
                print(f"\n🏁 Session ended: {data.get('reason')}")

# ───────────────────────────────────────────────────────────────────────────────
# MAIN AGENT LOOP
# ───────────────────────────────────────────────────────────────────────────────

def run_agent(goal, max_cycles=None, delay=None, save_screenshots=None):
    """Main agent loop with config support"""
    
    # Use config defaults if not specified
    max_cycles = max_cycles or CONFIG.max_cycles
    delay = delay or CONFIG.delay
    if save_screenshots is None:
        save_screenshots = CONFIG.save_screenshots
    
    print(f"\n{'='*55}")
    print("  🤖 ScreenAI - Desktop Vision Agent")
    print(f"  Model: {CONFIG.model}")
    print(f"  Monitor: {CONFIG.monitor_index}")
    print(f"{'='*55}")
    print(f"\n🎯 Goal: {goal}")
    print(f"⚠️  Safety: Move mouse to corner to abort")
    print(f"⏹️  Stop: Press Ctrl+C")
    print(f"💾 Logs: {LOGS_DIR}/")
    print()
    
    if not CONFIG.api_key:
        print("❌ Set MOONSHOT_API_KEY in .env or config.json")
        return
    
    logger = SessionLogger()
    log_file = logger.start_session(goal)
    print(f"📝 Logging to: {log_file.name}\n")
    
    history = []
    
    try:
        for cycle in range(1, max_cycles + 1):
            print(f"[{cycle:2d}/{max_cycles}] ", end="", flush=True)
            
            screenshot_b64, screenshot_copy = capture_screen(save_screenshots)
            action = get_next_action(screenshot_b64, goal, history)
            thought = action.get("thought", "")
            print(f"{thought[:50]}{'...' if len(thought) > 50 else ''}")
            
            cont, msg = execute_action(action)
            print(f"       → {msg}")
            
            logger.log_cycle(cycle, thought, action, msg, screenshot_copy)
            history.append({"action": action.get("action"), "result": msg})
            
            if not cont:
                print(f"\n✅ {msg}")
                logger.end_session(msg, success=True)
                break
            
            time.sleep(delay)
        
        else:
            print(f"\n⏹️  Max cycles")
            logger.end_session("Max cycles reached", success=False)
    
    except KeyboardInterrupt:
        print("\n\n🛑 Stopped")
        logger.end_session("User interrupt", success=False)
    except Exception as e:
        print(f"\n💥 Error: {e}")
        logger.end_session(f"Error: {e}", success=False)
        raise

# ───────────────────────────────────────────────────────────────────────────────
# CLI
# ───────────────────────────────────────────────────────────────────────────────

def print_help():
    print("""ScreenAI - Desktop Vision Agent

USAGE:
  python screenai.py "<goal>" [options]     Run agent with goal
  python screenai.py --list                  List recorded sessions
  python screenai.py --replay <file> [spd]  Replay session
  python screenai.py --skills                List saved skills
  python screenai.py --skill <name> [spd]   Execute skill
  python screenai.py --extract <session> <name>  Create skill from session
  python screenai.py --monitors              List available monitors
  python screenai.py --init-config           Create default config.json

OPTIONS:
  --screenshots          Save screenshot copies
  --monitor N            Use monitor N (1=primary)
  --cycles N             Max cycles (default: 30)
  --delay SECONDS        Delay between cycles (default: 1.5)

EXAMPLES:
  python screenai.py "Open Chrome"
  python screenai.py "Check Bitcoin price" --cycles 20 --delay 2
  python screenai.py --skill open_chrome 2.0
  python screenai.py --extract session_20250220_120000.jsonl open_chrome
""")

def main():
    import sys
    
    if len(sys.argv) < 2:
        print_help()
        sys.exit(1)
    
    cmd = sys.argv[1]
    args = sys.argv[2:]
    
    # Parse common flags
    save_screenshots = "--screenshots" in args
    if "--monitor" in args:
        idx = args.index("--monitor")
        CONFIG.monitor_index = int(args[idx + 1])
    
    max_cycles = CONFIG.max_cycles
    if "--cycles" in args:
        idx = args.index("--cycles")
        max_cycles = int(args[idx + 1])
    
    delay = CONFIG.delay
    if "--delay" in args:
        idx = args.index("--delay")
        delay = float(args[idx + 1])
    
    # Commands
    if cmd == "--help" or cmd == "-h":
        print_help()
    
    elif cmd == "--list":
        list_sessions()
    
    elif cmd == "--replay":
        if not args:
            print("Usage: --replay <session_file> [speed]")
            sys.exit(1)
        session_file = args[0]
        speed = float(args[1]) if len(args) > 1 else 1.0
        replay_session(session_file, speed)
    
    elif cmd == "--skills":
        skills = SKILL_MANAGER.list_skills()
        print(f"\n{'='*50}")
        print("  🔧 Saved Skills")
        print(f"{'='*50}\n")
        for skill in skills:
            print(f"• {skill['name']}")
            print(f"  {skill.get('description', 'No description')}")
            print(f"  {skill['actions_count']} actions | Created: {skill['created'][:10]}")
            print()
    
    elif cmd == "--skill":
        if not args:
            print("Usage: --skill <name> [speed]")
            sys.exit(1)
        skill_name = args[0]
        speed = float(args[1]) if len(args) > 1 else 1.0
        SKILL_MANAGER.execute_skill(skill_name, speed)
    
    elif cmd == "--extract":
        if len(args) < 2:
            print("Usage: --extract <session_file> <skill_name> [description]")
            sys.exit(1)
        session_file = args[0]
        skill_name = args[1]
        description = args[2] if len(args) > 2 else ""
        SKILL_MANAGER.extract_from_session(session_file, skill_name, description)
    
    elif cmd == "--monitors":
        list_monitors()
    
    elif cmd == "--init-config":
        CONFIG.save()
        print(f"✅ Created config.json")
        print(f"   Edit to customize settings")
    
    else:
        # Run agent with goal
        goal = cmd
        run_agent(goal, max_cycles, delay, save_screenshots)

if __name__ == "__main__":
    main()
