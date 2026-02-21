# ScreenAI - Desktop Vision Agent
# Phase 8: Operator Console Overlay
# Added: Transparent overlay window, Chat/Terminal/Settings tabs, resizable panels

import os
import sys
import json
import base64
import time
import threading
import subprocess
import re
import queue
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Any, Union
from dataclasses import dataclass, asdict, field
from enum import Enum
from abc import ABC, abstractmethod

import mss
from PIL import Image, ImageDraw, ImageFont
import pyautogui
from openai import OpenAI
from dotenv import load_dotenv
import requests

# Tray dependencies - Windows
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox, font as tkfont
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
    # API - Moonshot
    api_key: str = os.getenv("MOONSHOT_API_KEY", "")
    base_url: str = "https://api.moonshot.cn/v1"
    model: str = "kimi-k2-5"
    planner_model: str = "kimi-k2-5"
    
    # API - LM Studio (Local)
    lmstudio_enabled: bool = False
    lmstudio_url: str = "http://localhost:1234/v1"
    lmstudio_model: str = "local"
    
    # API - Ollama (Local)
    ollama_enabled: bool = True  # Enabled by default for Qwen 2.5
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:14b"
    
    # API - Custom OpenAI-compatible
    custom_openai_enabled: bool = False
    custom_openai_url: str = ""
    custom_openai_key: str = ""
    custom_openai_model: str = "local"
    
    # Provider priority (order of fallback)
    provider_priority: List[str] = field(default_factory=lambda: ["ollama", "lmstudio", "moonshot"])
    
    # Behavior
    max_cycles: int = 30
    delay: float = 1.5
    temperature: float = 0.1
    max_tokens: int = 800
    
    # Planning
    planning_enabled: bool = True
    visual_confirmation: bool = True  # Overlay progress on screen
    confirm_each_step: bool = False   # Pause for user confirmation
    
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
    hotkey_confirm: str = "ctrl+shift+c"  # Confirm step
    hotkey_console: str = "ctrl+shift+o"  # Toggle Operator Console
    
    # Operator Console Settings
    console_enabled: bool = True
    console_monitor: int = 2  # Default to second monitor
    console_opacity: float = 0.9
    console_width: int = 1200
    console_height: int = 800
    console_always_on_top: bool = True
    console_click_through: bool = False
    console_chat_width: int = 500  # Initial chat panel width
    console_theme: str = "dark"  # dark, light, glass
    
    # User Preferences
    default_browser: str = "chrome"  # chrome, firefox, edge
    default_email: str = ""  # For sending reports
    prefer_free_tools: bool = True
    
    # Cloud Sync
    cloud_sync_enabled: bool = False
    cloud_provider: str = ""
    cloud_api_key: str = ""
    
    # Paths
    temp_dir: str = "temp"
    logs_dir: str = "logs"
    skills_dir: str = "skills"
    plans_dir: str = "plans"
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
        # Convert dataclass to dict, handling nested types
        data = asdict(self)
        with open(path, 'w') as f:
            json.dump(data, f, indent=2)
    
    def ensure_dirs(self):
        for d in [self.temp_dir, self.logs_dir, self.skills_dir, self.plans_dir]:
            Path(d).mkdir(exist_ok=True)

# Initialize CONFIG
CONFIG = Config.load()
CONFIG.ensure_dirs()

# ───────────────────────────────────────────────────────────────────────────────
# AI PROVIDER ABSTRACTION
# ───────────────────────────────────────────────────────────────────────────────

class AIProvider(ABC):
    """Abstract base class for AI providers"""
    
    @abstractmethod
    def chat_completion(self, messages: List[Dict], temperature: float = 0.1, 
                       max_tokens: int = 800, response_format: Optional[Dict] = None) -> str:
        pass
    
    @abstractmethod
    def is_available(self) -> bool:
        pass
    
    @abstractmethod
    def get_name(self) -> str:
        pass

class MoonshotProvider(AIProvider):
    """Moonshot AI (Kimi) provider"""
    
    def __init__(self, api_key: str, base_url: str = "https://api.moonshot.cn/v1", model: str = "kimi-k2-5"):
        self.client = OpenAI(api_key=api_key, base_url=base_url)
        self.model = model
        self.name = "Moonshot (Kimi)"
    
    def is_available(self) -> bool:
        try:
            # Quick test call
            self.client.models.list()
            return True
        except:
            return False
    
    def chat_completion(self, messages: List[Dict], temperature: float = 0.1,
                       max_tokens: int = 800, response_format: Optional[Dict] = None) -> str:
        kwargs = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens
        }
        if response_format:
            kwargs["response_format"] = response_format
        
        response = self.client.chat.completions.create(**kwargs)
        return response.choices[0].message.content
    
    def get_name(self) -> str:
        return f"{self.name} - {self.model}"

class LMStudioProvider(AIProvider):
    """LM Studio local server provider"""
    
    def __init__(self, base_url: str = "http://localhost:1234/v1", model: str = "local"):
        self.client = OpenAI(base_url=base_url, api_key="lm-studio")
        self.base_url = base_url
        self.model = model
        self.name = "LM Studio"
    
    def is_available(self) -> bool:
        try:
            response = requests.get(self.base_url.replace("/v1", "/v1/models"), timeout=2)
            return response.status_code == 200
        except:
            return False
    
    def chat_completion(self, messages: List[Dict], temperature: float = 0.1,
                       max_tokens: int = 800, response_format: Optional[Dict] = None) -> str:
        # LM Studio uses OpenAI-compatible API
        kwargs = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens
        }
        
        response = self.client.chat.completions.create(**kwargs)
        return response.choices[0].message.content
    
    def get_name(self) -> str:
        return f"{self.name} @ {self.base_url}"

class OllamaProvider(AIProvider):
    """Ollama local provider"""
    
    def __init__(self, base_url: str = "http://localhost:11434", model: str = "qwen2.5:14b"):
        self.base_url = base_url
        self.model = model
        self.name = "Ollama"
    
    def is_available(self) -> bool:
        try:
            response = requests.get(f"{self.base_url}/api/tags", timeout=2)
            return response.status_code == 200
        except:
            return False
    
    def chat_completion(self, messages: List[Dict], temperature: float = 0.1,
                       max_tokens: int = 800, response_format: Optional[Dict] = None) -> str:
        # Ollama has its own API format
        ollama_messages = []
        for msg in messages:
            ollama_msg = {
                "role": msg["role"],
                "content": msg["content"]
            }
            if isinstance(msg.get("content"), list):
                # Handle vision content
                text_parts = []
                image_parts = []
                for part in msg["content"]:
                    if part.get("type") == "text":
                        text_parts.append(part["text"])
                    elif part.get("type") == "image_url":
                        # Extract base64 image
                        image_url = part["image_url"]["url"]
                        if "," in image_url:
                            image_parts.append(image_url.split(",")[1])
                
                ollama_msg["content"] = " ".join(text_parts)
                if image_parts:
                    ollama_msg["images"] = image_parts
            
            ollama_messages.append(ollama_msg)
        
        payload = {
            "model": self.model,
            "messages": ollama_messages,
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens
            }
        }
        
        response = requests.post(f"{self.base_url}/api/chat", json=payload, timeout=120)
        response.raise_for_status()
        return response.json()["message"]["content"]
    
    def get_name(self) -> str:
        return f"{self.name} - {self.model}"

class OpenAICompatibleProvider(AIProvider):
    """Generic OpenAI-compatible provider (for other local servers)"""
    
    def __init__(self, base_url: str, api_key: str = "dummy", model: str = "local"):
        self.client = OpenAI(base_url=base_url, api_key=api_key)
        self.base_url = base_url
        self.model = model
        self.name = "OpenAI-Compatible"
    
    def is_available(self) -> bool:
        try:
            response = requests.get(self.base_url.replace("/v1", "/v1/models"), timeout=2)
            return response.status_code == 200
        except:
            return False
    
    def chat_completion(self, messages: List[Dict], temperature: float = 0.1,
                       max_tokens: int = 800, response_format: Optional[Dict] = None) -> str:
        kwargs = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens
        }
        if response_format:
            kwargs["response_format"] = response_format
        
        response = self.client.chat.completions.create(**kwargs)
        return response.choices[0].message.content
    
    def get_name(self) -> str:
        return f"{self.name} @ {self.base_url}"

class AIProviderManager:
    """Manages multiple AI providers with fallback"""
    
    def __init__(self):
        self.providers: Dict[str, AIProvider] = {}
        self.current_provider: Optional[str] = None
        self._init_providers()
    
    def _init_providers(self):
        """Initialize all configured providers"""
        # Moonshot
        if CONFIG.api_key:
            self.providers["moonshot"] = MoonshotProvider(
                api_key=CONFIG.api_key,
                base_url=CONFIG.base_url,
                model=CONFIG.model
            )
        
        # LM Studio
        if CONFIG.lmstudio_enabled:
            self.providers["lmstudio"] = LMStudioProvider(
                base_url=CONFIG.lmstudio_url,
                model=CONFIG.lmstudio_model
            )
        
        # Ollama
        if CONFIG.ollama_enabled:
            self.providers["ollama"] = OllamaProvider(
                base_url=CONFIG.ollama_url,
                model=CONFIG.ollama_model
            )
        
        # Custom OpenAI-compatible
        if CONFIG.custom_openai_enabled:
            self.providers["custom"] = OpenAICompatibleProvider(
                base_url=CONFIG.custom_openai_url,
                api_key=CONFIG.custom_openai_key,
                model=CONFIG.custom_openai_model
            )
        
        # Auto-select first available
        self.auto_select()
    
    def auto_select(self) -> Optional[str]:
        """Automatically select first available provider"""
        for name, provider in self.providers.items():
            if provider.is_available():
                self.current_provider = name
                return name
        return None
    
    def set_provider(self, name: str) -> bool:
        """Manually set provider"""
        if name in self.providers:
            if self.providers[name].is_available():
                self.current_provider = name
                return True
        return False
    
    def get_current(self) -> Optional[AIProvider]:
        """Get current provider"""
        if self.current_provider and self.current_provider in self.providers:
            return self.providers[self.current_provider]
        return None
    
    def chat_completion(self, messages: List[Dict], temperature: float = 0.1,
                       max_tokens: int = 800, response_format: Optional[Dict] = None) -> Tuple[bool, str]:
        """Send chat completion request to current provider"""
        provider = self.get_current()
        if not provider:
            return False, "No AI provider available"
        
        try:
            content = provider.chat_completion(messages, temperature, max_tokens, response_format)
            return True, content
        except Exception as e:
            return False, f"AI Error: {str(e)}"
    
    def list_providers(self) -> List[Tuple[str, str, bool]]:
        """List all providers with availability status"""
        result = []
        for name, provider in self.providers.items():
            available = provider.is_available()
            selected = (name == self.current_provider)
            result.append((name, provider.get_name(), available, selected))
        return result

# Initialize AI Manager after all provider classes are defined
AI_MANAGER = AIProviderManager()

# Set up PyAutoGUI
pyautogui.FAILSAFE = CONFIG.failsafe
pyautogui.PAUSE = CONFIG.pause

# Set up paths
TEMP_DIR = Path(CONFIG.temp_dir)
LOGS_DIR = Path(CONFIG.logs_dir)
SKILLS_DIR = Path(CONFIG.skills_dir)
PLANS_DIR = Path(CONFIG.plans_dir)
SCREENSHOT_PATH = TEMP_DIR / "current.png"
APPS_CACHE_PATH = Path(CONFIG.apps_cache_file)

