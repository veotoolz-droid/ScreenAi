# ScreenAI - Desktop Vision Agent
# Phase 2: Session Logging & Replay
# Added: JSONL session logs, replay mode, session listing

import os
import json
import base64
import time
from pathlib import Path
from datetime import datetime

import mss
from PIL import Image
import pyautogui
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

# ───────────────────────────────────────────────────────────────────────────────
# CONFIGURATION
# ───────────────────────────────────────────────────────────────────────────────

TEMP_DIR = Path("temp")
LOGS_DIR = Path("logs")
SCREENSHOT_PATH = TEMP_DIR / "current.png"
API_KEY = os.getenv("MOONSHOT_API_KEY")
BASE_URL = "https://api.moonshot.cn/v1"
MODEL = "kimi-k2-5"

TEMP_DIR.mkdir(exist_ok=True)
LOGS_DIR.mkdir(exist_ok=True)

pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.05

# ───────────────────────────────────────────────────────────────────────────────
# SESSION LOGGER
# ───────────────────────────────────────────────────────────────────────────────

class SessionLogger:
    """Logs each session to JSONL for replay and analysis"""
    
    def __init__(self):
        self.session_file = None
        self.session_start = None
        self.cycle_count = 0
    
    def start_session(self, goal):
        """Start a new session log"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.session_file = LOGS_DIR / f"session_{timestamp}.jsonl"
        self.session_start = time.time()
        self.cycle_count = 0
        
        # Write session header
        self._write({
            "type": "session_start",
            "timestamp": timestamp,
            "goal": goal,
            "model": MODEL,
            "screen_size": pyautogui.size()
        })
        
        return self.session_file
    
    def log_cycle(self, cycle_num, thought, action, result, screenshot_path=None):
        """Log a single cycle"""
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
    
    def log_event(self, event_type, data):
        """Log custom event (error, pause, etc)"""
        self._write({
            "type": event_type,
            "timestamp": datetime.now().isoformat(),
            "data": data
        })
    
    def end_session(self, reason, success=True):
        """End session log"""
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
        """Append line to JSONL file"""
        with open(self.session_file, 'a', encoding='utf-8') as f:
            f.write(json.dumps(data, ensure_ascii=False) + '\n')

# ───────────────────────────────────────────────────────────────────────────────
# SCREEN CAPTURE
# ───────────────────────────────────────────────────────────────────────────────

def capture_screen(save_copy=False):
    """
    Capture full screen and save to fixed path.
    Returns base64 encoded image for API.
    """
    with mss.mss() as sct:
        monitor = sct.monitors[1]
        sct_img = sct.grab(monitor)
        
        img = Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")
        img.save(SCREENSHOT_PATH)
    
    # Optional: Save copy to logs for replay
    screenshot_copy = None
    if save_copy:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        screenshot_copy = LOGS_DIR / f"screen_{timestamp}_cycle.png"
        img.save(screenshot_copy)
    
    with open(SCREENSHOT_PATH, "rb") as f:
        return base64.b64encode(f.read()).decode('utf-8'), screenshot_copy

# ───────────────────────────────────────────────────────────────────────────────
# VISION BRAIN
# ───────────────────────────────────────────────────────────────────────────────

def get_next_action(screenshot_b64, goal, history=None):
    """Send screenshot to Kimi and get next action."""
    client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
    screen_w, screen_h = pyautogui.size()
    
    system_prompt = f'''You are ScreenAI, a desktop automation agent.

SCREEN: {screen_w}x{screen_h} pixels. Top-left is (0,0).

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
            model=MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": [
                    {"type": "text", "text": user_text},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{screenshot_b64}"}}
                ]}
            ],
            temperature=0.1,
            max_tokens=800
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
        if x is not None and y is not None:
            pyautogui.moveTo(x, y, duration=action.get("duration", 0.3))
        
        actions = {
            "click": lambda: (pyautogui.click(button=action.get("button", "left")), f"Click ({x},{y})"),
            "double_click": lambda: (pyautogui.doubleClick(), f"Double ({x},{y})"),
            "right_click": lambda: (pyautogui.rightClick(), f"Right ({x},{y})"),
            "move": lambda: (None, f"Move ({x},{y})"),
            "drag": lambda: (pyautogui.mouseDown() or pyautogui.moveTo(x, y, duration=action.get("duration", 0.5)) or pyautogui.mouseUp(), f"Drag ({x},{y})"),
            "scroll": lambda: (pyautogui.scroll(action.get("amount", 0)), f"Scroll {action.get('amount')}"),
            "type": lambda: (pyautogui.typewrite(action.get("text", ""), interval=0.01), f"Type: {action.get('text', '')[:20]}..."),
            "hotkey": lambda: (pyautogui.hotkey(*action.get("keys", [])), f"Hotkey: {'+'.join(action.get('keys', []))}"),
            "press": lambda: (pyautogui.press(action.get("key", "")), f"Press {action.get('key')}"),
        }
        
        if act in actions:
            actions[act]()
            return True, actions[act]()[-1] if isinstance(actions[act](), tuple) else f"{act} done"
        
        return True, f"Unknown: {act}"
        
    except Exception as e:
        return True, f"Error: {str(e)}"

# ───────────────────────────────────────────────────────────────────────────────
# REPLAY MODE
# ───────────────────────────────────────────────────────────────────────────────

def list_sessions():
    """List all recorded sessions"""
    sessions = sorted(LOGS_DIR.glob("session_*.jsonl"), reverse=True)
    
    if not sessions:
        print("No sessions found.")
        return
    
    print(f"\n{'='*60}")
    print("  📁 Recorded Sessions")
    print(f"{'='*60}\n")
    
    for i, session_file in enumerate(sessions[:10], 1):
        # Read first and last line for summary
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
            if end and end.get('type') == 'session_end':
                print(f"   Duration: {end.get('duration_seconds', '?')}s")
                print(f"   Result: {'✅' if end.get('success') else '❌'} {end.get('reason', '')}")
            print()

def replay_session(session_file, speed=1.0):
    """Replay a session's actions (without AI calls)"""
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
                
                # Execute the action
                execute_action(action)
                time.sleep(1.0 / speed)
                print()
            
            elif data.get('type') == 'session_end':
                print(f"\n🏁 Session ended: {data.get('reason')}")

