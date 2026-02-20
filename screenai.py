# ScreenAI - Desktop Vision Agent
# Phase 7: Local LLM Support + Multi-Provider AI Backend
# Added: LM Studio, Ollama, OpenAI-compatible local servers, provider switching

import os
import sys
import json
import base64
import time
import threading
import subprocess
import re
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
from tkinter import ttk, scrolledtext, messagebox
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
            "details": {{
                "app_name": "if launching app",
                "ps_command": "if using powershell",
                "search_query": "if installing",
                "confirmation_needed": false
            }}
        }}
    ]
}}

STEP TYPES:
- "vision": Use AI vision to navigate (slow, expensive)
- "powershell": Execute PS command (fast, precise)
- "launch_app": Open known application (fast)
- "install": Install new tool via winget/browser
- "manual": Requires user intervention

GUIDELINES:
- Minimize vision steps (they cost API calls)
- Use PowerShell for file/system operations
- Use launch_app for opening known apps
- Prefer free/open-source tools
- Break complex tasks into 5-15 steps
- Mark steps requiring confirmation
'''

        user_prompt = f'Goal: {goal}\n\nCreate a detailed execution plan.'
        
        try:
            success, content = AI_MANAGER.chat_completion(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=0.2,
                max_tokens=2000,
                response_format={"type": "json_object"}
            )
            
            if not success:
                raise Exception(content)
            
            plan_data = json.loads(content)
            
            steps = []
            for step_data in plan_data.get("steps", []):
                steps.append(PlanStep(
                    number=step_data["number"],
                    description=step_data["description"],
                    action_type=step_data["action_type"],
                    details=step_data.get("details", {}),
                    status=StepStatus.PENDING
                ))
            
            plan = Plan(
                goal=goal,
                steps=steps,
                tools_needed=plan_data.get("tools_needed", []),
                estimated_time=plan_data.get("estimated_time", "unknown"),
                can_use_free_tools=plan_data.get("can_use_free_tools", True)
            )
            
            self.current_plan = plan
            self.save_plan(plan)
            return plan
            
        except Exception as e:
            print(f"Planning error: {e}")
            # Fallback: single-step plan using vision
            return Plan(
                goal=goal,
                steps=[PlanStep(1, f"Achieve goal: {goal}", "vision")],
                estimated_time="unknown"
            )
    
    def save_plan(self, plan: Plan):
        """Save plan to file"""
        plan_file = PLANS_DIR / f"plan_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        with open(plan_file, 'w') as f:
            json.dump({
                "goal": plan.goal,
                "created_at": plan.created_at,
                "estimated_time": plan.estimated_time,
                "tools_needed": plan.tools_needed,
                "can_use_free_tools": plan.can_use_free_tools,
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
            }, f, indent=2)
    
    def update_step_status(self, step_number: int, status: StepStatus, result: str = ""):
        """Update step status"""
        if self.current_plan:
            for step in self.current_plan.steps:
                if step.number == step_number:
                    step.status = status
                    step.result = result
                    break
    
    def get_progress(self) -> Tuple[int, int]:
        """Get (completed, total) steps"""
        if not self.current_plan:
            return 0, 0
        completed = sum(1 for s in self.current_plan.steps if s.status == StepStatus.COMPLETED)
        return completed, len(self.current_plan.steps)

# Global planning engine
PLANNER = PlanningEngine()

# ───────────────────────────────────────────────────────────────────────────────
# VISUAL PROGRESS OVERLAY
# ───────────────────────────────────────────────────────────────────────────────

class ProgressOverlay:
    """Draw progress overlay on screenshots"""
    
    @staticmethod
    def create_overlay_screenshot(plan: Plan, current_step: int) -> str:
        """
        Create a screenshot with progress overlay
        Returns path to overlay image
        """
        # Capture current screen
        with mss.mss() as sct:
            monitor = sct.monitors[CONFIG.monitor_index]
            sct_img = sct.grab(monitor)
            img = Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")
        
        draw = ImageDraw.Draw(img)
        width, height = img.size
        
        # Draw progress bar at top
        bar_height = 60
        draw.rectangle([0, 0, width, bar_height], fill=(30, 30, 30, 200))
        
        # Progress text
        completed, total = sum(1 for s in plan.steps if s.status == StepStatus.COMPLETED), len(plan.steps)
        progress_pct = (completed / total * 100) if total > 0 else 0
        
        try:
            font = ImageFont.truetype("segoeui.ttf", 20)
            font_small = ImageFont.truetype("segoeui.ttf", 14)
        except:
            font = ImageFont.load_default()
            font_small = font
        
        # Title
        draw.text((10, 5), f"🤖 ScreenAI: {plan.goal[:50]}...", fill=(255, 255, 255), font=font)
        draw.text((10, 30), f"Step {current_step}/{total} • {progress_pct:.0f}% Complete", fill=(0, 255, 0), font=font_small)
        
        # Progress bar
        bar_width = width - 20
        filled_width = int(bar_width * (progress_pct / 100))
        draw.rectangle([10, 50, 10 + bar_width, 55], outline=(100, 100, 100))
        draw.rectangle([10, 50, 10 + filled_width, 55], fill=(0, 200, 0))
        
        # Step list on right side (last 3 steps)
        sidebar_width = 300
        sidebar_x = width - sidebar_width
        draw.rectangle([sidebar_x, bar_height, width, height], fill=(20, 20, 20, 220))
        
        y_offset = bar_height + 10
        draw.text((sidebar_x + 10, y_offset), "PLAN STEPS:", fill=(255, 255, 255), font=font)
        y_offset += 25
        
        for step in plan.steps:
            if y_offset > height - 30:
                break
            
            # Status indicator
            if step.status == StepStatus.COMPLETED:
                indicator = "✅"
                color = (0, 255, 0)
            elif step.status == StepStatus.IN_PROGRESS:
                indicator = "▶️"
                color = (255, 255, 0)
            elif step.status == StepStatus.FAILED:
                indicator = "❌"
                color = (255, 0, 0)
            else:
                indicator = "⬜"
                color = (150, 150, 150)
            
            step_text = f"{indicator} {step.number}. {step.description[:35]}"
            draw.text((sidebar_x + 10, y_offset), step_text, fill=color, font=font_small)
            y_offset += 20
        
        # Save overlay
        overlay_path = TEMP_DIR / "overlay.png"
        img.save(overlay_path)
        return str(overlay_path)

# ───────────────────────────────────────────────────────────────────────────────
# ENHANCED POWERSHELL MANAGER
# ───────────────────────────────────────────────────────────────────────────────

class PowerShellManager:
    """Enhanced PowerShell with service, task, and window management"""
    
    def __init__(self):
        self.apps_cache = {}
        self.load_apps_cache()
    
    def run(self, command: str, timeout: int = 30) -> Tuple[bool, str]:
        try:
            ps_command = f'powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "{command}"'
            result = subprocess.run(
                ps_command,
                capture_output=True,
                text=True,
                timeout=timeout,
                shell=True
            )
            output = result.stdout.strip()
            if result.stderr:
                output += f"\n[ERROR] {result.stderr.strip()}"
            return result.returncode == 0, output
        except subprocess.TimeoutExpired:
            return False, "Command timed out"
        except Exception as e:
            return False, f"PowerShell error: {str(e)}"
    
    # ───────────────────────────────────────────────────────────────────────────
    # APP DISCOVERY (from Phase 5)
    # ───────────────────────────────────────────────────────────────────────────
    
    def scan_installed_apps(self) -> Dict[str, str]:
        apps = {}
        
        # Method 1: Get-StartApps
        success, output = self.run(
            'Get-StartApps | Where-Object { $_.Name -notmatch "^ms-" } | Select-Object Name, AppID | ConvertTo-Json -Compress'
        )
        if success and output:
            try:
                start_apps = json.loads(output)
                for app in start_apps if isinstance(start_apps, list) else [start_apps]:
                    name = app.get('Name', '').strip()
                    app_id = app.get('AppID', '')
                    if name and app_id:
                        apps[name.lower()] = {'type': 'uwp', 'id': app_id, 'name': name}
            except:
                pass
        
        # Method 2: Registry
        success, output = self.run(
            'Get-ItemProperty "HKLM:\\Software\\Wow6432Node\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*" | '
            'Where-Object { $_.DisplayName -and $_.InstallLocation } | '
            'Select-Object DisplayName, InstallLocation, DisplayIcon | ConvertTo-Json -Compress'
        )
        if success and output:
            try:
                programs = json.loads(output)
                for prog in programs if isinstance(programs, list) else [programs]:
                    name = prog.get('DisplayName', '').strip()
                    location = prog.get('InstallLocation', '')
                    icon = prog.get('DisplayIcon', '')
                    if name and location:
                        exe_path = self._find_main_exe(location, name)
                        apps[name.lower()] = {
                            'type': 'exe',
                            'path': exe_path or icon,
                            'location': location,
                            'name': name
                        }
            except:
                pass
        
        # Method 3: Common paths
        common_paths = [
            ("Chrome", r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
            ("Chrome", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
            ("Firefox", r"C:\Program Files\Mozilla Firefox\firefox.exe"),
            ("Edge", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
            ("VS Code", os.path.expandvars(r"%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe")),
            ("Notepad++", r"C:\Program Files\Notepad++\notepad++.exe"),
            ("Android Studio", os.path.expandvars(r"%PROGRAMFILES%\Android\Android Studio\bin\studio64.exe")),
            ("Git", os.path.expandvars(r"%PROGRAMFILES%\Git\bin\git.exe")),
            ("Python", os.path.expandvars(r"%LOCALAPPDATA%\Programs\Python\Python311\python.exe")),
            ("Node.js", os.path.expandvars(r"%PROGRAMFILES%\nodejs\node.exe")),
            ("Docker Desktop", os.path.expandvars(r"%PROGRAMFILES%\Docker\Docker\Docker Desktop.exe")),
        ]
        
        for name, path in common_paths:
            if os.path.exists(path):
                apps[name.lower()] = {'type': 'exe', 'path': path, 'name': name}
        
        self.apps_cache = apps
        self.save_apps_cache()
        return apps
    
    def _find_main_exe(self, directory: str, app_name: str) -> Optional[str]:
        if not os.path.exists(directory):
            return None
        
        possible_names = [
            app_name.replace(' ', '') + '.exe',
            app_name.replace(' ', '-') + '.exe',
            app_name.replace(' ', '_') + '.exe',
            app_name.split()[0] + '.exe',
        ]
        
        for root, dirs, files in os.walk(directory):
            for file in files:
                if file.lower().endswith('.exe'):
                    if any(p.lower() == file.lower() for p in possible_names):
                        return os.path.join(root, file)
                    if file.lower() in ['app.exe', 'application.exe', f"{app_name.lower()}.exe"]:
                        return os.path.join(root, file)
        
        return None
    
    def save_apps_cache(self):
        with open(APPS_CACHE_PATH, 'w') as f:
            json.dump(self.apps_cache, f, indent=2)
    
    def load_apps_cache(self):
        if APPS_CACHE_PATH.exists():
            try:
                with open(APPS_CACHE_PATH, 'r') as f:
                    self.apps_cache = json.load(f)
            except:
                self.apps_cache = {}
    
    def find_app(self, query: str) -> Optional[Dict]:
        query = query.lower().strip()
        if query in self.apps_cache:
            return self.apps_cache[query]
        for name, info in self.apps_cache.items():
            if query in name or name in query:
                return info
        return None
    
    def launch_app(self, app_name: str) -> Tuple[bool, str]:
        app = self.find_app(app_name)
        if not app:
            self.scan_installed_apps()
            app = self.find_app(app_name)
        
        if not app:
            return False, f"App not found: {app_name}"
        
        app_type = app.get('type')
        
        try:
            if app_type == 'exe':
                exe_path = app.get('path')
                if exe_path and os.path.exists(exe_path):
                    subprocess.Popen(f'"{exe_path}"', shell=True)
                    return True, f"Launched {app['name']}"
                else:
                    subprocess.Popen(f'start "" "{app["name"]}"', shell=True)
                    return True, f"Launched {app['name']} (fallback)"
            elif app_type == 'uwp':
                app_id = app.get('id')
                subprocess.Popen(f'start shell:AppsFolder\\{app_id}', shell=True)
                return True, f"Launched {app['name']}"
            else:
                subprocess.Popen(f'start "" "{app["name"]}"', shell=True)
                return True, f"Launched {app['name']}"
        except Exception as e:
            return False, f"Launch error: {str(e)}"
    
    # ───────────────────────────────────────────────────────────────────────────
    # SERVICE MANAGEMENT
    # ───────────────────────────────────────────────────────────────────────────
    
    def list_services(self, status: str = None) -> List[Dict]:
        """List Windows services"""
        filter_cmd = f" | Where-Object {{ $_.Status -eq '{status}' }}" if status else ""
        success, output = self.run(
            f'Get-Service{filter_cmd} | Select-Object Name, DisplayName, Status | ConvertTo-Json'
        )
        if success:
            try:
                services = json.loads(output)
                return services if isinstance(services, list) else [services]
            except:
                pass
        return []
    
    def start_service(self, service_name: str) -> Tuple[bool, str]:
        return self.run(f'Start-Service "{service_name}"')
    
    def stop_service(self, service_name: str) -> Tuple[bool, str]:
        return self.run(f'Stop-Service "{service_name}"')
    
    def restart_service(self, service_name: str) -> Tuple[bool, str]:
        return self.run(f'Restart-Service "{service_name}"')
    
    # ───────────────────────────────────────────────────────────────────────────
    # SCHEDULED TASKS
    # ───────────────────────────────────────────────────────────────────────────
    
    def create_scheduled_task(self, name: str, command: str, trigger: str = "daily", time: str = "09:00") -> Tuple[bool, str]:
        """
        Create a scheduled task
        trigger: daily, hourly, weekly, atlogon
        """
        if trigger == "daily":
            trigger_cmd = f"-Daily -At '{time}'"
        elif trigger == "hourly":
            trigger_cmd = "-Once -RepetitionInterval (New-TimeSpan -Hours 1)"
        elif trigger == "weekly":
            trigger_cmd = f"-Weekly -DaysOfWeek Monday -At '{time}'"
        elif trigger == "atlogon":
            trigger_cmd = "-AtLogOn"
        else:
            trigger_cmd = f"-Daily -At '{time}'"
        
        ps_script = f'''