# ───────────────────────────────────────────────────────────────────────────────
# GLOBAL STATE
# ───────────────────────────────────────────────────────────────────────────────

AGENT_RUNNING = False
AGENT_THREAD = None
CURRENT_GOAL = ""
CURRENT_PLAN = None
STEP_CONFIRMED = threading.Event()
STATUS_CALLBACK = None
CONSOLE_INSTANCE = None  # Reference to Operator Console

# Message queue for console updates
CONSOLE_MESSAGE_QUEUE = queue.Queue()
CONSOLE_LOG_QUEUE = queue.Queue()

# ───────────────────────────────────────────────────────────────────────────────
# OPERATOR CONSOLE OVERLAY - PHASE 8
# ───────────────────────────────────────────────────────────────────────────────

class OperatorConsole:
    """
    Phase 8: Transparent, resizeable overlay window with tabs
    - Chat tab: Interactive conversation with ScreenAI
    - Terminal tab: Embedded terminal/logs view
    - Settings tab: Configuration UI
    - Skills tab: Visual skill browser
    """
    
    def __init__(self):
        self.root = None
        self.is_visible = False
        self.is_always_on_top = CONFIG.console_always_on_top
        self.opacity = CONFIG.console_opacity
        self.click_through = CONFIG.console_click_through
        self.theme = CONFIG.console_theme
        
        # UI Components
        self.notebook = None
        self.chat_frame = None
        self.terminal_frame = None
        self.settings_frame = None
        self.skills_frame = None
        
        # Chat components
        self.chat_history = None
        self.chat_input = None
        self.send_button = None
        
        # Terminal components
        self.terminal_output = None
        self.terminal_input = None
        
        # Settings components
        self.opacity_slider = None
        self.monitor_var = None
        self.theme_var = None
        
        # Status bar
        self.status_label = None
        self.provider_label = None
        
        # Colors based on theme
        self.colors = self._get_theme_colors()
        
        # Update thread
        self.update_thread = None
        self.running = False
    
    def _get_theme_colors(self) -> Dict[str, str]:
        """Get color scheme based on theme"""
        themes = {
            "dark": {
                "bg": "#1e1e1e",
                "bg_secondary": "#252526",
                "bg_tertiary": "#2d2d30",
                "fg": "#cccccc",
                "fg_secondary": "#858585",
                "accent": "#007acc",
                "accent_hover": "#0098ff",
                "border": "#3e3e42",
                "success": "#4ec9b0",
                "warning": "#ce9178",
                "error": "#f44747",
                "chat_user": "#0e639c",
                "chat_ai": "#2d2d30"
            },
            "light": {
                "bg": "#ffffff",
                "bg_secondary": "#f3f3f3",
                "bg_tertiary": "#e8e8e8",
                "fg": "#333333",
                "fg_secondary": "#666666",
                "accent": "#0078d4",
                "accent_hover": "#106ebe",
                "border": "#c8c8c8",
                "success": "#107c10",
                "warning": "#ff8c00",
                "error": "#d83b01",
                "chat_user": "#cce3f1",
                "chat_ai": "#f0f0f0"
            },
            "glass": {
                "bg": "#1e1e1e",
                "bg_secondary": "#252526",
                "bg_tertiary": "#2d2d30",
                "fg": "#e0e0e0",
                "fg_secondary": "#a0a0a0",
                "accent": "#00b4d8",
                "accent_hover": "#48cae4",
                "border": "#404040",
                "success": "#90e0ef",
                "warning": "#ffb703",
                "error": "#e63946",
                "chat_user": "#0077b6",
                "chat_ai": "#2d2d30"
            }
        }
        return themes.get(self.theme, themes["dark"])
    
    def create(self):
        """Create the operator console window"""
        self.root = tk.Tk()
        self.root.title("ScreenAI Operator Console")
        self.root.geometry(f"{CONFIG.console_width}x{CONFIG.console_height}")
        
        # Position on configured monitor
        self._position_on_monitor()
        
        # Make window frameless but draggable
        self.root.overrideredirect(True)
        
        # Always on top
        self.root.attributes('-topmost', self.is_always_on_top)
        
        # Set opacity
        self._apply_opacity()
        
        # Create custom title bar
        self._create_title_bar()
        
        # Create main content area with tabs
        self._create_tabs()
        
        # Create status bar
        self._create_status_bar()
        
        # Bind events
        self._bind_events()
        
        # Start update thread
        self.running = True
        self.update_thread = threading.Thread(target=self._update_loop, daemon=True)
        self.update_thread.start()
        
        self.is_visible = True
        
        # Initial messages
        self._add_system_message("Operator Console initialized. Press Ctrl+Shift+O to toggle.")
        self._add_system_message(f"Current provider: {AI_MANAGER.get_current().get_name() if AI_MANAGER.get_current() else 'None'}")
    
    def _position_on_monitor(self):
        """Position window on the configured monitor"""
        try:
            # Get monitor information
            import ctypes
            from ctypes import wintypes
            
            user32 = ctypes.windll.user32
            
            # Get primary monitor dimensions
            primary_width = user32.GetSystemMetrics(0)
            primary_height = user32.GetSystemMetrics(1)
            
            # For multi-monitor, we assume monitors are side-by-side
            # Monitor 1 = primary (0,0), Monitor 2 = (primary_width, 0), etc.
            monitor = CONFIG.console_monitor
            
            if monitor <= 1:
                # Center on primary monitor
                x = (primary_width - CONFIG.console_width) // 2
                y = (primary_height - CONFIG.console_height) // 2
            else:
                # Position on secondary monitor
                x = primary_width + ((primary_width - CONFIG.console_width) // 2)
                y = (primary_height - CONFIG.console_height) // 2
            
            self.root.geometry(f"{CONFIG.console_width}x{CONFIG.console_height}+{x}+{y}")
        except Exception as e:
            # Fallback to center on primary
            self.root.geometry(f"{CONFIG.console_width}x{CONFIG.console_height}+100+100")
    
    def _create_title_bar(self):
        """Create custom title bar with controls"""
        title_bar = tk.Frame(self.root, bg=self.colors["bg_secondary"], height=35)
        title_bar.pack(fill=tk.X, side=tk.TOP)
        title_bar.pack_propagate(False)
        
        # Icon and title
        title_label = tk.Label(
            title_bar,
            text="🤖 ScreenAI Operator Console",
            bg=self.colors["bg_secondary"],
            fg=self.colors["fg"],
            font=("Segoe UI", 10, "bold")
        )
        title_label.pack(side=tk.LEFT, padx=10, pady=5)
        
        # Make title bar draggable
        title_bar.bind('<Button-1>', self._start_drag)
        title_bar.bind('<B1-Motion>', self._on_drag)
        title_label.bind('<Button-1>', self._start_drag)
        title_label.bind('<B1-Motion>', self._on_drag)
        
        # Window controls frame
        controls = tk.Frame(title_bar, bg=self.colors["bg_secondary"])
        controls.pack(side=tk.RIGHT, padx=5)
        
        # Always on top toggle
        self.top_btn = tk.Button(
            controls,
            text="📌",
            bg=self.colors["bg_secondary"],
            fg=self.colors["fg"],
            relief=tk.FLAT,
            width=3,
            command=self._toggle_always_on_top
        )
        self.top_btn.pack(side=tk.LEFT, padx=2)
        
        # Opacity button
        opacity_btn = tk.Button(
            controls,
            text="👁",
            bg=self.colors["bg_secondary"],
            fg=self.colors["fg"],
            relief=tk.FLAT,
            width=3,
            command=self._cycle_opacity
        )
        opacity_btn.pack(side=tk.LEFT, padx=2)
        
        # Minimize button
        min_btn = tk.Button(
            controls,
            text="_",
            bg=self.colors["bg_secondary"],
            fg=self.colors["fg"],
            relief=tk.FLAT,
            width=3,
            command=self._minimize
        )
        min_btn.pack(side=tk.LEFT, padx=2)
        
        # Close button
        close_btn = tk.Button(
            controls,
            text="✕",
            bg=self.colors["bg_secondary"],
            fg=self.colors["error"],
            relief=tk.FLAT,
            width=3,
            command=self.hide
        )
        close_btn.pack(side=tk.LEFT, padx=2)
    
    def _create_tabs(self):
        """Create tabbed interface"""
        # Create notebook (tab container)
        style = ttk.Style()
        style.theme_use('default')
        
        # Configure tab style
        style.configure(
            'Custom.TNotebook',
            background=self.colors["bg"],
            tabmargins=[2, 5, 2, 0]
        )
        style.configure(
            'Custom.TNotebook.Tab',
            background=self.colors["bg_secondary"],
            foreground=self.colors["fg"],
            padding=[15, 5],
            font=('Segoe UI', 9)
        )
        style.map(
            'Custom.TNotebook.Tab',
            background=[('selected', self.colors["accent"])],
            foreground=[('selected', '#ffffff')]
        )
        
        self.notebook = ttk.Notebook(self.root, style='Custom.TNotebook')
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        # Chat Tab
        self.chat_frame = self._create_chat_tab()
        self.notebook.add(self.chat_frame, text=" 💬 Chat ")
        
        # Terminal Tab
        self.terminal_frame = self._create_terminal_tab()
        self.notebook.add(self.terminal_frame, text=" 💻 Terminal ")
        
        # Skills Tab
        self.skills_frame = self._create_skills_tab()
        self.notebook.add(self.skills_frame, text=" 🎯 Skills ")
        
        # Settings Tab
        self.settings_frame = self._create_settings_tab()
        self.notebook.add(self.settings_frame, text=" ⚙️ Settings ")
    
    def _create_chat_tab(self) -> tk.Frame:
        """Create chat interface tab"""
        frame = tk.Frame(self.root, bg=self.colors["bg"])
        
        # Chat history (scrollable)
        history_frame = tk.Frame(frame, bg=self.colors["bg"])
        history_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        self.chat_history = tk.Text(
            history_frame,
            wrap=tk.WORD,
            bg=self.colors["bg"],
            fg=self.colors["fg"],
            font=("Consolas", 10),
            padx=10,
            pady=10,
            relief=tk.FLAT,
            state=tk.DISABLED
        )
        self.chat_history.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        scrollbar = tk.Scrollbar(history_frame, command=self.chat_history.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.chat_history.config(yscrollcommand=scrollbar.set)
        
        # Configure tags for styling
        self.chat_history.tag_configure("user", foreground=self.colors["accent"], font=("Segoe UI", 10, "bold"))
        self.chat_history.tag_configure("ai", foreground=self.colors["success"], font=("Segoe UI", 10, "bold"))
        self.chat_history.tag_configure("system", foreground=self.colors["fg_secondary"], font=("Segoe UI", 9, "italic"))
        self.chat_history.tag_configure("user_msg", background=self.colors["chat_user"], foreground=self.colors["fg"])
        self.chat_history.tag_configure("ai_msg", background=self.colors["chat_ai"], foreground=self.colors["fg"])
        
        # Input area
        input_frame = tk.Frame(frame, bg=self.colors["bg_secondary"], height=60)
        input_frame.pack(fill=tk.X, side=tk.BOTTOM, padx=10, pady=10)
        input_frame.pack_propagate(False)
        
        self.chat_input = tk.Entry(
            input_frame,
            bg=self.colors["bg_tertiary"],
            fg=self.colors["fg"],
            insertbackground=self.colors["fg"],
            font=("Segoe UI", 11),
            relief=tk.FLAT
        )
        self.chat_input.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=5, pady=5)
        self.chat_input.bind('<Return>', self._on_send_message)
        
        self.send_button = tk.Button(
            input_frame,
            text="▶",
            bg=self.colors["accent"],
            fg="white",
            relief=tk.FLAT,
            width=5,
            font=("Segoe UI", 10, "bold"),
            command=self._on_send_message
        )
        self.send_button.pack(side=tk.RIGHT, padx=5, pady=5)
        
        # Quick actions
        quick_frame = tk.Frame(frame, bg=self.colors["bg"], height=30)
        quick_frame.pack(fill=tk.X, side=tk.BOTTOM, padx=10)
        
        quick_actions = [
            ("🛑 Stop", self._stop_agent),
            ("📸 Screenshot", self._take_screenshot),
            ("📋 Logs", self._show_logs),
            ("🔄 Clear", self._clear_chat)
        ]
        
        for text, command in quick_actions:
            btn = tk.Button(
                quick_frame,
                text=text,
                bg=self.colors["bg_secondary"],
                fg=self.colors["fg"],
                relief=tk.FLAT,
                font=("Segoe UI", 8),
                command=command
            )
            btn.pack(side=tk.LEFT, padx=2)
        
        return frame
    
    def _create_terminal_tab(self) -> tk.Frame:
        """Create terminal/logs tab"""
        frame = tk.Frame(self.root, bg=self.colors["bg"])
        
        # Terminal output
        output_frame = tk.Frame(frame, bg=self.colors["bg"])
        output_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        self.terminal_output = tk.Text(
            output_frame,
            wrap=tk.NONE,
            bg=self.colors["bg"],
            fg=self.colors["fg"],
            font=("Consolas", 10),
            padx=10,
            pady=10,
            relief=tk.FLAT,
            state=tk.DISABLED
        )
        self.terminal_output.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        # Scrollbars
        v_scrollbar = tk.Scrollbar(output_frame, command=self.terminal_output.yview)
        v_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        h_scrollbar = tk.Scrollbar(frame, command=self.terminal_output.xview, orient=tk.HORIZONTAL)
        h_scrollbar.pack(fill=tk.X, padx=10, pady=(0, 10))
        
        self.terminal_output.config(
            yscrollcommand=v_scrollbar.set,
            xscrollcommand=h_scrollbar.set
        )
        
        # Configure tags
        self.terminal_output.tag_configure("info", foreground=self.colors["fg"])
        self.terminal_output.tag_configure("success", foreground=self.colors["success"])
        self.terminal_output.tag_configure("warning", foreground=self.colors["warning"])
        self.terminal_output.tag_configure("error", foreground=self.colors["error"])
        self.terminal_output.tag_configure("timestamp", foreground=self.colors["fg_secondary"], font=("Consolas", 8))
        
        # Terminal input
        input_frame = tk.Frame(frame, bg=self.colors["bg_secondary"], height=35)
        input_frame.pack(fill=tk.X, side=tk.BOTTOM, padx=10, pady=10)
        input_frame.pack_propagate(False)
        
        prompt_label = tk.Label(
            input_frame,
            text=">",
            bg=self.colors["bg_secondary"],
            fg=self.colors["accent"],
            font=("Consolas", 12, "bold")
        )
        prompt_label.pack(side=tk.LEFT, padx=(10, 5))
        
        self.terminal_input = tk.Entry(
            input_frame,
            bg=self.colors["bg_tertiary"],
            fg=self.colors["fg"],
            insertbackground=self.colors["fg"],
            font=("Consolas", 10),
            relief=tk.FLAT
        )
        self.terminal_input.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=5, pady=5)
        self.terminal_input.bind('<Return>', self._on_terminal_command)
        
        # Terminal controls
        controls_frame = tk.Frame(frame, bg=self.colors["bg"], height=30)
        controls_frame.pack(fill=tk.X, side=tk.BOTTOM, padx=10)
        
        terminal_controls = [
            ("📁 Sessions", self._list_sessions),
            ("🔄 Refresh", self._refresh_terminal),
            ("🗑 Clear", self._clear_terminal)
        ]
        
        for text, command in terminal_controls:
            btn = tk.Button(
                controls_frame,
                text=text,
                bg=self.colors["bg_secondary"],
                fg=self.colors["fg"],
                relief=tk.FLAT,
                font=("Segoe UI", 8),
                command=command
            )
            btn.pack(side=tk.LEFT, padx=2)
        
        return frame
    
    def _create_skills_tab(self) -> tk.Frame:
        """Create skills browser tab"""
        frame = tk.Frame(self.root, bg=self.colors["bg"])
        
        # Search bar
        search_frame = tk.Frame(frame, bg=self.colors["bg_secondary"], height=40)
        search_frame.pack(fill=tk.X, padx=10, pady=10)
        search_frame.pack_propagate(False)
        
        search_label = tk.Label(
            search_frame,
            text="🔍",
            bg=self.colors["bg_secondary"],
            fg=self.colors["fg"]
        )
        search_label.pack(side=tk.LEFT, padx=10)
        
        self.skills_search = tk.Entry(
            search_frame,
            bg=self.colors["bg_tertiary"],
            fg=self.colors["fg"],
            insertbackground=self.colors["fg"],
            font=("Segoe UI", 10),
            relief=tk.FLAT
        )
        self.skills_search.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=5, pady=5)
        self.skills_search.bind('<KeyRelease>', self._filter_skills)
        
        # Skills list
        list_frame = tk.Frame(frame, bg=self.colors["bg"])
        list_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))
        
        self.skills_canvas = tk.Canvas(list_frame, bg=self.colors["bg"], highlightthickness=0)
        scrollbar = tk.Scrollbar(list_frame, command=self.skills_canvas.yview)
        self.skills_inner = tk.Frame(self.skills_canvas, bg=self.colors["bg"])
        
        self.skills_canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.skills_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        self.skills_canvas.create_window((0, 0), window=self.skills_inner, anchor=tk.NW)
        self.skills_inner.bind('<Configure>', lambda e: self.skills_canvas.configure(scrollregion=self.skills_canvas.bbox("all")))
        
        # Load skills
        self._load_skills_list()
        
        return frame
    
    def _create_settings_tab(self) -> tk.Frame:
        """Create settings configuration tab"""
        frame = tk.Frame(self.root, bg=self.colors["bg"])
        
        # Create scrollable frame
        canvas = tk.Canvas(frame, bg=self.colors["bg"], highlightthickness=0)
        scrollbar = tk.Scrollbar(frame, command=canvas.yview)
        scrollable = tk.Frame(canvas, bg=self.colors["bg"])
        
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        canvas.create_window((0, 0), window=scrollable, anchor=tk.NW, width=CONFIG.console_width-50)
        
        scrollable.bind('<Configure>', lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        
        # Console Settings Section
        self._create_settings_section(scrollable, "Console Settings")
        
        # Opacity slider
        opacity_frame = tk.Frame(scrollable, bg=self.colors["bg"])
        opacity_frame.pack(fill=tk.X, padx=20, pady=5)
        
        tk.Label(
            opacity_frame,
            text="Opacity:",
            bg=self.colors["bg"],
            fg=self.colors["fg"],
            font=("Segoe UI", 10)
        ).pack(side=tk.LEFT)
        
        self.opacity_slider = tk.Scale(
            opacity_frame,
            from_=0.2,
            to=1.0,
            resolution=0.1,
            orient=tk.HORIZONTAL,
            bg=self.colors["bg"],
            fg=self.colors["fg"],
            highlightthickness=0,
            length=200,
            command=self._on_opacity_change
        )
        self.opacity_slider.set(self.opacity)
        self.opacity_slider.pack(side=tk.LEFT, padx=10)
        
        # Monitor selection
        monitor_frame = tk.Frame(scrollable, bg=self.colors["bg"])
        monitor_frame.pack(fill=tk.X, padx=20, pady=5)
        
        tk.Label(
            monitor_frame,
            text="Monitor:",
            bg=self.colors["bg"],
            fg=self.colors["fg"],
            font=("Segoe UI", 10)
        ).pack(side=tk.LEFT)
        
        self.monitor_var = tk.StringVar(value=str(CONFIG.console_monitor))
        monitor_combo = ttk.Combobox(
            monitor_frame,
            textvariable=self.monitor_var,
            values=["1 (Primary)", "2", "3", "4"],
            state="readonly",
            width=15
        )
        monitor_combo.pack(side=tk.LEFT, padx=10)
        monitor_combo.bind('<<ComboboxSelected>>', self._on_monitor_change)
        
        # Theme selection
        theme_frame = tk.Frame(scrollable, bg=self.colors["bg"])
        theme_frame.pack(fill=tk.X, padx=20, pady=5)
        
        tk.Label(
            theme_frame,
            text="Theme:",
            bg=self.colors["bg"],
            fg=self.colors["fg"],
            font=("Segoe UI", 10)
        ).pack(side=tk.LEFT)
        
        self.theme_var = tk.StringVar(value=self.theme)
        theme_combo = ttk.Combobox(
            theme_frame,
            textvariable=self.theme_var,
            values=["dark", "light", "glass"],
            state="readonly",
            width=15
        )
        theme_combo.pack(side=tk.LEFT, padx=10)
        theme_combo.bind('<<ComboboxSelected>>', self._on_theme_change)
        
        # Always on top
        self.always_on_top_var = tk.BooleanVar(value=self.is_always_on_top)
        tk.Checkbutton(
            scrollable,
            text="Always on top",
            variable=self.always_on_top_var,
            bg=self.colors["bg"],
            fg=self.colors["fg"],
            selectcolor=self.colors["bg_secondary"],
            activebackground=self.colors["bg"],
            activeforeground=self.colors["fg"],
            command=self._toggle_always_on_top
        ).pack(anchor=tk.W, padx=20, pady=5)
        
        # Click through
        self.click_through_var = tk.BooleanVar(value=self.click_through)
        tk.Checkbutton(
            scrollable,
            text="Click-through mode (when idle)",
            variable=self.click_through_var,
            bg=self.colors["bg"],
            fg=self.colors["fg"],
            selectcolor=self.colors["bg_secondary"],
            activebackground=self.colors["bg"],
            activeforeground=self.colors["fg"],
            command=self._toggle_click_through
        ).pack(anchor=tk.W, padx=20, pady=5)
        
        # AI Provider Section
        self._create_settings_section(scrollable, "AI Provider")
        
        # Provider list
        self.provider_frame = tk.Frame(scrollable, bg=self.colors["bg"])
        self.provider_frame.pack(fill=tk.X, padx=20, pady=5)
        
        self._refresh_provider_list()
        
        # Save button
        save_btn = tk.Button(
            scrollable,
            text="💾 Save Settings",
            bg=self.colors["accent"],
            fg="white",
            relief=tk.FLAT,
            font=("Segoe UI", 10, "bold"),
            command=self._save_settings
        )
        save_btn.pack(pady=20)
        
        return frame
    
    def _create_settings_section(self, parent, title):
        """Create a section header in settings"""
        frame = tk.Frame(parent, bg=self.colors["bg"], height=40)
        frame.pack(fill=tk.X, padx=10, pady=(20, 10))
        frame.pack_propagate(False)
        
        tk.Label(
            frame,
            text=title,
            bg=self.colors["bg"],
            fg=self.colors["accent"],
            font=("Segoe UI", 12, "bold")
        ).pack(side=tk.LEFT)
        
        tk.Frame(frame, bg=self.colors["border"], height=2).pack(fill=tk.X, side=tk.BOTTOM)
    
    def _create_status_bar(self):
        """Create bottom status bar"""
        status_frame = tk.Frame(self.root, bg=self.colors["bg_secondary"], height=25)
        status_frame.pack(fill=tk.X, side=tk.BOTTOM)
        status_frame.pack_propagate(False)
        
        self.status_label = tk.Label(
            status_frame,
            text="Ready",
            bg=self.colors["bg_secondary"],
            fg=self.colors["fg"],
            font=("Segoe UI", 9)
        )
        self.status_label.pack(side=tk.LEFT, padx=10)
        
        self.provider_label = tk.Label(
            status_frame,
            text=f"Provider: {AI_MANAGER.get_current().get_name() if AI_MANAGER.get_current() else 'None'}",
            bg=self.colors["bg_secondary"],
            fg=self.colors["fg_secondary"],
            font=("Segoe UI", 9)
        )
        self.provider_label.pack(side=tk.RIGHT, padx=10)
    
    # ─────────────────────────────────────────────────────────────────────────
    # Event Handlers
    # ─────────────────────────────────────────────────────────────────────────
    
    def _bind_events(self):
        """Bind keyboard and window events"""
        # Global hotkey for console toggle
        try:
            hotkey_keyboard.add_hotkey(CONFIG.hotkey_console, self.toggle)
        except Exception as e:
            print(f"Could not register console hotkey: {e}")
    
    def _start_drag(self, event):
        """Start window drag"""
        self._drag_start_x = event.x
        self._drag_start_y = event.y
    
    def _on_drag(self, event):
        """Handle window drag"""
        x = self.root.winfo_x() + event.x - self._drag_start_x
        y = self.root.winfo_y() + event.y - self._drag_start_y
        self.root.geometry(f"+{x}+{y}")
    
    def _on_send_message(self, event=None):
        """Handle chat message send"""
        message = self.chat_input.get().strip()
        if not message:
            return
        
        # Clear input
        self.chat_input.delete(0, tk.END)
        
        # Add user message
        self._add_user_message(message)
        
        # Process message (in background thread)
        threading.Thread(target=self._process_chat_message, args=(message,), daemon=True).start()
    
    def _process_chat_message(self, message):
        """Process chat message with AI"""
        self._update_status("Thinking...")
        
        # Check for special commands
        if message.startswith("/"):
            self._handle_command(message)
            return
        
        # Send to AI
        messages = [
            {"role": "system", "content": "You are ScreenAI's Operator Console assistant. Help the user control their computer and answer questions about ScreenAI's capabilities."},
            {"role": "user", "content": message}
        ]
        
        success, response = AI_MANAGER.chat_completion(messages)
        
        if success:
            self._add_ai_message(response)
        else:
            self._add_system_message(f"Error: {response}")
        
        self._update_status("Ready")
    
    def _handle_command(self, command):
        """Handle special /commands"""
        cmd = command.lower().split()[0]
        
        if cmd == "/help":
            help_text = """Available commands:
/help - Show this help
/run <goal> - Run ScreenAI with goal
/stop - Stop current agent
/screenshot - Take screenshot
/skill <name> - Run a skill
/clear - Clear chat
/status - Show current status"""
            self._add_system_message(help_text)
        
        elif cmd == "/run":
            goal = command[5:].strip()
            if goal:
                self._add_system_message(f"Starting agent with goal: {goal}")
                # TODO: Start agent
            else:
                self._add_system_message("Usage: /run <goal>")
        
        elif cmd == "/stop":
            self._stop_agent()
        
        elif cmd == "/screenshot":
            self._take_screenshot()
        
        elif cmd == "/clear":
            self._clear_chat()
        
        elif cmd == "/status":
            status = f"Agent running: {AGENT_RUNNING}\nCurrent provider: {AI_MANAGER.get_current().get_name() if AI_MANAGER.get_current() else 'None'}"
            self._add_system_message(status)
        
        else:
            self._add_system_message(f"Unknown command: {cmd}. Type /help for available commands.")
        
        self._update_status("Ready")
    
    def _on_terminal_command(self, event=None):
        """Handle terminal command"""
        command = self.terminal_input.get().strip()
        if not command:
            return
        
        self.terminal_input.delete(0, tk.END)
        
        # Add to terminal output
        self._add_terminal_line(f"> {command}", "info")
        
        # Execute command (simplified - just echo for now)
        # In full implementation, this would execute PowerShell commands
        self._add_terminal_line(f"Command executed: {command}", "success")
    
    def _on_opacity_change(self, value):
        """Handle opacity slider change"""
        self.opacity = float(value)
        self._apply_opacity()
    
    def _on_monitor_change(self, event=None):
        """Handle monitor selection change"""
        monitor = self.monitor_var.get().split()[0]
        CONFIG.console_monitor = int(monitor)
    
    def _on_theme_change(self, event=None):
        """Handle theme selection change"""
        self.theme = self.theme_var.get()
        self.colors = self._get_theme_colors()
        self._add_system_message(f"Theme changed to {self.theme}. Restart console to apply.")
    
    # ─────────────────────────────────────────────────────────────────────────
    # UI Update Methods
    # ─────────────────────────────────────────────────────────────────────────
    
    def _add_user_message(self, message):
        """Add user message to chat"""
        self.chat_history.config(state=tk.NORMAL)
        self.chat_history.insert(tk.END, f"\nYou\n", "user")
        self.chat_history.insert(tk.END, f"{message}\n", "user_msg")
        self.chat_history.see(tk.END)
        self.chat_history.config(state=tk.DISABLED)
    
    def _add_ai_message(self, message):
        """Add AI message to chat"""
        self.chat_history.config(state=tk.NORMAL)
        self.chat_history.insert(tk.END, f"\nScreenAI\n", "ai")
        self.chat_history.insert(tk.END, f"{message}\n", "ai_msg")
        self.chat_history.see(tk.END)
        self.chat_history.config(state=tk.DISABLED)
    
    def _add_system_message(self, message):
        """Add system message to chat"""
        self.chat_history.config(state=tk.NORMAL)
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.chat_history.insert(tk.END, f"\n[{timestamp}] ", "system")
        self.chat_history.insert(tk.END, f"{message}\n", "system")
        self.chat_history.see(tk.END)
        self.chat_history.config(state=tk.DISABLED)
    
    def _add_terminal_line(self, text, tag="info"):
        """Add line to terminal output"""
        self.terminal_output.config(state=tk.NORMAL)
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.terminal_output.insert(tk.END, f"[{timestamp}] ", "timestamp")
        self.terminal_output.insert(tk.END, f"{text}\n", tag)
        self.terminal_output.see(tk.END)
        self.terminal_output.config(state=tk.DISABLED)
    
    def _update_status(self, status):
        """Update status bar"""
        if self.status_label:
            self.status_label.config(text=status)
    
    def _update_loop(self):
        """Background update loop for queue processing"""
        while self.running:
            try:
                # Process message queue
                while not CONSOLE_MESSAGE_QUEUE.empty():
                    msg_type, content = CONSOLE_MESSAGE_QUEUE.get_nowait()
                    if msg_type == "chat":
                        self._add_ai_message(content)
                    elif msg_type == "system":
                        self._add_system_message(content)
                    elif msg_type == "status":
                        self._update_status(content)
                
                # Process log queue
                while not CONSOLE_LOG_QUEUE.empty():
                    log_type, message = CONSOLE_LOG_QUEUE.get_nowait()
                    self._add_terminal_line(message, log_type)
                
                time.sleep(0.1)
            except Exception as e:
                print(f"Console update error: {e}")
    
    # ─────────────────────────────────────────────────────────────────────────
    # Action Methods
    # ─────────────────────────────────────────────────────────────────────────
    
    def _toggle_always_on_top(self):
        """Toggle always on top state"""
        self.is_always_on_top = not self.is_always_on_top
        self.root.attributes('-topmost', self.is_always_on_top)
        self.always_on_top_var.set(self.is_always_on_top)
    
    def _toggle_click_through(self):
        """Toggle click-through mode"""
        self.click_through = not self.click_through
        # Note: True click-through requires platform-specific implementation
        # This is a simplified version
        if self.click_through:
            self._add_system_message("Click-through mode enabled (when minimized)")
        else:
            self._add_system_message("Click-through mode disabled")
    
    def _cycle_opacity(self):
        """Cycle through opacity levels"""
        levels = [0.3, 0.5, 0.7, 0.9, 1.0]
        current_idx = levels.index(min(levels, key=lambda x: abs(x - self.opacity)))
        next_idx = (current_idx + 1) % len(levels)
        self.opacity = levels[next_idx]
        self.opacity_slider.set(self.opacity)
        self._apply_opacity()
    
    def _apply_opacity(self):
        """Apply current opacity to window"""
        if self.root:
            self.root.attributes('-alpha', self.opacity)
    
    def _minimize(self):
        """Minimize to taskbar"""
        self.root.iconify()
    
    def _stop_agent(self):
        """Stop running agent"""
        global AGENT_RUNNING
        AGENT_RUNNING = False
        self._add_system_message("Agent stopped")
        self._update_status("Ready")
    
    def _take_screenshot(self):
        """Take screenshot and show in chat"""
        try:
            with mss.mss() as sct:
                monitor = sct.monitors[CONFIG.monitor_index]
                screenshot = sct.grab(monitor)
                img = Image.frombytes("RGB", screenshot.size, screenshot.bgra, "raw", "BGRX")
                path = TEMP_DIR / f"screenshot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                img.save(path)
                self._add_system_message(f"Screenshot saved: {path}")
        except Exception as e:
            self._add_system_message(f"Screenshot error: {e}")
    
    def _show_logs(self):
        """Switch to terminal tab and show logs"""
        self.notebook.select(self.terminal_frame)
        self._list_sessions()
    
    def _clear_chat(self):
        """Clear chat history"""
        self.chat_history.config(state=tk.NORMAL)
        self.chat_history.delete(1.0, tk.END)
        self.chat_history.config(state=tk.DISABLED)
    
    def _list_sessions(self):
        """List recorded sessions in terminal"""
        self._add_terminal_line("Recorded Sessions:", "info")
        try:
            logs = sorted(LOGS_DIR.glob("session_*.jsonl"), key=lambda x: x.stat().st_mtime, reverse=True)
            for i, log in enumerate(logs[:10]):
                self._add_terminal_line(f"  {i+1}. {log.name}", "info")
        except Exception as e:
            self._add_terminal_line(f"Error listing sessions: {e}", "error")
    
    def _refresh_terminal(self):
        """Refresh terminal view"""
        self._add_terminal_line("Terminal refreshed", "success")
    
    def _clear_terminal(self):
        """Clear terminal output"""
        self.terminal_output.config(state=tk.NORMAL)
        self.terminal_output.delete(1.0, tk.END)
        self.terminal_output.config(state=tk.DISABLED)
    
    def _load_skills_list(self):
        """Load and display skills"""
        # Clear existing
        for widget in self.skills_inner.winfo_children():
            widget.destroy()
        
        try:
            skills = sorted(SKILLS_DIR.glob("*.json"))
            
            if not skills:
                tk.Label(
                    self.skills_inner,
                    text="No skills found. Create skills with --extract command.",
                    bg=self.colors["bg"],
                    fg=self.colors["fg_secondary"],
                    font=("Segoe UI", 10)
                ).pack(pady=20)
                return
            
            for skill_file in skills:
                try:
                    with open(skill_file, 'r') as f:
                        skill_data = json.load(f)
                    
                    skill_frame = tk.Frame(
                        self.skills_inner,
                        bg=self.colors["bg_secondary"],
                        padx=10,
                        pady=10
                    )
                    skill_frame.pack(fill=tk.X, pady=5, padx=5)
                    
                    name = skill_data.get('name', skill_file.stem)
                    description = skill_data.get('description', 'No description')
                    actions_count = len(skill_data.get('actions', []))
                    
                    tk.Label(
                        skill_frame,
                        text=f"🎯 {name}",
                        bg=self.colors["bg_secondary"],
                        fg=self.colors["accent"],
                        font=("Segoe UI", 11, "bold")
                    ).pack(anchor=tk.W)
                    
                    tk.Label(
                        skill_frame,
                        text=description,
                        bg=self.colors["bg_secondary"],
                        fg=self.colors["fg"],
                        font=("Segoe UI", 9),
                        wraplength=400
                    ).pack(anchor=tk.W, pady=(5, 0))
                    
                    tk.Label(
                        skill_frame,
                        text=f"{actions_count} actions",
                        bg=self.colors["bg_secondary"],
                        fg=self.colors["fg_secondary"],
                        font=("Segoe UI", 8)
                    ).pack(anchor=tk.W, pady=(5, 0))
                    
                    # Run button
                    run_btn = tk.Button(
                        skill_frame,
                        text="▶ Run",
                        bg=self.colors["accent"],
                        fg="white",
                        relief=tk.FLAT,
                        font=("Segoe UI", 9),
                        command=lambda n=name: self._run_skill(n)
                    )
                    run_btn.pack(anchor=tk.E)
                    
                except Exception as e:
                    print(f"Error loading skill {skill_file}: {e}")
        
        except Exception as e:
            print(f"Error loading skills: {e}")
    
    def _filter_skills(self, event=None):
        """Filter skills based on search"""
        search = self.skills_search.get().lower()
        
        for widget in self.skills_inner.winfo_children():
            if isinstance(widget, tk.Frame):
                # Check if any label contains search text
                found = False
                for child in widget.winfo_children():
                    if isinstance(child, tk.Label):
                        if search in child.cget("text").lower():
                            found = True
                            break
                
                if search and not found:
                    widget.pack_forget()
                else:
                    widget.pack(fill=tk.X, pady=5, padx=5)
    
    def _run_skill(self, skill_name):
        """Run a skill"""
        self._add_system_message(f"Running skill: {skill_name}")
        # TODO: Implement skill execution
    
    def _refresh_provider_list(self):
        """Refresh AI provider list in settings"""
        # Clear existing
        for widget in self.provider_frame.winfo_children():
            widget.destroy()
        
        providers = AI_MANAGER.list_providers()
        
        for name, display_name, available, selected in providers:
            frame = tk.Frame(self.provider_frame, bg=self.colors["bg"])
            frame.pack(fill=tk.X, pady=2)
            
            status_color = self.colors["success"] if available else self.colors["error"]
            status_text = "●" if available else "○"
            
            tk.Label(
                frame,
                text=status_text,
                bg=self.colors["bg"],
                fg=status_color,
                font=("Segoe UI", 12)
            ).pack(side=tk.LEFT)
            
            tk.Label(
                frame,
                text=display_name,
                bg=self.colors["bg"],
                fg=self.colors["fg"],
                font=("Segoe UI", 10)
            ).pack(side=tk.LEFT, padx=10)
            
            if selected:
                tk.Label(
                    frame,
                    text="✓ Active",
                    bg=self.colors["bg"],
                    fg=self.colors["accent"],
                    font=("Segoe UI", 9, "bold")
                ).pack(side=tk.RIGHT)
    
    def _save_settings(self):
        """Save settings to config file"""
        CONFIG.console_opacity = self.opacity
        CONFIG.console_monitor = int(self.monitor_var.get().split()[0])
        CONFIG.console_theme = self.theme_var.get()
        CONFIG.console_always_on_top = self.is_always_on_top
        CONFIG.console_click_through = self.click_through
        
        CONFIG.save()
        self._add_system_message("Settings saved successfully!")
    
    # ─────────────────────────────────────────────────────────────────────────
    # Public Methods
    # ─────────────────────────────────────────────────────────────────────────
    
    def show(self):
        """Show the console window"""
        if self.root is None:
            self.create()
        else:
            self.root.deiconify()
            self.root.lift()
            self.root.attributes('-topmost', self.is_always_on_top)
        self.is_visible = True
    
    def hide(self):
        """Hide the console window"""
        if self.root:
            self.root.withdraw()
        self.is_visible = False
    
    def toggle(self):
        """Toggle console visibility"""
        if self.is_visible:
            self.hide()
        else:
            self.show()
    
    def destroy(self):
        """Destroy the console window"""
        self.running = False
        if self.root:
            self.root.destroy()
            self.root = None
        self.is_visible = False
    
    def run(self):
        """Run the console main loop"""
        if self.root is None:
            self.create()
        self.root.mainloop()


# Global function to send messages to console
def console_message(msg_type, content):
    """Send message to console queue"""
    CONSOLE_MESSAGE_QUEUE.put((msg_type, content))

def console_log(log_type, message):
    """Send log to console queue"""
    CONSOLE_LOG_QUEUE.put((log_type, message))


# ───────────────────────────────────────────────────────────────────────────────
# PLANNING ENGINE
# ───────────────────────────────────────────────────────────────────────────────

class StepStatus(Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"

@dataclass
class PlanStep:
    number: int
    description: str
    action_type: str  # "vision", "powershell", "launch_app", "install", "manual"
    details: Dict[str, Any] = field(default_factory=dict)
    status: StepStatus = StepStatus.PENDING
    result: str = ""
    screenshot_path: Optional[str] = None

@dataclass
class Plan:
    goal: str
    steps: List[PlanStep]
    tools_needed: List[str] = field(default_factory=list)
    estimated_time: str = ""
    can_use_free_tools: bool = True
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())

class PlanningEngine:
    """Break down complex goals into executable steps"""
    
    def __init__(self):
        self.current_plan: Optional[Plan] = None
    
    def create_plan(self, goal: str, available_apps: Dict[str, Any]) -> Plan:
        """
        Create a step-by-step plan to achieve the goal
        """
        # Build context about available tools
        apps_list = list(available_apps.keys())[:20]  # Top 20 apps
        
        system_prompt = f'''You are ScreenAI's Planning Engine.

Your job: Break down complex goals into executable steps.

AVAILABLE TOOLS:
- Vision control: Click, type, scroll, navigate UI
- PowerShell: System commands, file operations, services
- App launcher: Fast launch of installed apps
- Winget: Install new apps (free tools preferred)
- Browser: {CONFIG.default_browser} (default)

INSTALLED APPS (sample):
{json.dumps(apps_list, indent=2)}

USER PREFERENCES:
- Prefer free tools: {CONFIG.prefer_free_tools}
- Default browser: {CONFIG.default_browser}

RESPONSE FORMAT (JSON):
{{
    "analysis": "What needs to be done",
    "tools_needed": ["list", "of", "tools"],
    "can_use_free_tools": true/false,
    "estimated_time": "e.g., 10 minutes",
    "steps": [
        {{
            "number": 1,
            "description": "What to do",
            "action_type": "vision|powershell|launch_app|install|manual",
            "details": {{}}
        }}
    ]
}}

ACTION TYPES:
- vision: Use screen vision (click, type, navigate)
- powershell: Execute PowerShell command
- launch_app: Launch an installed app
- install: Install new software via winget
- manual: Requires user intervention

Create 3-10 steps depending on complexity.'''
        
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Create a plan for: {goal}"}
        ]
        
        success, content = AI_MANAGER.chat_completion(
            messages,
            temperature=0.1,
            max_tokens=1500,
            response_format={"type": "json_object"}
        )
        
        if not success:
            # Fallback: Create simple single-step plan
            return Plan(
                goal=goal,
                steps=[PlanStep(
                    number=1,
                    description=f"Execute: {goal}",
                    action_type="vision",
                    details={"fallback": True}
                )],
                estimated_time="Unknown"
            )
        
        try:
            plan_data = json.loads(content)
            
            steps = []
            for step_data in plan_data.get("steps", []):
                steps.append(PlanStep(
                    number=step_data.get("number", len(steps) + 1),
                    description=step_data.get("description", "Unknown step"),
                    action_type=step_data.get("action_type", "vision"),
                    details=step_data.get("details", {})
                ))
            
            plan = Plan(
                goal=goal,
                steps=steps,
                tools_needed=plan_data.get("tools_needed", []),
                estimated_time=plan_data.get("estimated_time", "Unknown"),
                can_use_free_tools=plan_data.get("can_use_free_tools", True)
            )
            
            self.current_plan = plan
            return plan
            
        except json.JSONDecodeError:
            # Fallback plan
            return Plan(
                goal=goal,
                steps=[PlanStep(
                    number=1,
                    description=f"Execute: {goal}",
                    action_type="vision"
                )]
            )
    
    def execute_step(self, step: PlanStep) -> Tuple[bool, str]:
        """Execute a single plan step"""
        step.status = StepStatus.IN_PROGRESS
        
        # Update console if available
        console_log("info", f"Executing step {step.number}: {step.description}")
        
        try:
            if step.action_type == "powershell":
                # Execute PowerShell command
                command = step.details.get("command", "")
                if command:
                    result = subprocess.run(
                        ["powershell", "-Command", command],
                        capture_output=True,
                        text=True,
                        timeout=30
                    )
                    success = result.returncode == 0
                    output = result.stdout if success else result.stderr
                    
            elif step.action_type == "launch_app":
                # Launch application
                app_name = step.details.get("app", "")
                # This would integrate with PowerShellManager
                success = True
                output = f"Launched {app_name}"
                
            elif step.action_type == "install":
                # Install via winget
                package = step.details.get("package", "")
                # This would integrate with PowerShellManager
                success = True
                output = f"Installed {package}"
                
            else:
                # Vision-based execution (handled by main agent loop)
                success = True
                output = "Vision step queued for execution"
            
            step.status = StepStatus.COMPLETED if success else StepStatus.FAILED
            step.result = output
            return success, output
            
        except Exception as e:
            step.status = StepStatus.FAILED
            step.result = str(e)
            return False, str(e)
    
    def save_plan(self, plan: Plan, filename: str = None):
        """Save plan to file"""
        if filename is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"plan_{timestamp}.json"
        
        filepath = PLANS_DIR / filename
        
        # Convert to dict
        plan_dict = {
            "goal": plan.goal,
            "tools_needed": plan.tools_needed,
            "estimated_time": plan.estimated_time,
            "can_use_free_tools": plan.can_use_free_tools,
            "created_at": plan.created_at,
            "steps": [
                {
                    "number": s.number,
                    "description": s.description,
                    "action_type": s.action_type,
                    "details": s.details,
                    "status": s.status.value,
                    "result": s.result
                }
                for s in plan.steps
            ]
        }
        
        with open(filepath, 'w') as f:
            json.dump(plan_dict, f, indent=2)
        
        return filepath


