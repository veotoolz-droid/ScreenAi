# ScreenAI

Desktop AI agent that drives your computer by looking at screenshots and controlling mouse/keyboard.

## Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Set your API key
echo "MOONSHOT_API_KEY=sk-your-key" > .env

# 3. Run
python screenai.py "Open Notepad and type hello"
```

## How It Works

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│  Capture    │────▶│    Kimi     │────▶│   Execute   │
│  Screen     │     │   Vision    │     │   Action    │
└─────────────┘     └─────────────┘     └─────────────┘
       ▲                                      │
       └──────────────────────────────────────┘
```

1. **Capture** → Full screenshot saved to `temp/current.png` (overwrites each cycle)
2. **Think** → Kimi analyzes image + goal, returns JSON action with coordinates
3. **Act** → PyAutoGUI executes click/type/scroll/hotkey
4. **Loop** → Repeat until goal achieved or `stop: true`

## Usage

```bash
python screenai.py "<goal>" [max_cycles] [delay_seconds]

# Examples
python screenai.py "Open Chrome and go to YouTube"
python screenai.py "Check Bitcoin price on TradingView" 20 2
python screenai.py "Open Calculator, calculate 25*17" 15 1
```

## Project Structure

```
ScreenAI/
├── screenai.py      # Main agent
├── requirements.txt # Dependencies
├── .env.example     # API key template
├── .gitignore       # Ignore temp/, .env
├── temp/            # Screenshots (auto-created, gitignored)
└── README.md
```

## Action Format

Kimi returns JSON actions:

```json
{
    "thought": "I see the desktop with Chrome icon in taskbar",
    "action": "click",
    "x": 450,
    "y": 1050,
    "stop": false
}
```

**Available actions:**
- `click`, `double_click`, `right_click` — Mouse clicks at x,y
- `move` — Move mouse without clicking
- `drag` — Click and drag to x,y
- `scroll` — Scroll wheel (positive=up, negative=down)
- `type` — Type text
- `hotkey` — Key combinations like `["ctrl", "c"]`
- `press` — Single key press
- `stop` — End session

## Safety

- **FAILSAFE**: Move mouse to any screen corner → immediate abort
- **Ctrl+C**: Graceful stop
- **Single screenshot**: Overwrites each cycle, no storage growth
- **Rate limiting**: Built-in delays between actions

## Requirements

- Python 3.8+
- Windows 10/11 (PyAutoGUI)
- Moonshot API key

## License

MIT
