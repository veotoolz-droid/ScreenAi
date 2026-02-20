# ScreenAI - Desktop Vision Agent
# Phase 1: Core Loop - Capture → Think → Act → Repeat

import os
import json
import base64
import time
from pathlib import Path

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
SCREENSHOT_PATH = TEMP_DIR / "current.png"
API_KEY = os.getenv("MOONSHOT_API_KEY")
BASE_URL = "https://api.moonshot.cn/v1"
MODEL = "kimi-k2-5"

TEMP_DIR.mkdir(exist_ok=True)

pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.05

# ───────────────────────────────────────────────────────────────────────────────
# SCREEN CAPTURE
# ───────────────────────────────────────────────────────────────────────────────

def capture_screen():
    """
    Capture full screen and save to fixed path.
    Returns base64 encoded image for API.
    """
    with mss.mss() as sct:
        monitor = sct.monitors[1]  # Primary monitor
        sct_img = sct.grab(monitor)
        
        # Convert to PIL and save
        img = Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")
        img.save(SCREENSHOT_PATH)
    
    # Return base64 for API
    with open(SCREENSHOT_PATH, "rb") as f:
        return base64.b64encode(f.read()).decode('utf-8')

# ───────────────────────────────────────────────────────────────────────────────
# VISION BRAIN
# ───────────────────────────────────────────────────────────────────────────────

def get_next_action(screenshot_b64, goal, history=None):
    """
    Send screenshot to Kimi and get next action.
    
    Args:
        screenshot_b64: Base64 encoded PNG
        goal: User's task description
        history: List of previous actions/results
    
    Returns:
        dict with action details
    """
    client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
    screen_w, screen_h = pyautogui.size()
    
    system_prompt = f'''You are ScreenAI, a desktop automation agent that controls the computer via vision.

SCREEN DIMENSIONS: {screen_w}x{screen_h} pixels
COORDINATE SYSTEM: Top-left is (0,0), bottom-right is ({screen_w},{screen_h})

Your job: Analyze the screenshot and decide the next action to achieve the user's goal.

RESPONSE FORMAT (JSON only):
{{
    "thought": "Brief description of what you see and your plan",
    "action": "click|double_click|right_click|move|drag|scroll|type|hotkey|press|stop",
    "x": integer or null,
    "y": integer or null,
    "text": "string for typing",
    "keys": ["key1", "key2"],
    "amount": integer for scroll,
    "duration": 0.3,
    "button": "left",
    "stop": false,
    "reason": "string if stopping"
}}

ACTION GUIDELINES:
- click: Single click at (x,y)
- double_click: Double click at (x,y)
- right_click: Right click at (x,y)
- move: Move mouse to (x,y) without clicking
- drag: Drag to (x,y) (mouse button held during move)
- scroll: Scroll wheel (amount: positive=up, negative=down)
- type: Type the provided text
- hotkey: Press multiple keys together (e.g., ["ctrl", "c"])
- press: Press a single key (e.g., "enter", "esc")
- stop: End the session (set stop: true)

TIPS:
- Estimate coordinates based on visual layout
- For typing: first click the input field, then type
- Use hotkeys when faster than mouse (Ctrl+C, Alt+Tab, Win+D)
- If goal is achieved, return stop: true with reason
- If stuck or uncertain, describe in thought and try conservative action
'''

    # Build user message
    user_text = f"Goal: {goal}"
    if history:
        user_text += f"\n\nRecent actions (last 3): {json.dumps(history[-3:])}"
    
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
        
        # Extract JSON from markdown if present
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
    """
    Execute a single action from the AI.
    
    Args:
        action: dict with action details
    
    Returns:
        (should_continue, message)
    """
    # Check for stop condition
    if action.get("stop"):
        return False, action.get("reason", "Stopped by AI")
    
    act = action.get("action", "stop")
    x = action.get("x")
    y = action.get("y")
    
    try:
        # Move mouse if coordinates provided
        if x is not None and y is not None:
            duration = action.get("duration", 0.3)
            pyautogui.moveTo(x, y, duration=duration)
        
        # Execute specific action
        if act == "click":
            button = action.get("button", "left")
            pyautogui.click(button=button)
            return True, f"Clicked at ({x}, {y})"
        
        elif act == "double_click":
            pyautogui.doubleClick()
            return True, f"Double-clicked at ({x}, {y})"
        
        elif act == "right_click":
            pyautogui.rightClick()
            return True, f"Right-clicked at ({x}, {y})"
        
        elif act == "move":
            return True, f"Moved to ({x}, {y})"
        
        elif act == "drag":
            pyautogui.mouseDown()
            pyautogui.moveTo(x, y, duration=action.get("duration", 0.5))
            pyautogui.mouseUp()
            return True, f"Dragged to ({x}, {y})"
        
        elif act == "scroll":
            amount = action.get("amount", 0)
            pyautogui.scroll(amount)
            return True, f"Scrolled {amount}"
        
        elif act == "type":
            text = action.get("text", "")
            interval = action.get("interval", 0.01)
            pyautogui.typewrite(text, interval=interval)
            display_text = text[:25] + "..." if len(text) > 25 else text
            return True, f"Typed: {display_text}"
        
        elif act == "hotkey":
            keys = action.get("keys", [])
            if keys:
                pyautogui.hotkey(*keys)
                return True, f"Hotkey: {'+'.join(keys)}"
            return True, "No keys specified"
        
        elif act == "press":
            key = action.get("key", "")
            pyautogui.press(key)
            return True, f"Pressed {key}"
        
        elif act == "stop":
            return False, action.get("reason", "Stopped")
        
        else:
            return True, f"Unknown action: {act}"
            
    except Exception as e:
        return True, f"Error: {str(e)}"

