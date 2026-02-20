# ScreenAI

Desktop AI agent that drives your computer by looking at screenshots and controlling mouse/keyboard.

## Quick Start

```bash
# 1. Install
pip install -r requirements.txt

# 2. Set API key (choose one)
echo "MOONSHOT_API_KEY=sk-your-key" > .env
# OR edit config.json

# 3. Run
python screenai.py "Open Notepad and type hello"
```

## Features

- **Vision-only**: Kimi analyzes screenshots, no OCR needed
- **Session logging**: JSONL logs of every action
- **Skill system**: Save and replay action sequences
- **Multi-monitor**: Control any connected display
- **Configurable**: JSON config for all settings

## Usage

### Run Agent
```bash
python screenai.py "<goal>" [options]

# Options
--monitor N       Use monitor N (1=primary)
--cycles N        Max iterations (default: 30)
--delay SECONDS   Delay between cycles (default: 1.5)
--screenshots     Save screenshot copies

# Examples
python screenai.py "Open Chrome"
python screenai.py "Check Bitcoin price" --cycles 20 --delay 2
python screenai.py "Open Calculator" --monitor 2
```

### Session Management
```bash
python screenai.py --list                    # List recorded sessions
python screenai.py --replay <file> [speed]   # Replay session
```

### Skills (Save & Replay)
```bash
python screenai.py --skills                           # List skills
python screenai.py --skill <name> [speed]             # Execute skill
python screenai.py --extract <session> <name> [desc]  # Create skill from session
```

### Configuration
```bash
python screenai.py --init-config    # Create config.json
python screenai.py --monitors       # List available monitors
```

## Project Structure

```
ScreenAI/
├── screenai.py           # Main agent
├── requirements.txt      # Dependencies
├── config.json.example   # Config template
├── .env.example          # API key template
├── .gitignore
├── temp/                 # Current screenshot (gitignored)
├── logs/                 # Session logs (gitignored)
├── skills/               # Saved skills (gitignored)
└── README.md
```

## Action Format

Kimi returns JSON actions:

```json
{
    "thought": "I see the desktop with Chrome icon",
    "action": "click",
    "x": 450,
    "y": 1050,
    "stop": false
}
```

**Actions:** `click`, `double_click`, `right_click`, `move`, `drag`, `scroll`, `type`, `hotkey`, `press`, `stop`

## Safety

- **FAILSAFE**: Move mouse to any corner → immediate abort
- **Ctrl+C**: Graceful stop
- **Single screenshot**: Overwrites each cycle
- **Screen size check**: Skills warn if resolution mismatch

## Multi-Monitor

```bash
# List monitors
python screenai.py --monitors

# Use secondary monitor
python screenai.py "Open Chrome" --monitor 2
```

## Skills Example

```bash
# 1. Run a task
python screenai.py "Open Chrome, go to YouTube"

# 2. Extract as skill
python screenai.py --extract session_20250220_120000.jsonl open_youtube "Opens Chrome and navigates to YouTube"

# 3. Execute skill anytime (no AI calls, faster)
python screenai.py --skill open_youtube 2.0
```

## Requirements

- Python 3.8+
- Windows 10/11
- Moonshot API key

## License

MIT