$Action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "{command}"
$Trigger = New-ScheduledTaskTrigger {trigger_cmd}
$Principal = New-ScheduledTaskPrincipal -UserId "$env:USERNAME" -RunLevel Highest
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName "{name}" -Action $Action -Trigger $Trigger -Principal $Principal -Settings $Settings -Force
'''
        return self.run(ps_script)
    
    def remove_scheduled_task(self, name: str) -> Tuple[bool, str]:
        return self.run(f'Unregister-ScheduledTask -TaskName "{name}" -Confirm:$false')
    
    def list_scheduled_tasks(self) -> List[Dict]:
        success, output = self.run(
            'Get-ScheduledTask | Where-Object {{ $_.TaskPath -eq "\\" }} | Select-Object TaskName, State | ConvertTo-Json'
        )
        if success:
            try:
                tasks = json.loads(output)
                return tasks if isinstance(tasks, list) else [tasks]
            except:
                pass
        return []
    
    # ───────────────────────────────────────────────────────────────────────────
    # WINDOW MANAGEMENT
    # ───────────────────────────────────────────────────────────────────────────
    
    def list_windows(self) -> List[Dict]:
        """List all visible windows"""
        success, output = self.run(
            'Get-Process | Where-Object {{ $_.MainWindowTitle -ne "" }} | Select-Object ProcessName, MainWindowTitle, Id | ConvertTo-Json'
        )
        if success:
            try:
                windows = json.loads(output)
                return windows if isinstance(windows, list) else [windows]
            except:
                pass
        return []
    
    def find_window(self, title_pattern: str) -> Optional[Dict]:
        """Find window by title pattern"""
        windows = self.list_windows()
        for window in windows:
            title = window.get('MainWindowTitle', '')
            if title_pattern.lower() in title.lower():
                return window
        return None
    
    def activate_window(self, process_name: str) -> Tuple[bool, str]:
        """Bring window to front"""
        ps_script = f'''