# ───────────────────────────────────────────────────────────────────────────────
# MAIN AGENT LOOP
# ───────────────────────────────────────────────────────────────────────────────

def run_agent(goal, max_cycles=30, delay=1.5, save_screenshots=False):
    """Main agent loop with logging"""
    
    print(f"\n{'='*55}")
    print("  🤖 ScreenAI - Desktop Vision Agent")
    print(f"  Model: {MODEL}")
    print(f"{'='*55}")
    print(f"\n🎯 Goal: {goal}")
    print(f"⚠️  Safety: Move mouse to corner to abort")
    print(f"⏹️  Stop: Press Ctrl+C")
    print(f"💾 Logs: {LOGS_DIR}/")
    print()
    
    if not API_KEY:
        print("❌ Set MOONSHOT_API_KEY in .env")
        return
    
    logger = SessionLogger()
    log_file = logger.start_session(goal)
    print(f"📝 Logging to: {log_file.name}\n")
    
    history = []
    
    try:
        for cycle in range(1, max_cycles + 1):
            print(f"[{cycle:2d}/{max_cycles}] ", end="", flush=True)
            
            # Capture
            screenshot_b64, screenshot_copy = capture_screen(save_copy)
            
            # Think
            action = get_next_action(screenshot_b64, goal, history)
            thought = action.get("thought", "")
            print(f"{thought[:50]}{'...' if len(thought) > 50 else ''}")
            
            # Act
            cont, msg = execute_action(action)
            print(f"       → {msg}")
            
            # Log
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

def main():
    import sys
    
    if len(sys.argv) < 2:
        print("ScreenAI - Desktop Vision Agent")
        print("\nUsage:")
        print('  python screenai.py "<goal>" [max_cycles] [delay] [--screenshots]')
        print('  python screenai.py --list')
        print('  python screenai.py --replay <session_file> [speed]')
        print("\nExamples:")
        print('  python screenai.py "Open Chrome"')
        print('  python screenai.py "Check Bitcoin price" 20 2 --screenshots')
        print('  python screenai.py --list')
        print('  python screenai.py --replay logs/session_20250220_120000.jsonl 2.0')
        sys.exit(1)
    
    cmd = sys.argv[1]
    
    if cmd == "--list":
        list_sessions()
    
    elif cmd == "--replay":
        if len(sys.argv) < 3:
            print("Usage: --replay <session_file> [speed]")
            sys.exit(1)
        session_file = sys.argv[2]
        speed = float(sys.argv[3]) if len(sys.argv) > 3 else 1.0
        replay_session(session_file, speed)
    
    else:
        # Run agent
        goal = sys.argv[1]
        max_cycles = 30
        delay = 1.5
        save_screenshots = False
        
        for arg in sys.argv[2:]:
            if arg == "--screenshots":
                save_screenshots = True
            elif arg.replace('.', '').isdigit():
                if float(arg) < 10:  # Assume delay
                    delay = float(arg)
                else:
                    max_cycles = int(arg)
        
        run_agent(goal, max_cycles, delay, save_screenshots)

if __name__ == "__main__":
    main()
