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

# Or launch Operator Console only
python screenai.py --console
```

## Features

- **🖥️ Operator Console**: Transparent overlay with Chat/Terminal/Settings/Skills tabs for second monitor
- **Multi-Provider AI**: Moonshot (cloud), Ollama (local), LM Studio (local)
- **Vision-only**: AI analyzes screenshots, no OCR needed
- **Session logging**: JSONL logs of every action
- **Skill system**: Save and replay action sequences
- **Multi-monitor**: Control any connected display
- **System Tray**: Minimize to tray, run in background
- **Hotkeys**: Global shortcuts to trigger/stop agent/console
- **Status Window**: Real-time progress display
- **Planning Engine**: Breaks goals into executable steps
- **PowerShell Integration**: Fast app launching, system control
- **Service/Task/Window Management**: Full Windows control

## Phase 8: Operator Console 🆕

The Operator Console is a transparent, resizeable overlay window designed for your second monitor:

### Features

| Feature | Description |
|---------|-------------|
| **💬 Chat Tab** | Interactive conversation with ScreenAI, command history |
| **💻 Terminal Tab** | Live logs, command execution, session browser |
| **🎯 Skills Tab** | Visual skill browser with search and one-click execution |
| **⚙️ Settings Tab** | Opacity, monitor selection, theme, AI provider config |
| **Transparency** | Adjustable 20-100% opacity |
| **Always on Top** | Stays visible while you work |
| **Multi-monitor** | Auto-position on second monitor |
| **Themes** | Dark, Light, Glass |

### Console Hotkeys

- `Ctrl+Shift+O` — Toggle Operator Console

### Console Commands

Type in the Chat tab:
- `/help` — Show available commands
- `/run <goal>` — Start agent with goal
- `/stop` — Stop current agent
- `/screenshot` — Take screenshot
- `/clear` — Clear chat
- `/status` — Show current status

### Console Configuration

```json
{
  "console_enabled": true,
  "console_monitor": 2,
  "console_opacity": 0.9,
  "console_width": 1200,
  "console_height": 800,
  "console_always_on_top": true,
  "console_theme": "dark"
}
```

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
- `Ctrl+Shift+D` — Quick skill execution
- `Ctrl+Shift+C` — Confirm current step (if confirmation enabled)
- `Ctrl+Shift+O` — Toggle Operator Console

### CLI Mode
```bash
python screenai.py "<goal>"

# Examples
python screenai.py "Open Chrome"
python screenai.py "Check Bitcoin price"
```

### Operator Console Mode
```bash
# Launch console only (no system tray)
python screenai.py --console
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
  
  "console_enabled": true,
  "console_monitor": 2,
  "console_opacity": 0.9,
  "console_theme": "dark",
  
  "default_browser": "chrome",
  "prefer_free_tools": true
}
```

## CLI Commands

```bash
# List recorded sessions
python screenai.py --list

# Replay a session
python screenai.py --replay logs/session_xxx.jsonl

# List saved skills
python screenai.py --skills

# Execute a skill
python screenai.py --skill open_chrome

# Extract skill from session
python screenai.py --extract logs/session_xxx.jsonl my_skill

# List monitors
python screenai.py --monitors

# Use specific monitor
python screenai.py "Open Chrome" --monitor 2

# Launch Operator Console
python screenai.py --console

# Create default config
python screenai.py --init-config
```

## Project Structure

```
ScreenAI/
├── screenai.py           # Main agent (GUI + CLI + Console)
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

## Changelog

### Phase 8: Operator Console
- Added transparent, resizeable overlay window
- Chat tab with interactive AI conversation
- Terminal tab with live logs and command execution
- Skills tab with visual browser
- Settings tab with full configuration UI
- Multi-monitor support with auto-positioning
- Three themes: Dark, Light, Glass
- Adjustable opacity (20-100%)
- Always-on-top toggle
- Global hotkey: Ctrl+Shift+O

### Phase 7: Local LLM Support
- Multi-provider AI backend
- Ollama integration
- LM Studio integration
- Automatic provider fallback

### Phase 6: Planning Engine
- Step-by-step goal decomposition
- Service/Task/Window management
- Visual progress overlay

### Phase 5: PowerShell Integration
- App discovery and fast launching
- System control (volume, processes)
- Service and task management

### Phase 4: System Tray GUI
- Minimize to tray
- Global hotkeys
- Status window

### Phase 3: Config, Skills, Multi-monitor
- JSON configuration
- Skill save/load/extract
- Multi-monitor support

### Phase 2: Session Logging
- JSONL session logs
- Session replay

### Phase 1: Core Agent
- Screenshot capture
- Vision-based control
- Basic actions (click, type, scroll)

## License

MIT