$proc = Get-Process | Where-Object {{ $_.ProcessName -like "*{process_name}*" -and $_.MainWindowHandle -ne 0 }} | Select-Object -First 1
if ($proc) {{
    $hwnd = $proc.MainWindowHandle
    [void] [System.Reflection.Assembly]::LoadWithPartialName("Microsoft.VisualBasic")
    [Microsoft.VisualBasic.Interaction]::AppActivate($proc.Id)
}}'''
        return self.run(ps_script)
    
    def minimize_window(self, process_name: str) -> Tuple[bool, str]:
        ps_script = f'''
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class WinAPI {{
    [DllImport("user32.dll")]
    public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
}}
"@
$proc = Get-Process | Where-Object {{ $_.ProcessName -like "*{process_name}*" }} | Select-Object -First 1
if ($proc) {{ [WinAPI]::ShowWindow($proc.MainWindowHandle, 6) }}  # 6 = minimize
'''
        return self.run(ps_script)
    
    def maximize_window(self, process_name: str) -> Tuple[bool, str]:
        ps_script = f'''
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class WinAPI {{
    [DllImport("user32.dll")]
    public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
}}
"@
$proc = Get-Process | Where-Object {{ $_.ProcessName -like "*{process_name}*" }} | Select-Object -First 1
if ($proc) {{ [WinAPI]::ShowWindow($proc.MainWindowHandle, 3) }}  # 3 = maximize
'''
        return self.run(ps_script)
    
    def resize_window(self, process_name: str, width: int, height: int) -> Tuple[bool, str]:
        ps_script = f'''
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class WinAPI {{
    [DllImport("user32.dll")]
    public static extern bool SetWindowPos(IntPtr hWnd, IntPtr hWndInsertAfter, int X, int Y, int cx, int cy, uint uFlags);
}}
"@
$proc = Get-Process | Where-Object {{ $_.ProcessName -like "*{process_name}*" }} | Select-Object -First 1
if ($proc) {{ 
    [WinAPI]::SetWindowPos($proc.MainWindowHandle, [IntPtr]::Zero, 0, 0, {width}, {height}, 0x0040)
}}
'''
        return self.run(ps_script)
    
    def set_always_on_top(self, process_name: str, on_top: bool = True) -> Tuple[bool, str]:
        hwnd_insert_after = "-1" if on_top else "-2"  # -1 = HWND_TOPMOST, -2 = HWND_NOTOPMOST
        ps_script = f'''
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class WinAPI {{
    [DllImport("user32.dll")]
    public static extern bool SetWindowPos(IntPtr hWnd, IntPtr hWndInsertAfter, int X, int Y, int cx, int cy, uint uFlags);
}}
"@
$proc = Get-Process | Where-Object {{ $_.ProcessName -like "*{process_name}*" }} | Select-Object -First 1
if ($proc) {{ 
    [WinAPI]::SetWindowPos($proc.MainWindowHandle, [IntPtr]{hwnd_insert_after}, 0, 0, 0, 0, 0x0003)
}}
'''
        return self.run(ps_script)
    
    # ───────────────────────────────────────────────────────────────────────────
    # INSTALLATION (Free tools preferred)
    # ───────────────────────────────────────────────────────────────────────────
    
    def install_via_winget(self, package_name: str) -> Tuple[bool, str]:
        """Install package via winget (free)"""
        return self.run(f'winget install "{package_name}" --accept-source-agreements --accept-package-agreements', timeout=300)
    
    def search_winget(self, query: str) -> List[Dict]:
        """Search for packages on winget"""
        success, output = self.run(f'winget search "{query}" | ConvertTo-Json')
        if success:
            try:
                results = json.loads(output)
                return results if isinstance(results, list) else []
            except:
                pass
        return []
    
    def is_tool_installed(self, tool_name: str) -> bool:
        """Check if a tool is already installed"""
        # Check in app cache
        if self.find_app(tool_name):
            return True
        # Check via winget
        success, _ = self.run(f'winget list --id "{tool_name}"')
        return success
    
    # ───────────────────────────────────────────────────────────────────────────
    # SYSTEM INFO
    # ───────────────────────────────────────────────────────────────────────────
    
    def get_system_info(self) -> Dict:
        info = {}
        
        success, output = self.run(
            'Get-CimInstance Win32_ComputerSystem | Select-Object TotalPhysicalMemory, NumberOfProcessors | ConvertTo-Json'
        )
        if success:
            try:
                data = json.loads(output)
                info['memory_gb'] = round(data.get('TotalPhysicalMemory', 0) / (1024**3), 2)
                info['processors'] = data.get('NumberOfProcessors', 0)
            except:
                pass
        
        success, output = self.run(
            'Get-CimInstance Win32_OperatingSystem | Select-Object Caption, Version, OSArchitecture | ConvertTo-Json'
        )
        if success:
            try:
                data = json.loads(output)
                info['os'] = data.get('Caption', 'Unknown')
                info['os_version'] = data.get('Version', '')
                info['architecture'] = data.get('OSArchitecture', '')
            except:
                pass
        
        return info
    
    def kill_process(self, process_name: str) -> Tuple[bool, str]:
        return self.run(f'Stop-Process -Name "{process_name}" -Force')

PS_MANAGER = PowerShellManager()

# ───────────────────────────────────────────────────────────────────────────────
# SCREEN CAPTURE
# ───────────────────────────────────────────────────────────────────────────────

def capture_screen(save_copy=False, monitor_index=None, overlay_path: str = None):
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
    "action": "click|double_click|right_click|move|drag|scroll|type|hotkey|press|launch_app|powershell|stop",
    "x": integer, "y": integer,
    "text": "for typing",
    "keys": ["ctrl", "c"],
    "amount": 3,
    "duration": 0.3,
    "button": "left",
    "app_name": "for launch_app",
    "ps_command": "for powershell",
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

def execute_action(action) -> Tuple[bool, str]:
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
        elif act == "launch_app":
            app_name = action.get("app_name", "")
            success, msg = PS_MANAGER.launch_app(app_name)
            return success, f"Launch: {msg}"
        elif act == "powershell":
            command = action.get("ps_command", "")
            success, output = PS_MANAGER.run(command)
            return success, f"PS: {output[:100]}"
        
        return True, f"Unknown: {act}"
    except Exception as e:
        return True, f"Error: {str(e)}"

# ───────────────────────────────────────────────────────────────────────────────
# PLAN EXECUTION ENGINE
# ───────────────────────────────────────────────────────────────────────────────

def execute_plan_step(step: PlanStep, status_cb=None) -> bool:
    """Execute a single plan step"""
    global STEP_CONFIRMED
    
    step.status = StepStatus.IN_PROGRESS
    
    if status_cb:
        status_cb(f"▶️ Step {step.number}: {step.description}")
    
    # Wait for confirmation if needed
    if CONFIG.confirm_each_step or step.details.get("confirmation_needed"):
        if status_cb:
            status_cb(f"⏸️ Step {step.number}: Press {CONFIG.hotkey_confirm} to confirm")
        STEP_CONFIRMED.clear()
        STEP_CONFIRMED.wait(timeout=60)  # Wait up to 60 seconds
        if not STEP_CONFIRMED.is_set():
            if status_cb:
                status_cb(f"⏭️ Step {step.number}: Timeout, skipping")
            step.status = StepStatus.SKIPPED
            return False
    
    # Execute based on action type
    success = False
    result = ""
    
    try:
        if step.action_type == "launch_app":
            app_name = step.details.get("app_name", "")
            success, result = PS_MANAGER.launch_app(app_name)
        
        elif step.action_type == "powershell":
            command = step.details.get("ps_command", "")
            success, result = PS_MANAGER.run(command)
        
        elif step.action_type == "install":
            package = step.details.get("package", "")
            if CONFIG.prefer_free_tools:
                success, result = PS_MANAGER.install_via_winget(package)
            else:
                # Open browser to download page
                browser = PS_MANAGER.find_app(CONFIG.default_browser)
                if browser:
                    search_query = step.details.get("search_query", package)
                    url = f"https://www.google.com/search?q={search_query}+download"
                    subprocess.Popen(f'start {CONFIG.default_browser} "{url}"', shell=True)
                    success = True
                    result = f"Opened browser to search for {package}"
        
        elif step.action_type == "vision":
            # Use AI vision for this step
            screenshot_b64, _ = capture_screen()
            action = get_next_action(screenshot_b64, step.description)
            success, result = execute_action(action)
        
        elif step.action_type == "manual":
            # User needs to do this manually
            messagebox.showinfo("Manual Step Required", step.description)
            success = True
            result = "Completed manually by user"
        
        else:
            result = f"Unknown action type: {step.action_type}"
            success = False
    
    except Exception as e:
        success = False
        result = f"Error: {str(e)}"
    
    step.result = result
    step.status = StepStatus.COMPLETED if success else StepStatus.FAILED
    
    if status_cb:
        status_cb(f"{'✅' if success else '❌'} Step {step.number}: {result[:50]}")
    
    return success

def run_agent_with_plan(goal: str, status_cb=None):
    """Execute goal using planning engine"""
    global AGENT_RUNNING, STEP_CONFIRMED
    
    AGENT_RUNNING = True
    
    if status_cb:
        status_cb(f"🎯 Planning: {goal}")
    
    # Create plan
    plan = PLANNER.create_plan(goal, PS_MANAGER.apps_cache)
    
    if status_cb:
        status_cb(f"📋 Plan created: {len(plan.steps)} steps, ~{plan.estimated_time}")
        for step in plan.steps:
            status_cb(f"   {step.number}. {step.description}")
    
    # Execute steps
    all_success = True
    for step in plan.steps:
        if not AGENT_RUNNING:
            if status_cb:
                status_cb("🛑 Stopped by user")
            break
        
        # Show visual overlay if enabled
        if CONFIG.visual_confirmation and plan:
            overlay_path = ProgressOverlay.create_overlay_screenshot(plan, step.number)
            # Could display overlay here
        
        success = execute_plan_step(step, status_cb)
        if not success:
            all_success = False
            if step.details.get("critical", False):
                if status_cb:
                    status_cb("❌ Critical step failed, aborting plan")
                break
        
        time.sleep(CONFIG.delay)
    
    # Save final plan state
    PLANNER.save_plan(plan)
    
    if status_cb:
        completed, total = PLANNER.get_progress()
        status_cb(f"✅ Plan complete: {completed}/{total} steps done")
    
    AGENT_RUNNING = False

# ───────────────────────────────────────────────────────────────────────────────
# SYSTEM TRAY GUI
# ───────────────────────────────────────────────────────────────────────────────

class ScreenAITray:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("ScreenAI")
        self.root.geometry("600x700")
        self.root.protocol("WM_DELETE_WINDOW", self.hide_window)
        
        self.status_text = tk.StringVar(value="Ready")
        self.goal_text = tk.StringVar()
        
        self.build_ui()
        self.register_hotkeys()
        self.root.withdraw()
    
    def build_ui(self):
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
        
        tk.Button(btn_frame, text="▶️ Start (With Plan)", command=self.start_agent,
                 bg="#0e639c", fg="white", font=("Segoe UI", 10),
                 padx=15, pady=5).pack(side=tk.LEFT, padx=3)
        
        tk.Button(btn_frame, text="👁️ Vision Only", command=self.start_vision_only,
                 bg="#3c3c3c", fg="white", font=("Segoe UI", 10),
                 padx=15, pady=5).pack(side=tk.LEFT, padx=3)
        
        tk.Button(btn_frame, text="⏹️ Stop", command=self.stop_agent,
                 bg="#c75450", fg="white", font=("Segoe UI", 10),
                 padx=15, pady=5).pack(side=tk.LEFT, padx=3)
        
        # Planning options
        plan_frame = tk.LabelFrame(content, text="Planning Options", 
                                   bg="#1e1e1e", fg="white", font=("Segoe UI", 9))
        plan_frame.pack(fill=tk.X, pady=5)
        
        self.planning_var = tk.BooleanVar(value=CONFIG.planning_enabled)
        self.confirm_var = tk.BooleanVar(value=CONFIG.confirm_each_step)
        self.visual_var = tk.BooleanVar(value=CONFIG.visual_confirmation)
        
        tk.Checkbutton(plan_frame, text="Enable Planning", variable=self.planning_var,
                      bg="#1e1e1e", fg="white", selectcolor="#2d2d2d",
                      activebackground="#1e1e1e", activeforeground="white").pack(anchor=tk.W, padx=5)
        
        tk.Checkbutton(plan_frame, text="Confirm Each Step", variable=self.confirm_var,
                      bg="#1e1e1e", fg="white", selectcolor="#2d2d2d",
                      activebackground="#1e1e1e", activeforeground="white").pack(anchor=tk.W, padx=5)
        
        tk.Checkbutton(plan_frame, text="Visual Overlay", variable=self.visual_var,
                      bg="#1e1e1e", fg="white", selectcolor="#2d2d2d",
                      activebackground="#1e1e1e", activeforeground="white").pack(anchor=tk.W, padx=5)
        
        # AI Provider selection
        provider_frame = tk.LabelFrame(content, text="AI Provider", 
                                       bg="#1e1e1e", fg="white", font=("Segoe UI", 9))
        provider_frame.pack(fill=tk.X, pady=5)
        
        self.provider_var = tk.StringVar(value=AI_MANAGER.current_provider or "auto")
        
        provider_btn_frame = tk.Frame(provider_frame, bg="#1e1e1e")
        provider_btn_frame.pack(fill=tk.X, padx=5, pady=5)
        
        tk.Button(provider_btn_frame, text="🔄 Auto-Select", command=self.auto_select_provider,
                 bg="#2d2d2d", fg="white", font=("Segoe UI", 9), padx=10).pack(side=tk.LEFT, padx=2)
        
        tk.Button(provider_btn_frame, text="📋 List Providers", command=self.list_providers,
                 bg="#2d2d2d", fg="white", font=("Segoe UI", 9), padx=10).pack(side=tk.LEFT, padx=2)
        
        self.provider_label = tk.Label(provider_frame, text="Current: Detecting...", 
                                       bg="#1e1e1e", fg="#888888", font=("Segoe UI", 8))
        self.provider_label.pack(anchor=tk.W, padx=5)
        
        # Update provider label
        self.update_provider_label()
        
        # PowerShell actions
        ps_frame = tk.LabelFrame(content, text="PowerShell Tools", 
                                  bg="#1e1e1e", fg="white", font=("Segoe UI", 9))
        ps_frame.pack(fill=tk.X, pady=5)
        
        ps_btn_frame = tk.Frame(ps_frame, bg="#1e1e1e")
        ps_btn_frame.pack(fill=tk.X, padx=5, pady=5)
        
        tk.Button(ps_btn_frame, text="📱 Scan Apps", command=self.scan_apps,
                 bg="#2d2d2d", fg="white", font=("Segoe UI", 9), padx=10).pack(side=tk.LEFT, padx=2)
        
        tk.Button(ps_btn_frame, text="🔧 Services", command=self.show_services,
                 bg="#2d2d2d", fg="white", font=("Segoe UI", 9), padx=10).pack(side=tk.LEFT, padx=2)
        
        tk.Button(ps_btn_frame, text="📅 Tasks", command=self.show_tasks,
                 bg="#2d2d2d", fg="white", font=("Segoe UI", 9), padx=10).pack(side=tk.LEFT, padx=2)
        
        tk.Button(ps_btn_frame, text="🪟 Windows", command=self.show_windows,
                 bg="#2d2d2d", fg="white", font=("Segoe UI", 9), padx=10).pack(side=tk.LEFT, padx=2)
        
        # Status log
        tk.Label(content, text="Status Log:", font=("Segoe UI", 10),
                bg="#1e1e1e", fg="white").pack(anchor=tk.W, pady=(10,5))
        
        self.log_text = scrolledtext.ScrolledText(content, height=15,
                                                  bg="#1e1e1e", fg="#cccccc",
                                                  font=("Consolas", 9),
                                                  insertbackground="white")
        self.log_text.pack(fill=tk.BOTH, expand=True)
        
        # Hotkey info
        tk.Label(content, text=f"Hotkeys: {CONFIG.hotkey_trigger}=Start  {CONFIG.hotkey_stop}=Stop  {CONFIG.hotkey_confirm}=Confirm Step",
                font=("Segoe UI", 8), bg="#1e1e1e", fg="#888888").pack(anchor=tk.W, pady=5)
        
        self.setup_tray()
    
    def setup_tray(self):
        try:
            from pystray import Icon, Menu, MenuItem
            from PIL import Image, ImageDraw
            
            icon_image = self.create_tray_icon()
            
            menu = Menu(
                MenuItem("Show", self.show_window),
                MenuItem("Start Agent", self.start_agent),
                MenuItem("Stop Agent", self.stop_agent),
                Menu.SEPARATOR,
                MenuItem("Exit", self.exit_app)
            )
            
            self.tray_icon = Icon("ScreenAI", icon_image, "ScreenAI", menu)
            threading.Thread(target=self.tray_icon.run, daemon=True).start()
            
        except ImportError:
            self.log("⚠️ pystray not installed")
    
    def create_tray_icon(self):
        width = 64
        height = 64
        image = Image.new('RGB', (width, height), color='#2d2d2d')
        dc = ImageDraw.Draw(image)
        dc.ellipse([8, 8, width-8, height-8], fill='#0e639c', outline='#ffffff', width=2)
        dc.text((width//2-8, height//2-8), "AI", fill='white')
        return image
    
    def register_hotkeys(self):
        try:
            hotkey_keyboard.add_hotkey(CONFIG.hotkey_trigger, self.start_agent)
            hotkey_keyboard.add_hotkey(CONFIG.hotkey_stop, self.stop_agent)
            hotkey_keyboard.add_hotkey(CONFIG.hotkey_confirm, self.confirm_step)
        except Exception as e:
            self.log(f"⚠️ Hotkey error: {e}")
    
    def confirm_step(self):
        """Confirm current step"""
        global STEP_CONFIRMED
        STEP_CONFIRMED.set()
        self.log("✅ Step confirmed")
    
    def start_agent(self):
        """Start agent with planning"""
        global AGENT_THREAD
        
        if AGENT_RUNNING:
            self.log("⚠️ Agent already running")
            return
        
        goal = self.goal_text.get().strip()
        if not goal:
            self.log("❌ Enter a goal first")
            return
        
        # Update config from UI
        CONFIG.planning_enabled = self.planning_var.get()
        CONFIG.confirm_each_step = self.confirm_var.get()
        CONFIG.visual_confirmation = self.visual_var.get()
        
        self.log(f"🚀 Starting with planning: {goal}")
        
        AGENT_THREAD = threading.Thread(
            target=run_agent_with_plan,
            args=(goal, self.update_status),
            daemon=True
        )
        AGENT_THREAD.start()
    
    def start_vision_only(self):
        """Start agent without planning (vision only)"""
        global AGENT_THREAD
        
        if AGENT_RUNNING:
            self.log("⚠️ Agent already running")
            return
        
        goal = self.goal_text.get().strip()
        if not goal:
            self.log("❌ Enter a goal first")
            return
        
        self.log(f"🚀 Starting (vision only): {goal}")
        
        # Run old-style agent
        AGENT_THREAD = threading.Thread(
            target=self._run_vision_only,
            args=(goal,),
            daemon=True
        )
        AGENT_THREAD.start()
    
    def _run_vision_only(self, goal):
        """Legacy vision-only mode"""
        global AGENT_RUNNING
        AGENT_RUNNING = True
        
        history = []
        for cycle in range(1, CONFIG.max_cycles + 1):
            if not AGENT_RUNNING:
                break
            
            self.update_status(f"[{cycle}] Capturing...")
            screenshot_b64, _ = capture_screen()
            
            self.update_status(f"[{cycle}] Thinking...")
            action = get_next_action(screenshot_b64, goal, history)
            
            cont, msg = execute_action(action)
            self.update_status(f"[{cycle}] → {msg}")
            
            history.append({"action": action.get("action"), "result": msg})
            
            if not cont:
                break
            
            time.sleep(CONFIG.delay)
        
        AGENT_RUNNING = False
    
    def auto_select_provider(self):
        """Auto-select best available provider"""
        selected = AI_MANAGER.auto_select()
        if selected:
            self.log(f"✅ Auto-selected provider: {selected}")
        else:
            self.log("❌ No AI provider available")
        self.update_provider_label()
    
    def list_providers(self):
        """List all available providers"""
        providers = AI_MANAGER.list_providers()
        self.log("📋 AI Providers:")
        for name, display_name, available, selected in providers:
            status = "✅" if available else "❌"
            sel_marker = " ← SELECTED" if selected else ""
            self.log(f"  {status} {name}: {display_name}{sel_marker}")
    
    def update_provider_label(self):
        """Update the provider status label"""
        provider = AI_MANAGER.get_current()
        if provider:
            self.provider_label.config(text=f"Current: {provider.get_name()}", fg="#00ff00")
        else:
            self.provider_label.config(text="Current: None available", fg="#ff0000")
    
    def stop_agent(self):
        global AGENT_RUNNING
        AGENT_RUNNING = False
        self.log("🛑 Stopping agent...")
    
    def scan_apps(self):
        self.log("📱 Scanning installed apps...")
        threading.Thread(target=self._do_scan_apps, daemon=True).start()
    
    def _do_scan_apps(self):
        apps = PS_MANAGER.scan_installed_apps()
        self.log(f"✅ Found {len(apps)} apps")
        for name in list(apps.keys())[:5]:
            self.log(f"  • {name}")
        if len(apps) > 5:
            self.log(f"  ... and {len(apps) - 5} more")
    
    def show_services(self):
        self.log("🔧 Listing services...")
        threading.Thread(target=self._do_show_services, daemon=True).start()
    
    def _do_show_services(self):
        services = PS_MANAGER.list_services()[:10]
        for svc in services:
            self.log(f"  • {svc.get('DisplayName', 'Unknown')}: {svc.get('Status', '?')}")
    
    def show_tasks(self):
        self.log("📅 Listing scheduled tasks...")
        threading.Thread(target=self._do_show_tasks, daemon=True).start()
    
    def _do_show_tasks(self):
        tasks = PS_MANAGER.list_scheduled_tasks()[:10]
        for task in tasks:
            self.log(f"  • {task.get('TaskName', 'Unknown')}: {task.get('State', '?')}")
    
    def show_windows(self):
        self.log("🪟 Listing windows...")
        threading.Thread(target=self._do_show_windows, daemon=True).start()
    
    def _do_show_windows(self):
        windows = PS_MANAGER.list_windows()[:10]
        for win in windows:
            title = win.get('MainWindowTitle', '')
            if title:
                self.log(f"  • {win.get('ProcessName', '?')}: {title[:40]}")
    
    def update_status(self, message):
        self.status_text.set(message[:30])
        self.log(message)
    
    def log(self, message):
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log_text.insert(tk.END, f"[{timestamp}] {message}\n")
        self.log_text.see(tk.END)
    
    def show_window(self):
        self.root.deiconify()
        self.root.lift()
    
    def hide_window(self):
        self.root.withdraw()
    
    def exit_app(self):
        global AGENT_RUNNING
        AGENT_RUNNING = False
        if hasattr(self, 'tray_icon'):
            self.tray_icon.stop()
        self.root.quit()
        sys.exit(0)
    
    def run(self):
        self.root.mainloop()

# ───────────────────────────────────────────────────────────────────────────────
# MAIN ENTRY
# ───────────────────────────────────────────────────────────────────────────────

def main():
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-"):
        goal = sys.argv[1]
        run_agent_with_plan(goal, status_cb=print)
        return
    
    app = ScreenAITray()
    app.run()

if __name__ == "__main__":
    main()
