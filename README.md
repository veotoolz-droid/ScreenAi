# ScreenAI

Desktop AI agent that drives your computer by looking at screenshots and controlling mouse/keyboard.

## Quick Start

```bash
# 1. Install
pip install -r requirements.txt

# 2. Set API key (choose one)
echo "MOONSHOT_API_KEY=sk-your-key" > .env
# OR edit config.json

# 3. Run GUI
python screenai.py

# Or run CLI mode
python screenai.py "Open Chrome and go to YouTube"
```

## Features

- **Vision-only**: Kimi analyzes screenshots, no OCR needed
- **Session logging**: JSONL logs of every action
- **Skill system**: Save and replay action sequences
- **Multi-monitor**: Control any connected display
- **System Tray**: Minimize to tray, run in background
- **Hotkeys**: Global shortcuts to trigger/stop agent
- **Status Window**: Real-time progress display

## Usage

### GUI Mode (System Tray)
```bash
python screenai.py
```

The app starts minimized to system tray. Click the icon to open the status window.

**Hotkeys:**
- `Ctrl+Shift+A` — Start agent with current goal
- `Ctrl+Shift+S` — Emergency stop
- `Ctrl+Shift+D` — Quick skill execution

### CLI Mode
```bash
python screenai.py "<goal>"

# Examples
python screenai.py "Open Chrome"
python screenai.py "Check Bitcoin price" --cycles 20 --delay 2
```

### Skills
```bash
# List skills
python screenai.py --skills

# Execute skill
python screenai.py --skill <name>

# Extract from session
python screenai.py --extract <session> <name>
```

## Project Structure

```
ScreenAI/
├── screenai.py           # Main agent (GUI + CLI)
├── requirements.txt      # Dependencies
├── config.json.example   # Config template
├── .env.example          # API key template
├── .gitignore
├── temp/                 # Screenshots (gitignored)
├── logs/                 # Session logs (gitignored)
├── skills/               # Saved skills (gitignored)
└── README.md
```

## Configuration

Edit `config.json`:

```json
{
  "model": "kimi-k2-5",
  "hotkey_trigger": "ctrl+shift+a",
  "hotkey_stop": "ctrl+shift+s",
  "monitor_index": 1
}
```

## Safety

- **FAILSAFE**: Move mouse to corner → abort
- **Hotkey stop**: `Ctrl+Shift+S` anywhere
- **Tray menu**: Right-click tray icon → Stop

## Requirements

- Python 3.8+
- Windows 10/11
- Moonshot API key

## License

MIT