# ───────────────────────────────────────────────────────────────────────────────
# SESSION LOGGER
# ───────────────────────────────────────────────────────────────────────────────

class SessionLogger:
    """Logs agent sessions for replay and analysis"""
    
    def __init__(self):
        self.session_file: Optional[Path] = None
        self.session_data: List[Dict] = []
        self.start_time: Optional[datetime] = None
    
    def start_session(self, goal: str):
        """Start a new logging session"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.session_file = LOGS_DIR / f"session_{timestamp}.jsonl"
        self.start_time = datetime.now()
        self.session_data = []
        
        # Write session header
        self._log_entry({
            "type": "session_start",
            "timestamp": self.start_time.isoformat(),
            "goal": goal,
            "config": {
                "model": CONFIG.model,
                "monitor": CONFIG.monitor_index
            }
        })
    
    def log_cycle(self, cycle_num: int, screenshot_path: str, 
                  reasoning: str, action: Dict, result: str):
        """Log a single agent cycle"""
        entry = {
            "type": "cycle",
            "cycle": cycle_num,
            "timestamp": datetime.now().isoformat(),
            "screenshot": screenshot_path,
            "reasoning": reasoning,
            "action": action,
            "result": result
        }
        self._log_entry(entry)
    
    def log_action(self, action_type: str, params: Dict, result: str):
        """Log a direct action"""
        entry = {
            "type": "action",
            "timestamp": datetime.now().isoformat(),
            "action_type": action_type,
            "params": params,
            "result": result
        }
        self._log_entry(entry)
    
    def end_session(self, status: str = "completed"):
        """End the logging session"""
        if self.session_file:
            self._log_entry({
                "type": "session_end",
                "timestamp": datetime.now().isoformat(),
                "status": status,
                "duration_seconds": (datetime.now() - self.start_time).total_seconds() if self.start_time else 0
            })
    
    def _log_entry(self, entry: Dict):
        """Write entry to log file"""
        if self.session_file:
            with open(self.session_file, 'a') as f:
                f.write(json.dumps(entry) + '\n')
            self.session_data.append(entry)
    
    def list_sessions(self) -> List[Path]:
        """List all recorded sessions"""
        return sorted(LOGS_DIR.glob("session_*.jsonl"), 
                     key=lambda x: x.stat().st_mtime, 
                     reverse=True)
    
    def load_session(self, session_file: Path) -> List[Dict]:
        """Load a session from file"""
        entries = []
        with open(session_file, 'r') as f:
            for line in f:
                entries.append(json.loads(line.strip()))
        return entries


# ───────────────────────────────────────────────────────────────────────────────
# SKILL MANAGER
# ───────────────────────────────────────────────────────────────────────────────

class SkillManager:
    """Manage reusable action sequences (skills)"""
    
    def __init__(self):
        SKILLS_DIR.mkdir(exist_ok=True)
    
    def save_skill(self, name: str, description: str, actions: List[Dict]):
        """Save a new skill"""
        skill_data = {
            "name": name,
            "description": description,
            "created_at": datetime.now().isoformat(),
            "actions": actions
        }
        
        skill_file = SKILLS_DIR / f"{name}.json"
        with open(skill_file, 'w') as f:
            json.dump(skill_data, f, indent=2)
        
        return skill_file
    
    def load_skill(self, name: str) -> Optional[Dict]:
        """Load a skill by name"""
        skill_file = SKILLS_DIR / f"{name}.json"
        if skill_file.exists():
            with open(skill_file, 'r') as f:
                return json.load(f)
        return None
    
    def list_skills(self) -> List[str]:
        """List all available skills"""
        skills = []
        for skill_file in SKILLS_DIR.glob("*.json"):
            skills.append(skill_file.stem)
        return sorted(skills)
    
    def extract_from_session(self, session_file: Path, name: str, description: str) -> Path:
        """Extract actions from a session log to create a skill"""
        logger = SessionLogger()
        entries = logger.load_session(session_file)
        
        # Extract action entries
        actions = []
        for entry in entries:
            if entry.get("type") in ["action", "cycle"]:
                action_data = {
                    "type": entry.get("action_type") or entry.get("action", {}).get("type"),
                    "params": entry.get("params") or entry.get("action", {}),
                    "timestamp": entry.get("timestamp")
                }
                actions.append(action_data)
        
        return self.save_skill(name, description, actions)
    
    def execute_skill(self, name: str, speed_multiplier: float = 1.0):
        """Execute a skill"""
        skill = self.load_skill(name)
        if not skill:
            return False, f"Skill '{name}' not found"
        
        actions = skill.get("actions", [])
        results = []
        
        for action in actions:
            action_type = action.get("type")
            params = action.get("params", {})
            
            # Apply speed multiplier to delays
            if "delay" in params:
                params["delay"] = params["delay"] / speed_multiplier
            
            # Execute action (simplified - would integrate with main agent)
            result = f"Executed {action_type}"
            results.append(result)
            
            # Delay between actions
            time.sleep(0.5 / speed_multiplier)
        
        return True, results


# ───────────────────────────────────────────────────────────────────────────────
# POWERSHELL MANAGER
# ───────────────────────────────────────────────────────────────────────────────

class PowerShellManager:
    """Execute PowerShell commands and scripts"""
    
    def __init__(self):
        self.apps_cache: Dict[str, str] = {}
        self._load_apps_cache()
    
    def _load_apps_cache(self):
        """Load cached app list"""
        if APPS_CACHE_PATH.exists():
            with open(APPS_CACHE_PATH, 'r') as f:
                self.apps_cache = json.load(f)
    
    def _save_apps_cache(self):
        """Save app list to cache"""
        with open(APPS_CACHE_PATH, 'w') as f:
            json.dump(self.apps_cache, f, indent=2)
    
    def execute(self, command: str, timeout: int = 30) -> Tuple[bool, str]:
        """Execute a PowerShell command"""
        try:
            result = subprocess.run(
                ["powershell", "-Command", command],
                capture_output=True,
                text=True,
                timeout=timeout
            )
            
            if result.returncode == 0:
                return True, result.stdout.strip()
            else:
                return False, result.stderr.strip()
                
        except subprocess.TimeoutExpired:
            return False, "Command timed out"
        except Exception as e:
            return False, str(e)
    
    def scan_installed_apps(self) -> Dict[str, str]:
        """Scan for installed applications"""
        apps = {}
        
        # Scan Start Menu
        start_menu_paths = [
            os.path.expandvars(r"%ProgramData%\Microsoft\Windows\Start Menu\Programs"),
            os.path.expandvars(r"%AppData%\Microsoft\Windows\Start Menu\Programs")
        ]
        
        for path in start_menu_paths:
            if os.path.exists(path):
                for root, dirs, files in os.walk(path):
                    for file in files:
                        if file.endswith('.lnk'):
                            name = file[:-4]  # Remove .lnk
                            apps[name.lower()] = os.path.join(root, file)
        
        # Scan registry
        try:
            import winreg
            reg_paths = [
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
                (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall")
            ]
            
            for hkey, path in reg_paths:
                try:
                    with winreg.OpenKey(hkey, path) as key:
                        for i in range(winreg.QueryInfoKey(key)[0]):
                            try:
                                subkey_name = winreg.EnumKey(key, i)
                                with winreg.OpenKey(key, subkey_name) as subkey:
                                    name, _ = winreg.QueryValueEx(subkey, "DisplayName")
                                    install_location, _ = winreg.QueryValueEx(subkey, "InstallLocation")
                                    if name:
                                        apps[name.lower()] = install_location
                            except:
                                continue
                except:
                    continue
        except:
            pass
        
        # Update cache
        self.apps_cache = apps
        self._save_apps_cache()
        
        return apps
    
    def launch_app(self, app_name: str) -> Tuple[bool, str]:
        """Launch an application by name"""
        app_key = app_name.lower()
        
        # Check cache first
        if app_key in self.apps_cache:
            app_path = self.apps_cache[app_key]
            try:
                if app_path.endswith('.lnk'):
                    os.startfile(app_path)
                else:
                    subprocess.Popen(app_path)
                return True, f"Launched {app_name}"
            except Exception as e:
                return False, str(e)
        
        # Try common names
        common_apps = {
            "chrome": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            "firefox": r"C:\Program Files\Mozilla Firefox\firefox.exe",
            "edge": r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            "notepad": "notepad.exe",
            "calc": "calc.exe",
            "explorer": "explorer.exe"
        }
        
        if app_key in common_apps:
            try:
                subprocess.Popen(common_apps[app_key])
                return True, f"Launched {app_name}"
            except Exception as e:
                return False, str(e)
        
        return False, f"Application '{app_name}' not found"
    
    def get_system_info(self) -> Dict[str, str]:
        """Get system information"""
        info = {}
        
        # OS info
        success, output = self.execute("(Get-CimInstance Win32_OperatingSystem).Caption")
        if success:
            info["os"] = output
        
        # CPU info
        success, output = self.execute("(Get-CimInstance Win32_Processor).Name")
        if success:
            info["cpu"] = output
        
        # RAM info
        success, output = self.execute("[math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 2)")
        if success:
            info["ram_gb"] = output
        
        # GPU info
        success, output = self.execute("(Get-CimInstance Win32_VideoController).Name")
        if success:
            info["gpu"] = output
        
        return info
    
    def list_services(self) -> List[Dict]:
        """List Windows services"""
        success, output = self.execute("Get-Service | Select-Object Name, Status, StartType | ConvertTo-Json")
        if success:
            try:
                services = json.loads(output)
                return services if isinstance(services, list) else [services]
            except:
                return []
        return []
    
    def start_service(self, service_name: str) -> Tuple[bool, str]:
        """Start a Windows service"""
        return self.execute(f"Start-Service -Name '{service_name}'")
    
    def stop_service(self, service_name: str) -> Tuple[bool, str]:
        """Stop a Windows service"""
        return self.execute(f"Stop-Service -Name '{service_name}'")
    
    def restart_service(self, service_name: str) -> Tuple[bool, str]:
        """Restart a Windows service"""
        return self.execute(f"Restart-Service -Name '{service_name}'")
    
    def list_scheduled_tasks(self) -> List[Dict]:
        """List scheduled tasks"""
        success, output = self.execute("Get-ScheduledTask | Where-Object {$_.TaskPath -eq '\\'} | Select-Object TaskName, State | ConvertTo-Json")
        if success:
            try:
                tasks = json.loads(output)
                return tasks if isinstance(tasks, list) else [tasks]
            except:
                return []
        return []
    
    def create_scheduled_task(self, name: str, command: str, trigger: str = "daily") -> Tuple[bool, str]:
        """Create a scheduled task"""
        triggers = {
            "daily": "-Daily -At 9am",
            "hourly": "-Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Hours 1)",
            "weekly": "-Weekly -DaysOfWeek Monday -At 9am",
            "logon": "-AtLogon"
        }
        
        trigger_arg = triggers.get(trigger, triggers["daily"])
        ps_command = f"$action = New-ScheduledTaskAction -Execute 'powershell' -Argument '-Command \"{command}\"'; $trigger = New-ScheduledTaskTrigger {trigger_arg}; Register-ScheduledTask -TaskName '{name}' -Action $action -Trigger $trigger -Force"
        
        return self.execute(ps_command)
    
    def remove_scheduled_task(self, name: str) -> Tuple[bool, str]:
        """Remove a scheduled task"""
        return self.execute(f"Unregister-ScheduledTask -TaskName '{name}' -Confirm:$false")
    
    def activate_window(self, title: str) -> Tuple[bool, str]:
        """Activate a window by title"""
        ps_command = f"$wshell = New-Object -ComObject wscript.shell; $wshell.AppActivate('{title}')"
        return self.execute(ps_command)
    
    def minimize_window(self, title: str) -> Tuple[bool, str]:
        """Minimize a window by title"""
        ps_command = f"Add-Type @\"using System; using System.Runtime.InteropServices; public class WinAPI {{ [DllImport(\"user32.dll\")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow); }}\"@; $proc = Get-Process | Where-Object {{$_.MainWindowTitle -like '*{title}*'}} | Select-Object -First 1; if ($proc) {{ [WinAPI]::ShowWindow($proc.MainWindowHandle, 6) }}"
        return self.execute(ps_command)
    
    def maximize_window(self, title: str) -> Tuple[bool, str]:
        """Maximize a window by title"""
        ps_command = f"Add-Type @\"using System; using System.Runtime.InteropServices; public class WinAPI {{ [DllImport(\"user32.dll\")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow); }}\"@; $proc = Get-Process | Where-Object {{$_.MainWindowTitle -like '*{title}*'}} | Select-Object -First 1; if ($proc) {{ [WinAPI]::ShowWindow($proc.MainWindowHandle, 3) }}"
        return self.execute(ps_command)
    
    def resize_window(self, title: str, width: int, height: int) -> Tuple[bool, str]:
        """Resize a window"""
        ps_command = f"Add-Type @\"using System; using System.Runtime.InteropServices; public class WinAPI {{ [DllImport(\"user32.dll\")] public static extern bool SetWindowPos(IntPtr hWnd, IntPtr hWndInsertAfter, int X, int Y, int cx, int cy, uint uFlags); }}\"@; $proc = Get-Process | Where-Object {{$_.MainWindowTitle -like '*{title}*'}} | Select-Object -First 1; if ($proc) {{ [WinAPI]::SetWindowPos($proc.MainWindowHandle, [IntPtr]::Zero, 0, 0, {width}, {height}, 0x0040) }}"
        return self.execute(ps_command)
    
    def set_always_on_top(self, title: str, on_top: bool = True) -> Tuple[bool, str]:
        """Set window always on top"""
        hwnd_insert_after = "-1" if on_top else "-2"
        ps_command = f"Add-Type @\"using System; using System.Runtime.InteropServices; public class WinAPI {{ [DllImport(\"user32.dll\")] public static extern bool SetWindowPos(IntPtr hWnd, IntPtr hWndInsertAfter, int X, int Y, int cx, int cy, uint uFlags); }}\"@; $proc = Get-Process | Where-Object {{$_.MainWindowTitle -like '*{title}*'}} | Select-Object -First 1; if ($proc) {{ [WinAPI]::SetWindowPos($proc.MainWindowHandle, [IntPtr]{hwnd_insert_after}, 0, 0, 0, 0, 0x0001 -bor 0x0002 -bor 0x0010) }}"
        return self.execute(ps_command)
    
    def set_volume(self, level: int) -> Tuple[bool, str]:
        """Set system volume (0-100)"""
        ps_command = f"$wsh = New-Object -ComObject WScript.Shell; 1..50 | ForEach-Object {{ $wsh.SendKeys([char]174) }}; $vol = [math]::Round({level} / 2); 1..$vol | ForEach-Object {{ $wsh.SendKeys([char]175) }}"
        return self.execute(ps_command)
    
    def mute(self, mute: bool = True) -> Tuple[bool, str]:
        """Mute/unmute system volume"""
        ps_command = "$wsh = New-Object -ComObject WScript.Shell; $wsh.SendKeys([char]173)"
        return self.execute(ps_command)
    
    def kill_process(self, process_name: str) -> Tuple[bool, str]:
        """Kill a process by name"""
        return self.execute(f"Stop-Process -Name '{process_name}' -Force")
    
    def list_processes(self, search: str = None) -> List[Dict]:
        """List running processes"""
        if search:
            success, output = self.execute(f"Get-Process | Where-Object {{$_.ProcessName -like '*{search}*'}} | Select-Object ProcessName, Id, CPU | ConvertTo-Json")
        else:
            success, output = self.execute("Get-Process | Select-Object ProcessName, Id, CPU -First 20 | ConvertTo-Json")
        
        if success:
            try:
                processes = json.loads(output)
                return processes if isinstance(processes, list) else [processes]
            except:
                return []
        return []


# Initialize PowerShell Manager
PS_MANAGER = PowerShellManager()


# ───────────────────────────────────────────────────────────────────────────────
# VISION AGENT
# ───────────────────────────────────────────────────────────────────────────────

class VisionAgent:
    """Main vision-based agent that controls the computer"""
    
    def __init__(self):
        self.logger = SessionLogger()
        self.planner = PlanningEngine()
        self.skills = SkillManager()
        self.cycle_count = 0
        self.max_cycles = CONFIG.max_cycles
    
    def capture_screen(self) -> Tuple[Image.Image, str]:
        """Capture screenshot and return image + path"""
        with mss.mss() as sct:
            monitor = sct.monitors[CONFIG.monitor_index]
            screenshot = sct.grab(monitor)
            img = Image.frombytes("RGB", screenshot.size, screenshot.bgra, "raw", "BGRX")
            
            # Save screenshot
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            path = TEMP_DIR / f"screenshot_{timestamp}.png"
            img.save(path)
            
            return img, str(path)
    
    def encode_image(self, image_path: str) -> str:
        """Encode image to base64"""
        with open(image_path, "rb") as f:
            return base64.b64encode(f.read()).decode()
    
    def get_next_action(self, screenshot_path: str, goal: str, previous_actions: List[Dict] = None) -> Dict:
        """Get next action from AI"""
        base64_image = self.encode_image(screenshot_path)
        
        # Build conversation
        messages = [
            {
                "role": "system",
                "content": f"""You are ScreenAI, a desktop automation assistant.