# ───────────────────────────────────────────────────────────────────────────────
# MAIN AGENT LOOP
# ───────────────────────────────────────────────────────────────────────────────

def run_agent(goal, max_cycles=30, delay=1.5):
    """
    Main agent loop: capture → think → act → repeat
    
    Args:
        goal: The task to accomplish
        max_cycles: Maximum iterations before stopping
        delay: Seconds to wait between cycles
    """
    
    print(f"\n{'='*55}")
    print("  🤖 ScreenAI - Desktop Vision Agent")
    print(f"  Model: {MODEL}")
    print(f"{'='*55}")
    print(f"\n🎯 Goal: {goal}")
    print(f"⚠️  Safety: Move mouse to corner to abort")
    print(f"⏹️  Stop: Press Ctrl+C")
    print(f"📸 Screenshot: {SCREENSHOT_PATH} (overwrites each cycle)")
    print()
    
    if not API_KEY:
        print("❌ Error: MOONSHOT_API_KEY not found in .env")
        print("   Create a .env file with: MOONSHOT_API_KEY=sk-your-key")
        return
    
    history = []
    
    try:
        for cycle in range(1, max_cycles + 1):
            # Progress indicator
            print(f"[{cycle:2d}/{max_cycles}] ", end="", flush=True)
            
            # 1. CAPTURE SCREEN
            screenshot_b64 = capture_screen()
            
            # 2. GET ACTION FROM AI
            action = get_next_action(screenshot_b64, goal, history)
            
            thought = action.get("thought", "")
            print(f"{thought[:55]}{'...' if len(thought) > 55 else ''}")
            
            # 3. EXECUTE ACTION
            should_continue, message = execute_action(action)
            print(f"       → {message}")
            
            # Log to history
            history.append({
                "cycle": cycle,
                "action": action.get("action"),
                "result": message
            })
            
            # Check stop condition
            if not should_continue:
                print(f"\n✅ Complete: {message}")
                break
            
            # Delay before next cycle
            time.sleep(delay)
        
        else:
            print(f"\n⏹️  Reached max cycles ({max_cycles})")
    
    except KeyboardInterrupt:
        print("\n\n🛑 Stopped by user")
    except Exception as e:
        print(f"\n💥 Fatal error: {e}")
        raise

# ───────────────────────────────────────────────────────────────────────────────
# CLI ENTRY POINT
# ───────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    
    if len(sys.argv) < 2:
        print("ScreenAI - Desktop Vision Agent")
        print("\nUsage: python screenai.py \"<goal>\" [max_cycles] [delay]")
        print("\nArguments:")
        print('  goal        Task description (required)')
        print('  max_cycles  Max iterations (default: 30)')
        print('  delay       Seconds between cycles (default: 1.5)')
        print("\nExamples:")
        print('  python screenai.py "Open Chrome"')
        print('  python screenai.py "Check Bitcoin price" 20 2')
        print('  python screenai.py "Open Calculator, calculate 25*17" 15 1')
        sys.exit(1)
    
    goal = sys.argv[1]
    max_cycles = int(sys.argv[2]) if len(sys.argv) > 2 else 30
    delay = float(sys.argv[3]) if len(sys.argv) > 3 else 1.5
    
    run_agent(goal, max_cycles, delay)
