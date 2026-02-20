# ScreenAI

Desktop AI agent that drives your computer by looking at screenshots and controlling mouse/keyboard.

## Quick Start

```bash
# 1. Install
pip install -r requirements.txt

# 2. Configure AI Provider (choose one)

# Option A: Ollama (Local - Free, Private)
ollama pull qwen2.5:14b
ollama run qwen2.5:14b

# Option B: LM Studio (Local - Free, Private)
# Download LM Studio, load any model, start server on port 1234

# Option C: Moonshot API (Cloud)
echo "MOONSHOT_API_KEY=sk-your-key" > .env

# 3. Run GUI
python screenai.py

# Or run CLI mode
python screenai.py "Open Chrome and go to YouTube"
```

## Features

- **Multi-Provider AI**: Moonshot (cloud), Ollama (local), LM Studio (local)
- **Vision-only**: AI analyzes screenshots, no OCR needed
- **Session logging**: JSONL logs of every action
- **Skill system**: Save and replay action sequences
- **Multi-monitor**: Control any connected display
- **System Tray**: Minimize to tray, run in background
- **Hotkeys**: Global shortcuts to trigger/stop agent
- **Status Window**: Real-time progress display
- **Planning Engine**: Breaks goals into executable steps
- **PowerShell Integration**: Fast app launching, system control
- **Service/Task/Window Management**: Full Windows control

## AI Providers

ScreenAI supports multiple AI backends with automatic fallback:

| Provider | Type | Speed | Cost | Privacy |
|----------|------|-------|------|---------|
| **Ollama** | Local | Fast | Free | 100% private |
| **LM Studio** | Local | Fast | Free | 100% private |
| **Moonshot** | Cloud | Medium | Per-call | Cloud processed |

### Setup Ollama (Recommended)

```bash
# Install Ollama from https://ollama.ai
# Pull Qwen 2.5 (vision-capable)
ollama pull qwen2.5:14b

# Run the model
ollama run qwen2.5:14b

# ScreenAI auto-detects Ollama on localhost:11434
```

### Setup LM Studio

```bash
# Download LM Studio from https://lmstudio.ai
# Download any GGUF model (e.g., Qwen2.5-VL)
# Click "Start Server" button
# ScreenAI auto-detects on localhost:1234
```

### Setup Moonshot

```bash
# Get API key from https://platform.moonshot.cn
echo "MOONSHOT_API_KEY=sk-your-key" > .env
```

## Usage

### GUI Mode (System Tray)
```bash
python screenai.py
```

The app starts minimized to system tray. Click the icon to open the status window.

**Hotkeys:**
- `Ctrl+Shift+A` — Start agent with current goal
- `Ctrl+Shift+S` — Emergency stop
- `Ctrl+Shift+C` — Confirm current step (if confirmation enabled)

### CLI Mode
```bash
python screenai.py "<goal>"

# Examples
python screenai.py "Open Chrome"
python screenai.py "Check Bitcoin price"
```

### Planning Mode
When planning is enabled, ScreenAI will:
1. Analyze your goal
2. Check available tools/apps
3. Create a step-by-step plan
4. Execute each step with visual progress

Example: "Build an Android app"
```
Step 1: Check if Android Studio installed ✓
Step 2: Install Android Studio (if needed) ✓
Step 3: Launch Android Studio ✓
Step 4: Create new project ← Current
...
```

### PowerShell Tools
- **App Scanner**: Finds all installed apps for fast launching
- **Service Manager**: Start/stop Windows services
- **Task Scheduler**: Create automated tasks
- **Window Control**: Minimize, maximize, always-on-top

## Configuration

Edit `config.json`:

```json
{
  "ollama_enabled": true,
  "ollama_model": "qwen2.5:14b",
  
  "lmstudio_enabled": false,
  
  "api_key": "",
  
  "provider_priority": ["ollama", "lmstudio", "moonshot"],
  
  "planning_enabled": true,
  "confirm_each_step": false,
  
  "default_browser": "chrome",
  "prefer_free_tools": true
}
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
├── plans/                # Execution plans (gitignored)
└── README.md
```

## Safety

- **FAILSAFE**: Move mouse to corner → abort
- **Hotkey stop**: `Ctrl+Shift+S` anywhere
- **Tray menu**: Right-click tray icon → Stop
- **Step confirmation**: Optional pause before each step

## Requirements

- Python 3.8+
- Windows 10/11
- One of: Ollama, LM Studio, or Moonshot API key

## License

MIT