Your task: Control the computer to achieve the user's goal.

AVAILABLE ACTIONS:
- click(x, y): Click at coordinates
- double_click(x, y): Double click
- right_click(x, y): Right click
- move(x, y): Move mouse to coordinates
- drag(x1, y1, x2, y2): Drag from (x1,y1) to (x2,y2)
- scroll(amount): Scroll up (positive) or down (negative)
- type(text): Type text
- hotkey(key1, key2, ...): Press key combination
- press(key): Press single key
- stop(): Stop the task

RESPONSE FORMAT (JSON):
{{
    "reasoning": "Your thought process",
    "action": {{
        "type": "click|type|hotkey|...",
        "params": {{}}
    }},
    "confidence": 0.0-1.0
}}

SAFETY:
- FAILSAFE is active (move to corner to abort)
- Be precise with coordinates
- If stuck, call stop()

Current monitor: {CONFIG.monitor_index}
Screen size: Check the screenshot"""
            },
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": f"Goal: {goal}\n\nPrevious actions: {json.dumps(previous_actions or [])}\n\nWhat should I do next?"},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{base64_image}"}}
                ]
            }
        ]
        
        success, content = AI_MANAGER.chat_completion(
            messages,
            temperature=CONFIG.temperature,
            max_tokens=CONFIG.max_tokens,
            response_format={"type": "json_object"}
        )
        
        if not success:
            return {
                "reasoning": f"AI error: {content}",
                "action": {"type": "stop", "params": {}},
                "confidence": 0
            }
        
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            return {
                "reasoning": "Failed to parse AI response",
                "action": {"type": "stop", "params": {}},
                "confidence": 0
            }
    
    def execute_action(self, action: Dict) -> str:
        """Execute a single action"""
        action_type = action.get("type", "stop")
        params = action.get("params", {})
        
        try:
            if action_type == "click":
                x, y = params.get("x", 0), params.get("y", 0)
                pyautogui.click(x, y)
                return f"Clicked at ({x}, {y})"
            
            elif action_type == "double_click":
                x, y = params.get("x", 0), params.get("y", 0)
                pyautogui.doubleClick(x, y)
                return f"Double-clicked at ({x}, {y})"
            
            elif action_type == "right_click":
                x, y = params.get("x", 0), params.get("y", 0)
                pyautogui.rightClick(x, y)
                return f"Right-clicked at ({x}, {y})"
            
            elif action_type == "move":
                x, y = params.get("x", 0), params.get("y", 0)
                pyautogui.moveTo(x, y)
                return f"Moved to ({x}, {y})"
            
            elif action_type == "drag":
                x1, y1 = params.get("x1", 0), params.get("y1", 0)
                x2, y2 = params.get("x2", 0), params.get("y2", 0)
                pyautogui.moveTo(x1, y1)
                pyautogui.dragTo(x2, y2)
                return f"Dragged from ({x1}, {y1}) to ({x2}, {y2})"
            
            elif action_type == "scroll":
                amount = params.get("amount", 0)
                pyautogui.scroll(amount)
                return f"Scrolled {amount}"
            
            elif action_type == "type":
                text = params.get("text", "")
                pyautogui.typewrite(text)
                return f"Typed: {text[:50]}{'...' if len(text) > 50 else ''}"
            
            elif action_type == "hotkey":
                keys = params.get("keys", [])
                pyautogui.hotkey(*keys)
                return f"Pressed hotkey: {'+'.join(keys)}"
            
            elif action_type == "press":
                key = params.get("key", "")
                pyautogui.press(key)
                return f"Pressed key: {key}"
            
            elif action_type == "stop":
                return "Stopped by AI"
            
            else:
                return f"Unknown action: {action_type}"
        
        except Exception as e:
            return f"Error executing {action_type}: {str(e)}"
    
    def run(self, goal: str, use_planning: bool = None) -> str:
        """Run the agent to achieve a goal"""
        global AGENT_RUNNING, CURRENT_GOAL, CURRENT_PLAN
        
        if AGENT_RUNNING:
            return "Agent is already running"
        
        AGENT_RUNNING = True
        CURRENT_GOAL = goal
        self.cycle_count = 0
        previous_actions = []
        
        # Start logging
        self.logger.start_session(goal)
        console_message("system", f"Starting agent with goal: {goal}")
        
        # Planning phase
        use_planning = use_planning if use_planning is not None else CONFIG.planning_enabled
        
        if use_planning:
            console_message("system", "Creating plan...")
            apps = PS_MANAGER.apps_cache
            plan = self.planner.create_plan(goal, apps)
            CURRENT_PLAN = plan
            self.planner.save_plan(plan)
            console_message("system", f"Plan created with {len(plan.steps)} steps")
        
        try:
            while AGENT_RUNNING and self.cycle_count < self.max_cycles:
                self.cycle_count += 1
                
                # Capture screen
                img, screenshot_path = self.capture_screen()
                
                # Get action from AI
                console_message("status", f"Cycle {self.cycle_count}: Analyzing...")
                response = self.get_next_action(screenshot_path, goal, previous_actions)
                
                reasoning = response.get("reasoning", "No reasoning provided")
                action = response.get("action", {"type": "stop"})
                confidence = response.get("confidence", 0)
                
                console_log("info", f"Cycle {self.cycle_count}: {reasoning[:100]}...")
                
                # Execute action
                result = self.execute_action(action)
                console_log("success", f"Action: {result}")
                
                # Log cycle
                self.logger.log_cycle(
                    self.cycle_count,
                    screenshot_path,
                    reasoning,
                    action,
                    result
                )
                
                # Track previous actions
                previous_actions.append({
                    "cycle": self.cycle_count,
                    "action": action,
                    "result": result
                })
                
                # Check for stop
                if action.get("type") == "stop":
                    console_message("system", "Agent stopped by AI")
                    break
                
                # Delay between cycles
                time.sleep(CONFIG.delay)
            
            if self.cycle_count >= self.max_cycles:
                console_message("system", f"Reached max cycles ({self.max_cycles})")
                return f"Completed {self.cycle_count} cycles (max reached)"
            
            return f"Completed {self.cycle_count} cycles"
            
        except KeyboardInterrupt:
            console_message("system", "Interrupted by user")
            return "Interrupted by user"
            
        finally:
            AGENT_RUNNING = False
            self.logger.end_session()
            console_message("status", "Ready")


# ───────────────────────────────────────────────────────────────────────────────
# SYSTEM TRAY GUI
# ───────────────────────────────────────────────────────────────────────────────

class ScreenAITray:
    """System tray application with GUI"""
    
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("ScreenAI")
        self.root.geometry("400x500")
        self.root.withdraw()  # Start hidden
        
        self.agent = VisionAgent()
        self.console = None
        
        self._create_ui()
        self._setup_hotkeys()
    
    def _create_ui(self):
        """Create the GUI"""
        # Main frame
        main_frame = tk.Frame(self.root, padx=20, pady=20)
        main_frame.pack(fill=tk.BOTH, expand=True)
        
        # Title
        tk.Label(
            main_frame,
            text="🤖 ScreenAI",
            font=("Segoe UI", 18, "bold")
        ).pack(pady=(0, 10))
        
        tk.Label(
            main_frame,
            text="Desktop Vision Agent",
            font=("Segoe UI", 10),
            fg="gray"
        ).pack(pady=(0, 20))
        
        # Status
        self.status_label = tk.Label(
            main_frame,
            text="Status: Ready",
            font=("Segoe UI", 10),
            fg="green"
        )
        self.status_label.pack(pady=(0, 20))
        
        # Goal input
        tk.Label(
            main_frame,
            text="Goal:",
            font=("Segoe UI", 10)
        ).pack(anchor=tk.W)
        
        self.goal_entry = tk.Entry(main_frame, font=("Segoe UI", 11))
        self.goal_entry.pack(fill=tk.X, pady=(5, 10))
        self.goal_entry.bind('<Return>', lambda e: self._start_agent())
        
        # Buttons
        btn_frame = tk.Frame(main_frame)
        btn_frame.pack(fill=tk.X, pady=10)
        
        tk.Button(
            btn_frame,
            text="▶ Start",
            command=self._start_agent,
            bg="#4CAF50",
            fg="white",
            font=("Segoe UI", 10, "bold"),
            width=12
        ).pack(side=tk.LEFT, padx=5)
        
        tk.Button(
            btn_frame,
            text="⏹ Stop",
            command=self._stop_agent,
            bg="#f44336",
            fg="white",
            font=("Segoe UI", 10, "bold"),
            width=12
        ).pack(side=tk.LEFT, padx=5)
        
        # Skills button
        tk.Button(
            main_frame,
            text="🎯 Quick Skill",
            command=self._show_skills,
            font=("Segoe UI", 10),
            width=20
        ).pack(pady=10)
        
        # Operator Console button
        tk.Button(
            main_frame,
            text="🖥️ Operator Console",
            command=self._toggle_console,
            bg="#2196F3",
            fg="white",
            font=("Segoe UI", 10, "bold"),
            width=20
        ).pack(pady=10)
        
        # Hotkey info
        tk.Label(
            main_frame,
            text="Hotkeys:\nCtrl+Shift+A = Start\nCtrl+Shift+S = Stop\nCtrl+Shift+O = Console",
            font=("Segoe UI", 9),
            fg="gray",
            justify=tk.LEFT
        ).pack(pady=20, anchor=tk.W)
        
        # Log area
        tk.Label(
            main_frame,
            text="Log:",
            font=("Segoe UI", 10)
        ).pack(anchor=tk.W)
        
        self.log_text = scrolledtext.ScrolledText(
            main_frame,
            height=8,
            font=("Consolas", 9)
        )
        self.log_text.pack(fill=tk.BOTH, expand=True, pady=(5, 0))
        
        # Provider info
        provider = AI_MANAGER.get_current()
        tk.Label(
            main_frame,
            text=f"AI: {provider.get_name() if provider else 'None'}",
            font=("Segoe UI", 8),
            fg="gray"
        ).pack(pady=(10, 0))
    
    def _setup_hotkeys(self):
        """Setup global hotkeys"""
        try:
            hotkey_keyboard.add_hotkey(CONFIG.hotkey_trigger, self._start_agent_from_hotkey)
            hotkey_keyboard.add_hotkey(CONFIG.hotkey_stop, self._stop_agent)
            hotkey_keyboard.add_hotkey(CONFIG.hotkey_console, self._toggle_console)
        except Exception as e:
            self._log(f"Hotkey error: {e}")
    
    def _start_agent_from_hotkey(self):
        """Start agent from hotkey (uses clipboard or default)"""
        try:
            import pyperclip
            goal = pyperclip.paste().strip()
            if not goal:
                goal = "Help me"
        except:
            goal = "Help me"
        
        self.goal_entry.delete(0, tk.END)
        self.goal_entry.insert(0, goal)
        self._start_agent()
    
    def _start_agent(self):
        """Start the agent"""
        goal = self.goal_entry.get().strip()
        if not goal:
            messagebox.showwarning("No Goal", "Please enter a goal")
            return
        
        self.status_label.config(text="Status: Running", fg="orange")
        self._log(f"Starting: {goal}")
        
        # Run agent in thread
        threading.Thread(target=self._run_agent, args=(goal,), daemon=True).start()
    
    def _run_agent(self, goal: str):
        """Run agent in background"""
        try:
            result = self.agent.run(goal)
            self.root.after(0, lambda: self._agent_finished(result))
        except Exception as e:
            self.root.after(0, lambda: self._agent_error(str(e)))
    
    def _agent_finished(self, result: str):
        """Called when agent finishes"""
        self.status_label.config(text="Status: Ready", fg="green")
        self._log(f"Finished: {result}")
    
    def _agent_error(self, error: str):
        """Called on agent error"""
        self.status_label.config(text="Status: Error", fg="red")
        self._log(f"Error: {error}")
    
    def _stop_agent(self):
        """Stop the agent"""
        global AGENT_RUNNING
        AGENT_RUNNING = False
        self.status_label.config(text="Status: Stopped", fg="red")
        self._log("Agent stopped by user")
    
    def _show_skills(self):
        """Show skills dialog"""
        skills = self.agent.skills.list_skills()
        
        if not skills:
            messagebox.showinfo("Skills", "No skills saved yet")
            return
        
        # Simple skills menu
        skill_window = tk.Toplevel(self.root)
        skill_window.title("Skills")
        skill_window.geometry("300x400")
        
        tk.Label(skill_window, text="Select Skill:", font=("Segoe UI", 12, "bold")).pack(pady=10)
        
        for skill in skills:
            btn = tk.Button(
                skill_window,
                text=skill,
                command=lambda s=skill: self._run_skill(s, skill_window)
            )
            btn.pack(fill=tk.X, padx=20, pady=5)
    
    def _run_skill(self, skill_name: str, window=None):
        """Run a skill"""
        if window:
            window.destroy()
        
        self._log(f"Running skill: {skill_name}")
        success, result = self.agent.skills.execute_skill(skill_name)
        
        if success:
            self._log(f"Skill completed: {result}")
        else:
            self._log(f"Skill failed: {result}")
    
    def _toggle_console(self):
        """Toggle Operator Console"""
        global CONSOLE_INSTANCE
        
        if CONSOLE_INSTANCE is None:
            CONSOLE_INSTANCE = OperatorConsole()
            CONSOLE_INSTANCE.show()
            self._log("Operator Console opened")
        else:
            CONSOLE_INSTANCE.toggle()
            status = "shown" if CONSOLE_INSTANCE.is_visible else "hidden"
            self._log(f"Operator Console {status}")
    
    def _log(self, message: str):
        """Add to log"""
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log_text.insert(tk.END, f"[{timestamp}] {message}\n")
        self.log_text.see(tk.END)
    
    def show(self):
        """Show the window"""
        self.root.deiconify()
    
    def hide(self):
        """Hide the window"""
        self.root.withdraw()
    
    def run(self):
        """Run the GUI"""
        self.show()
        self.root.mainloop()


# ───────────────────────────────────────────────────────────────────────────────
# CLI INTERFACE
# ───────────────────────────────────────────────────────────────────────────────

def main():
    """Main entry point"""
    import argparse
    
    parser = argparse.ArgumentParser(description="ScreenAI - Desktop Vision Agent")
    parser.add_argument("goal", nargs="?", help="Goal for the agent")
    parser.add_argument("--list", action="store_true", help="List recorded sessions")
    parser.add_argument("--replay", metavar="SESSION", help="Replay a session")
    parser.add_argument("--speed", type=float, default=1.0, help="Replay speed multiplier")
    parser.add_argument("--skills", action="store_true", help="List saved skills")
    parser.add_argument("--skill", metavar="NAME", help="Execute a skill")
    parser.add_argument("--extract", nargs=2, metavar=("SESSION", "NAME"), help="Extract skill from session")
    parser.add_argument("--monitors", action="store_true", help="List available monitors")
    parser.add_argument("--monitor", type=int, default=1, help="Select monitor (1=primary)")
    parser.add_argument("--cycles", type=int, default=30, help="Maximum cycles")
    parser.add_argument("--init-config", action="store_true", help="Create default config file")
    parser.add_argument("--console", action="store_true", help="Launch Operator Console only")
    parser.add_argument("--no-planning", action="store_true", help="Disable planning engine")
    parser.add_argument("--screenshots", action="store_true", help="Save screenshots with logs")
    
    args = parser.parse_args()
    
    # Initialize config
    CONFIG.max_cycles = args.cycles
    CONFIG.monitor_index = args.monitor
    if args.screenshots:
        CONFIG.save_screenshots = True
    if args.no_planning:
        CONFIG.planning_enabled = False
    
    # Handle CLI commands
    if args.init_config:
        CONFIG.save()
        print(f"Created config file: {CONFIG.config_file}")
        return
    
    if args.monitors:
        with mss.mss() as sct:
            print(f"Available monitors: {len(sct.monitors) - 1}")
            for i, monitor in enumerate(sct.monitors[1:], 1):
                print(f"  Monitor {i}: {monitor['width']}x{monitor['height']} at ({monitor['left']}, {monitor['top']})")
        return
    
    if args.list:
        logger = SessionLogger()
        sessions = logger.list_sessions()
        print(f"Recorded sessions: {len(sessions)}")
        for session in sessions[:10]:
            print(f"  {session.name}")
        return
    
    if args.replay:
        session_file = Path(args.replay)
        if not session_file.exists():
            print(f"Session not found: {session_file}")
            return
        
        logger = SessionLogger()
        entries = logger.load_session(session_file)
        
        print(f"Replaying {len(entries)} entries at {args.speed}x speed...")
        
        for entry in entries:
            if entry.get("type") == "action":
                action_type = entry.get("action_type")
                params = entry.get("params", {})
                print(f"  {action_type}: {params}")
                time.sleep(0.5 / args.speed)
        
        print("Replay complete")
        return
    
    if args.skills:
        skills = SkillManager().list_skills()
        print(f"Saved skills: {len(skills)}")
        for skill in skills:
            print(f"  {skill}")
        return
    
    if args.skill:
        skill_manager = SkillManager()
        success, result = skill_manager.execute_skill(args.skill, args.speed)
        if success:
            print(f"Skill executed: {result}")
        else:
            print(f"Skill failed: {result}")
        return
    
    if args.extract:
        session_file = Path(args.extract[0])
        skill_name = args.extract[1]
        
        if not session_file.exists():
            # Try in logs directory
            session_file = LOGS_DIR / session_file.name
        
        skill_manager = SkillManager()
        skill_file = skill_manager.extract_from_session(
            session_file, 
            skill_name, 
            f"Extracted from {session_file.name}"
        )
        print(f"Created skill: {skill_file}")
        return
    
    if args.console:
        # Launch Operator Console only
        console = OperatorConsole()
        console.run()
        return
    
    if args.goal:
        # CLI mode - one shot
        agent = VisionAgent()
        result = agent.run(args.goal)
        print(result)
    else:
        # GUI mode
        app = ScreenAITray()
        app.run()


if __name__ == "__main__":
    main()
