import json
import os
import threading
import tkinter as tk
from datetime import datetime
from enum import Enum
from tkinter import ttk

import speech_recognition as sr

try:
    import tiktoken
except ImportError:
    tiktoken = None

from core.memory_manager import MemoryManager
from core.assistant_memory import AssistantMemory
from core.wake_word_detector import WakeWordDetector
from core.router import decide_route
from core.voice_output import VoiceOutput
from agents.task_agent import TaskAgent
from agents.chat_agent import ChatAgent
from agents.file_agent import FileAgent


class AppState(Enum):
    IDLE = "idle"
    LISTENING = "listening"
    TRANSCRIBING = "transcribing"
    THINKING = "thinking"
    SPEAKING = "speaking"


class AIAssistantApp:
    CONFIG_PATH = "ai_assistant_ui_config.json"

    def __init__(self, root):
        print("AIAssistantApp.__init__ - start")

        self.root = root
        self.root.title("AI Asistent")
        self.root.geometry("1180x860")
        self.root.minsize(900, 680)

        self.colors = {
            "bg": "#0f1115",
            "panel": "#161a22",
            "panel_2": "#1d2330",
            "input_bg": "#11161d",
            "text": "#e6edf3",
            "muted": "#97a3b6",
            "user": "#8ecdf8",
            "assistant": "#a7e3b5",
            "router": "#f4d35e",
            "error": "#ff8a8a",
            "button": "#27313d",
            "button_hover": "#344150",
            "border": "#28303a",
            "dot_idle": "#72d572",
            "dot_listening": "#ffb347",
            "dot_transcribing": "#ffd166",
            "dot_thinking": "#7ab6ff",
            "dot_speaking": "#c792ea"
        }

        self.root.configure(bg=self.colors["bg"])

        self.config_data = self.load_config()

        self.memory_manager = MemoryManager(max_messages=12)
        self.memory = self.memory_manager.load()
        self.assistant_memory = AssistantMemory()
        self.wake_detector = WakeWordDetector()

        self.task_agent = TaskAgent()
        self.chat_agent = ChatAgent()
        self.file_agent = FileAgent()

        self.auto_speak = tk.BooleanVar(value=self.config_data.get("auto_speak", True))
        self.hands_free_mode = tk.BooleanVar(value=self.config_data.get("hands_free_mode", False))
        self.debug_visible = tk.BooleanVar(value=self.config_data.get("debug_visible", True))
        self.voice_choice = tk.StringVar(value=self.config_data.get("voice_choice", "cs-CZ-VlastaNeural"))

        self.stt_timeout = tk.DoubleVar(value=float(self.config_data.get("stt_timeout", 10.0)))
        self.stt_phrase_time_limit = tk.DoubleVar(value=float(self.config_data.get("stt_phrase_time_limit", 15.0)))
        self.stt_pause_threshold = tk.DoubleVar(value=float(self.config_data.get("stt_pause_threshold", 0.8)))
        self.hands_free_delay_ms = tk.IntVar(value=int(self.config_data.get("hands_free_delay_ms", 1500)))

        self.voice = VoiceOutput(voice=self.voice_choice.get())

        self.last_response = ""
        self.state = AppState.IDLE
        self.listen_cancel_requested = False
        self.awaiting_followup_after_wake = False
        self.voice_watchdog_after_id = None
        self.hands_free_after_id = None
        self.is_closing = False

        self.chat_pane = None
        self.debug_pane = None
        self.chat_area = None
        self.debug_area = None
        self.status_label = None
        self.state_dot = None
        self.mode_badges_label = None
        self.entry = None
        self.voice_combo = None
        self.send_button = None
        self.stop_voice_button = None
        self.replay_voice_button = None
        self.mic_button = None
        self.stop_listen_button = None

        self._config_save_after_id = None
        self._suspend_config_save = True

        self.setup_styles()
        self.build_ui()
        self.apply_saved_geometry()

        self.write_system("AI Asistent spuštěn.")
        self.entry.focus_set()

        self.list_microphones()
        self.write_system("Používám výchozí mikrofon Windows.")

        if tiktoken is None:
            self.write_error("Knihovna tiktoken není nainstalovaná. Tokeny budu jen hrubě odhadovat podle znaků.")
        else:
            self.write_system("Token debug aktivní: používám tiktoken pro odhad tokenů.")

        self.attach_variable_traces()

        self.set_state(AppState.IDLE)
        self.refresh_mode_badges()
        self.refresh_debug_visibility()

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.bind("<Control-Return>", self.on_ctrl_enter_force_listen)

        self._suspend_config_save = False
        self.queue_save_config()

        print("AIAssistantApp.__init__ - done")

    # ----------------------------
    # Config
    # ----------------------------

    def load_config(self):
        default = {
            "geometry": "1180x860",
            "auto_speak": True,
            "hands_free_mode": False,
            "debug_visible": True,
            "voice_choice": "cs-CZ-VlastaNeural",
            "stt_timeout": 10.0,
            "stt_phrase_time_limit": 15.0,
            "stt_pause_threshold": 0.8,
            "hands_free_delay_ms": 1500
        }

        if not os.path.exists(self.CONFIG_PATH):
            return default

        try:
            with open(self.CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            default.update(data)
        except Exception as e:
            print(f"Config load failed: {e}")

        return default

    def get_current_geometry(self):
        try:
            self.root.update_idletasks()
            return self.root.geometry()
        except Exception:
            return self.config_data.get("geometry", "1180x860")

    def save_config(self):
        if self._suspend_config_save:
            return

        try:
            data = {
                "geometry": self.get_current_geometry(),
                "auto_speak": bool(self.auto_speak.get()),
                "hands_free_mode": bool(self.hands_free_mode.get()),
                "debug_visible": bool(self.debug_visible.get()),
                "voice_choice": self.voice_choice.get(),
                "stt_timeout": float(self.stt_timeout.get()),
                "stt_phrase_time_limit": float(self.stt_phrase_time_limit.get()),
                "stt_pause_threshold": float(self.stt_pause_threshold.get()),
                "hands_free_delay_ms": int(self.hands_free_delay_ms.get())
            }
            with open(self.CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"Config save failed: {e}")

    def queue_save_config(self):
        if self._suspend_config_save:
            return

        if self._config_save_after_id is not None:
            try:
                self.root.after_cancel(self._config_save_after_id)
            except Exception:
                pass

        self._config_save_after_id = self.root.after(350, self._flush_save_config)

    def _flush_save_config(self):
        self._config_save_after_id = None
        self.save_config()

    def apply_saved_geometry(self):
        geometry = self.config_data.get("geometry", "1180x860")
        try:
            self.root.geometry(geometry)
        except Exception:
            self.center_window()

    def center_window(self):
        self.root.update_idletasks()

        width = 1180
        height = 860

        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()

        x = max((screen_width // 2) - (width // 2), 0)
        y = max((screen_height // 2) - (height // 2), 0)

        self.root.geometry(f"{width}x{height}+{x}+{y}")

    def attach_variable_traces(self):
        self.auto_speak.trace_add("write", self._on_setting_changed)
        self.hands_free_mode.trace_add("write", self._on_setting_changed)
        self.debug_visible.trace_add("write", self._on_setting_changed)
        self.voice_choice.trace_add("write", self._on_setting_changed)
        self.stt_timeout.trace_add("write", self._on_setting_changed)
        self.stt_phrase_time_limit.trace_add("write", self._on_setting_changed)
        self.stt_pause_threshold.trace_add("write", self._on_setting_changed)
        self.hands_free_delay_ms.trace_add("write", self._on_setting_changed)
        self.root.bind("<Configure>", self.on_root_configure)

    def _on_setting_changed(self, *args):
        self.refresh_mode_badges()
        self.queue_save_config()

    def on_root_configure(self, event):
        if event.widget == self.root:
            self.queue_save_config()

    # ----------------------------
    # Token helpers
    # ----------------------------

    def _get_token_encoder(self, model_name: str = "gpt-5.4-mini"):
        if tiktoken is None:
            return None

        try:
            return tiktoken.encoding_for_model(model_name)
        except Exception:
            try:
                return tiktoken.get_encoding("cl100k_base")
            except Exception:
                return None

    def estimate_text_tokens(self, text: str, model_name: str = "gpt-5.4-mini") -> int:
        if not text:
            return 0

        encoder = self._get_token_encoder(model_name)
        if encoder is not None:
            try:
                return len(encoder.encode(text))
            except Exception:
                pass

        return max(1, len(text) // 4)

    def estimate_messages_tokens(self, messages, model_name: str = "gpt-5.4-mini") -> int:
        total = 0

        if not messages:
            return total

        for msg in messages:
            role = str(msg.get("role", ""))
            content = str(msg.get("content", ""))

            total += 4
            total += self.estimate_text_tokens(role, model_name)
            total += self.estimate_text_tokens(content, model_name)

        total += 2
        return total

    def log_token_snapshot(self, user_input: str, enriched_memory, result: str = None, model_name: str = "gpt-5.4-mini"):
        try:
            user_tokens = self.estimate_text_tokens(user_input, model_name)
            context_tokens = self.estimate_messages_tokens(enriched_memory, model_name)
            memory_items = len(enriched_memory)

            self.write_system(
                f"Token odhad před voláním modelu | model={model_name} | "
                f"user_input≈{user_tokens} | context≈{context_tokens} | messages={memory_items}"
            )

            total_estimated_input = context_tokens + user_tokens
            self.write_system(f"Token odhad INPUT celkem ≈ {total_estimated_input}")

            serialized_context_len = len(json.dumps(enriched_memory, ensure_ascii=False))
            self.write_system(f"Velikost serializovaného kontextu: {serialized_context_len} znaků")

            if result is not None:
                output_tokens = self.estimate_text_tokens(result, model_name)
                self.write_system(f"Token odhad OUTPUT ≈ {output_tokens}")
                self.write_system(f"Token odhad CELKEM request+response ≈ {total_estimated_input + output_tokens}")
        except Exception as e:
            self.write_error(f"Token debug selhal: {e}")

    # ----------------------------
    # UI setup
    # ----------------------------

    def setup_styles(self):
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass

        style.configure(
            "Dark.TCombobox",
            fieldbackground=self.colors["input_bg"],
            background=self.colors["input_bg"],
            foreground=self.colors["text"],
            arrowcolor=self.colors["text"]
        )

    def build_ui(self):
        main_frame = tk.Frame(self.root, bg=self.colors["bg"])
        main_frame.pack(fill="both", expand=True, padx=14, pady=14)

        main_frame.grid_rowconfigure(1, weight=1)
        main_frame.grid_columnconfigure(0, weight=1)

        header = tk.Frame(
            main_frame,
            bg=self.colors["panel"],
            highlightbackground=self.colors["border"],
            highlightthickness=1
        )
        header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        header.grid_columnconfigure(0, weight=1)
        header.grid_columnconfigure(1, weight=0)

        left_header = tk.Frame(header, bg=self.colors["panel"])
        left_header.grid(row=0, column=0, sticky="w", padx=16, pady=12)

        title = tk.Label(
            left_header,
            text="🧠 AI Asistent",
            bg=self.colors["panel"],
            fg=self.colors["text"],
            font=("Segoe UI", 18, "bold")
        )
        title.pack(anchor="w")

        self.mode_badges_label = tk.Label(
            left_header,
            text="",
            bg=self.colors["panel"],
            fg=self.colors["muted"],
            font=("Segoe UI", 9)
        )
        self.mode_badges_label.pack(anchor="w", pady=(4, 0))

        right_header = tk.Frame(header, bg=self.colors["panel"])
        right_header.grid(row=0, column=1, sticky="e", padx=16, pady=12)

        self.state_dot = tk.Label(
            right_header,
            text="●",
            bg=self.colors["panel"],
            fg=self.colors["dot_idle"],
            font=("Segoe UI", 16, "bold")
        )
        self.state_dot.pack(side="left", padx=(0, 8))

        self.status_label = tk.Label(
            right_header,
            text="Připraven",
            bg=self.colors["panel"],
            fg=self.colors["muted"],
            font=("Segoe UI", 11)
        )
        self.status_label.pack(side="left")

        content_frame = tk.Frame(main_frame, bg=self.colors["bg"])
        content_frame.grid(row=1, column=0, sticky="nsew", pady=(0, 10))
        content_frame.grid_rowconfigure(0, weight=1)
        content_frame.grid_columnconfigure(0, weight=3)
        content_frame.grid_columnconfigure(1, weight=2)

        self.chat_pane = tk.Frame(
            content_frame,
            bg=self.colors["panel"],
            highlightbackground=self.colors["border"],
            highlightthickness=1
        )
        self.chat_pane.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.chat_pane.grid_rowconfigure(1, weight=1)
        self.chat_pane.grid_columnconfigure(0, weight=1)

        chat_title = tk.Label(
            self.chat_pane,
            text="Konverzace",
            bg=self.colors["panel"],
            fg=self.colors["text"],
            font=("Segoe UI", 11, "bold"),
            padx=12,
            pady=10
        )
        chat_title.grid(row=0, column=0, sticky="w")

        self.chat_area = tk.Text(
            self.chat_pane,
            wrap="word",
            bg=self.colors["panel"],
            fg=self.colors["text"],
            insertbackground=self.colors["text"],
            selectbackground="#3a3f44",
            relief="flat",
            borderwidth=0,
            font=("Segoe UI", 11),
            padx=14,
            pady=14,
            state="disabled"
        )
        self.chat_area.grid(row=1, column=0, sticky="nsew")

        chat_scrollbar = tk.Scrollbar(self.chat_pane, command=self.chat_area.yview)
        chat_scrollbar.grid(row=1, column=1, sticky="ns")
        self.chat_area.config(yscrollcommand=chat_scrollbar.set)

        self.chat_area.tag_config("user", foreground=self.colors["user"], spacing1=4, spacing3=6)
        self.chat_area.tag_config("assistant", foreground=self.colors["assistant"], spacing1=4, spacing3=8)

        self.debug_pane = tk.Frame(
            content_frame,
            bg=self.colors["panel"],
            highlightbackground=self.colors["border"],
            highlightthickness=1
        )
        self.debug_pane.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        self.debug_pane.grid_rowconfigure(1, weight=1)
        self.debug_pane.grid_columnconfigure(0, weight=1)

        debug_header = tk.Frame(self.debug_pane, bg=self.colors["panel"])
        debug_header.grid(row=0, column=0, sticky="ew")
        debug_header.grid_columnconfigure(0, weight=1)

        debug_title = tk.Label(
            debug_header,
            text="Debug log",
            bg=self.colors["panel"],
            fg=self.colors["text"],
            font=("Segoe UI", 11, "bold"),
            padx=12,
            pady=10
        )
        debug_title.grid(row=0, column=0, sticky="w")

        clear_debug_btn = tk.Button(
            debug_header,
            text="Vyčistit log",
            command=self.clear_debug_log,
            bg=self.colors["button"],
            fg=self.colors["text"],
            activebackground=self.colors["button_hover"],
            activeforeground=self.colors["text"],
            relief="flat",
            bd=0,
            padx=10,
            pady=6,
            font=("Segoe UI", 9),
            cursor="hand2"
        )
        clear_debug_btn.grid(row=0, column=1, sticky="e", padx=12)

        self.debug_area = tk.Text(
            self.debug_pane,
            wrap="word",
            bg=self.colors["panel"],
            fg=self.colors["text"],
            insertbackground=self.colors["text"],
            selectbackground="#3a3f44",
            relief="flat",
            borderwidth=0,
            font=("Consolas", 10),
            padx=12,
            pady=12,
            state="disabled"
        )
        self.debug_area.grid(row=1, column=0, sticky="nsew")

        debug_scrollbar = tk.Scrollbar(self.debug_pane, command=self.debug_area.yview)
        debug_scrollbar.grid(row=1, column=1, sticky="ns")
        self.debug_area.config(yscrollcommand=debug_scrollbar.set)

        self.debug_area.tag_config("system", foreground=self.colors["muted"])
        self.debug_area.tag_config("router", foreground=self.colors["router"])
        self.debug_area.tag_config("error", foreground=self.colors["error"])

        input_container = tk.Frame(
            main_frame,
            bg=self.colors["panel"],
            highlightbackground=self.colors["border"],
            highlightthickness=1
        )
        input_container.grid(row=2, column=0, sticky="ew")
        input_container.grid_columnconfigure(0, weight=1)

        input_label = tk.Label(
            input_container,
            text="Zpráva",
            bg=self.colors["panel"],
            fg=self.colors["muted"],
            font=("Segoe UI", 10),
            padx=12
        )
        input_label.grid(row=0, column=0, sticky="w", pady=(10, 0))

        self.entry = tk.Text(
            input_container,
            height=4,
            bg=self.colors["input_bg"],
            fg=self.colors["text"],
            insertbackground=self.colors["text"],
            selectbackground="#3a3f44",
            relief="flat",
            borderwidth=0,
            font=("Segoe UI", 11),
            wrap="word"
        )
        self.entry.grid(row=1, column=0, sticky="ew", padx=12, pady=(8, 10), ipady=8)

        self.entry.bind("<Return>", self.on_enter_pressed)
        self.entry.bind("<Shift-Return>", self.on_shift_enter_pressed)

        toolbar = tk.Frame(
            input_container,
            bg=self.colors["panel_2"],
            highlightbackground=self.colors["border"],
            highlightthickness=1
        )
        toolbar.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 12))
        toolbar.grid_columnconfigure(0, weight=1)
        toolbar.grid_columnconfigure(1, weight=0)

        left = tk.Frame(toolbar, bg=self.colors["panel_2"])
        left.grid(row=0, column=0, sticky="w", padx=12, pady=10)

        hint = tk.Label(
            left,
            text="Enter = odeslat • Shift+Enter = nový řádek • Ctrl+Enter = přerušit hlas a poslouchat",
            bg=self.colors["panel_2"],
            fg=self.colors["muted"],
            font=("Segoe UI", 9)
        )
        hint.pack(anchor="w")

        toggles_row = tk.Frame(left, bg=self.colors["panel_2"])
        toggles_row.pack(anchor="w", pady=(6, 0))

        voice_toggle = tk.Checkbutton(
            toggles_row,
            text="🔊 Automaticky číst odpovědi",
            variable=self.auto_speak,
            bg=self.colors["panel_2"],
            fg=self.colors["text"],
            activebackground=self.colors["panel_2"],
            activeforeground=self.colors["text"],
            selectcolor=self.colors["panel"],
            font=("Segoe UI", 10),
            relief="flat",
            highlightthickness=0,
            bd=0,
            command=self.on_auto_speak_toggled
        )
        voice_toggle.pack(side="left", padx=(0, 10))

        hands_free_toggle = tk.Checkbutton(
            toggles_row,
            text="🤖 Hands-free",
            variable=self.hands_free_mode,
            command=self.on_hands_free_toggled,
            bg=self.colors["panel_2"],
            fg=self.colors["text"],
            activebackground=self.colors["panel_2"],
            activeforeground=self.colors["text"],
            selectcolor=self.colors["panel"],
            font=("Segoe UI", 10),
            relief="flat",
            highlightthickness=0,
            bd=0
        )
        hands_free_toggle.pack(side="left", padx=(0, 10))

        debug_toggle = tk.Checkbutton(
            toggles_row,
            text="🪵 Zobrazit debug log",
            variable=self.debug_visible,
            command=self.on_debug_visibility_toggled,
            bg=self.colors["panel_2"],
            fg=self.colors["text"],
            activebackground=self.colors["panel_2"],
            activeforeground=self.colors["text"],
            selectcolor=self.colors["panel"],
            font=("Segoe UI", 10),
            relief="flat",
            highlightthickness=0,
            bd=0
        )
        debug_toggle.pack(side="left")

        settings_row = tk.Frame(left, bg=self.colors["panel_2"])
        settings_row.pack(anchor="w", pady=(10, 0))

        voice_label = tk.Label(
            settings_row,
            text="Hlas:",
            bg=self.colors["panel_2"],
            fg=self.colors["muted"],
            font=("Segoe UI", 10)
        )
        voice_label.pack(side="left", padx=(0, 6))

        self.voice_combo = ttk.Combobox(
            settings_row,
            textvariable=self.voice_choice,
            width=22,
            state="readonly",
            values=[
                "cs-CZ-VlastaNeural",
                "cs-CZ-AntoninNeural",
                "en-US-JennyNeural",
                "en-US-GuyNeural"
            ],
            style="Dark.TCombobox"
        )
        self.voice_combo.pack(side="left", padx=(0, 16))
        self.voice_combo.bind("<<ComboboxSelected>>", self.on_voice_changed)

        timeout_label = tk.Label(
            settings_row,
            text="STT timeout:",
            bg=self.colors["panel_2"],
            fg=self.colors["muted"],
            font=("Segoe UI", 10)
        )
        timeout_label.pack(side="left", padx=(0, 6))

        timeout_spin = tk.Spinbox(
            settings_row,
            from_=3,
            to=60,
            increment=1,
            textvariable=self.stt_timeout,
            width=5,
            bg=self.colors["input_bg"],
            fg=self.colors["text"],
            insertbackground=self.colors["text"],
            buttonbackground=self.colors["button"],
            relief="flat"
        )
        timeout_spin.pack(side="left", padx=(0, 12))

        phrase_label = tk.Label(
            settings_row,
            text="Phrase limit:",
            bg=self.colors["panel_2"],
            fg=self.colors["muted"],
            font=("Segoe UI", 10)
        )
        phrase_label.pack(side="left", padx=(0, 6))

        phrase_spin = tk.Spinbox(
            settings_row,
            from_=3,
            to=120,
            increment=1,
            textvariable=self.stt_phrase_time_limit,
            width=5,
            bg=self.colors["input_bg"],
            fg=self.colors["text"],
            insertbackground=self.colors["text"],
            buttonbackground=self.colors["button"],
            relief="flat"
        )
        phrase_spin.pack(side="left", padx=(0, 12))

        pause_label = tk.Label(
            settings_row,
            text="Pause threshold:",
            bg=self.colors["panel_2"],
            fg=self.colors["muted"],
            font=("Segoe UI", 10)
        )
        pause_label.pack(side="left", padx=(0, 6))

        pause_spin = tk.Spinbox(
            settings_row,
            from_=0.2,
            to=2.0,
            increment=0.1,
            textvariable=self.stt_pause_threshold,
            width=5,
            bg=self.colors["input_bg"],
            fg=self.colors["text"],
            insertbackground=self.colors["text"],
            buttonbackground=self.colors["button"],
            relief="flat"
        )
        pause_spin.pack(side="left", padx=(0, 12))

        hf_delay_label = tk.Label(
            settings_row,
            text="HF delay ms:",
            bg=self.colors["panel_2"],
            fg=self.colors["muted"],
            font=("Segoe UI", 10)
        )
        hf_delay_label.pack(side="left", padx=(0, 6))

        hf_delay_spin = tk.Spinbox(
            settings_row,
            from_=300,
            to=8000,
            increment=100,
            textvariable=self.hands_free_delay_ms,
            width=6,
            bg=self.colors["input_bg"],
            fg=self.colors["text"],
            insertbackground=self.colors["text"],
            buttonbackground=self.colors["button"],
            relief="flat"
        )
        hf_delay_spin.pack(side="left")

        right = tk.Frame(toolbar, bg=self.colors["panel_2"])
        right.grid(row=0, column=1, sticky="e", padx=12, pady=10)

        self.send_button = tk.Button(
            right,
            text="Odeslat",
            command=self.send_message,
            bg=self.colors["button"],
            fg=self.colors["text"],
            activebackground=self.colors["button_hover"],
            activeforeground=self.colors["text"],
            relief="flat",
            bd=0,
            padx=14,
            pady=8,
            font=("Segoe UI", 10, "bold"),
            cursor="hand2"
        )
        self.send_button.grid(row=0, column=0, padx=4, pady=4)

        self.stop_voice_button = tk.Button(
            right,
            text="Zastavit hlas",
            command=self.stop_voice,
            bg=self.colors["button"],
            fg=self.colors["text"],
            activebackground=self.colors["button_hover"],
            activeforeground=self.colors["text"],
            relief="flat",
            bd=0,
            padx=14,
            pady=8,
            font=("Segoe UI", 10),
            cursor="hand2"
        )
        self.stop_voice_button.grid(row=0, column=1, padx=4, pady=4)

        self.replay_voice_button = tk.Button(
            right,
            text="Přehrát znovu",
            command=self.replay_last_response,
            bg=self.colors["button"],
            fg=self.colors["text"],
            activebackground=self.colors["button_hover"],
            activeforeground=self.colors["text"],
            relief="flat",
            bd=0,
            padx=14,
            pady=8,
            font=("Segoe UI", 10),
            cursor="hand2"
        )
        self.replay_voice_button.grid(row=0, column=2, padx=4, pady=4)

        self.mic_button = tk.Button(
            right,
            text="🎤 Mluvit",
            command=self.on_mic_button_pressed,
            bg=self.colors["button"],
            fg=self.colors["text"],
            activebackground=self.colors["button_hover"],
            activeforeground=self.colors["text"],
            relief="flat",
            bd=0,
            padx=14,
            pady=8,
            font=("Segoe UI", 10),
            cursor="hand2"
        )
        self.mic_button.grid(row=0, column=3, padx=4, pady=4)

        self.stop_listen_button = tk.Button(
            right,
            text="■ Stop poslech",
            command=self.stop_listening,
            bg=self.colors["button"],
            fg=self.colors["text"],
            activebackground=self.colors["button_hover"],
            activeforeground=self.colors["text"],
            relief="flat",
            bd=0,
            padx=14,
            pady=8,
            font=("Segoe UI", 10),
            cursor="hand2"
        )
        self.stop_listen_button.grid(row=0, column=4, padx=4, pady=4)

    # ----------------------------
    # UI helpers
    # ----------------------------

    def timestamp(self):
        return datetime.now().strftime("%H:%M:%S")

    def append_text(self, widget, text, tag=None):
        widget.configure(state="normal")
        if tag:
            widget.insert("end", text + "\n", tag)
        else:
            widget.insert("end", text + "\n")
        widget.configure(state="disabled")
        widget.see("end")

    def append_chat(self, text, tag=None):
        self.append_text(self.chat_area, text, tag)

    def append_debug(self, text, tag=None):
        self.append_text(self.debug_area, text, tag)

    def write_system(self, text):
        self.append_debug(f"[{self.timestamp()}] {text}", "system")

    def write_user(self, text):
        self.append_chat(f"[{self.timestamp()}] Ty: {text}", "user")

    def write_assistant(self, text):
        self.append_chat(f"[{self.timestamp()}] AI: {text}", "assistant")

    def write_router(self, text):
        self.append_debug(f"[{self.timestamp()}] {text}", "router")

    def write_error(self, text):
        self.append_debug(f"[{self.timestamp()}] CHYBA: {text}", "error")

    def clear_debug_log(self):
        self.debug_area.configure(state="normal")
        self.debug_area.delete("1.0", "end")
        self.debug_area.configure(state="disabled")
        self.write_system("Debug log vyčištěn.")

    def refresh_debug_visibility(self):
        if self.debug_visible.get():
            self.debug_pane.grid()
        else:
            self.debug_pane.grid_remove()

    def refresh_mode_badges(self):
        badges = [
            f"Auto Voice: {'ON' if self.auto_speak.get() else 'OFF'}",
            f"Hands-free: {'ON' if self.hands_free_mode.get() else 'OFF'}",
            f"Debug: {'ON' if self.debug_visible.get() else 'OFF'}",
            f"HF delay: {self.safe_int(self.hands_free_delay_ms, 1500)} ms"
        ]
        self.mode_badges_label.config(text=" • ".join(badges))

    def state_to_dot_color(self, state: AppState):
        return {
            AppState.IDLE: self.colors["dot_idle"],
            AppState.LISTENING: self.colors["dot_listening"],
            AppState.TRANSCRIBING: self.colors["dot_transcribing"],
            AppState.THINKING: self.colors["dot_thinking"],
            AppState.SPEAKING: self.colors["dot_speaking"]
        }.get(state, self.colors["dot_idle"])

    def set_status(self, text):
        suffix = ""
        if self.hands_free_mode.get():
            suffix += " • Hands-free"
        if self.auto_speak.get():
            suffix += " • Auto Voice"
        self.status_label.config(text=text + suffix)

    def set_state(self, new_state: AppState):
        self.state = new_state

        status_map = {
            AppState.IDLE: "Připraven",
            AppState.LISTENING: "Naslouchám...",
            AppState.TRANSCRIBING: "Rozpoznávám řeč...",
            AppState.THINKING: "AI přemýšlí...",
            AppState.SPEAKING: "Přehrávám hlas..."
        }

        self.state_dot.config(fg=self.state_to_dot_color(new_state))
        self.set_status(status_map.get(new_state, "Připraven"))
        self.update_controls()

    def update_controls(self):
        is_idle = self.state == AppState.IDLE
        is_listening = self.state == AppState.LISTENING
        is_speaking = self.state == AppState.SPEAKING

        self.entry.config(state="normal" if is_idle else "disabled")
        self.send_button.config(state="normal" if is_idle else "disabled")
        self.replay_voice_button.config(
            state="normal" if is_idle and self.last_response.strip() else "disabled"
        )
        self.stop_voice_button.config(state="normal" if is_speaking else "disabled")
        self.stop_listen_button.config(state="normal" if is_listening else "disabled")
        self.voice_combo.config(state="readonly" if is_idle else "disabled")

        if is_speaking:
            self.mic_button.config(
                state="normal",
                text="🎤 Přerušit a mluvit"
            )
        elif is_idle:
            self.mic_button.config(
                state="normal",
                text="🎤 Mluvit"
            )
        else:
            self.mic_button.config(
                state="disabled",
                text="🎤 Mluvit"
            )

        if is_idle:
            self.entry.focus_set()

    # ----------------------------
    # Safe getters
    # ----------------------------

    def safe_float(self, var, default):
        try:
            return float(var.get())
        except Exception:
            return float(default)

    def safe_int(self, var, default):
        try:
            return int(float(var.get()))
        except Exception:
            return int(default)

    # ----------------------------
    # Memory helpers
    # ----------------------------

    def build_model_memory(self):
        base_messages = [
            {
                "role": "system",
                "content": "Jsi osobní AI asistent. Odpovídej přirozeně, stručně a užitečně."
            }
        ]

        profile_and_session = self.assistant_memory.build_context_messages()
        recent_messages = self.memory_manager.get_recent_messages(limit=6)

        return base_messages + profile_and_session + recent_messages

    def update_memory_from_user_input(self, user_input: str):
        text = user_input.strip()
        lowered = text.lower()

        if "jmenuji se " in lowered:
            try:
                name = text.split("jmenuji se ", 1)[1].strip()
                if name:
                    self.assistant_memory.set_profile_name(name)
                    self.write_system(f"Paměť: uloženo jméno uživatele: {name}")
            except Exception:
                pass

        if "preferuji " in lowered:
            try:
                value = text.split("preferuji ", 1)[1].strip()
                if value:
                    self.assistant_memory.set_preference("communication_style", value)
                    self.write_system("Paměť: uložena preference komunikace.")
            except Exception:
                pass

        self.assistant_memory.set_last_user_goal(text[:300])

        if len(text) <= 120:
            self.assistant_memory.set_current_topic(text)

    def is_filler_text(self, text: str) -> bool:
        normalized = text.strip().lower()
        fillers = {
            "",
            "halo",
            "haló",
            "ahoj",
            "ehm",
            "hmm",
            "no",
            "tak",
            "prosím",
            "prosim"
        }
        return normalized in fillers

    # ----------------------------
    # Watchdog / hands-free
    # ----------------------------

    def _start_voice_watchdog(self, text):
        self._cancel_voice_watchdog()

        estimated_ms = max(20000, min(180000, len(text) * 160))

        self.voice_watchdog_after_id = self.root.after(
            estimated_ms,
            self._voice_watchdog_timeout
        )

    def _cancel_voice_watchdog(self):
        if self.voice_watchdog_after_id is not None:
            try:
                self.root.after_cancel(self.voice_watchdog_after_id)
            except Exception:
                pass
            self.voice_watchdog_after_id = None

    def _voice_watchdog_timeout(self):
        self.voice_watchdog_after_id = None
        self.write_system("Watchdog: hlasový výstup pravděpodobně překročil limit. Přepínám do klidového stavu.")
        self.voice.stop()
        self.set_state(AppState.IDLE)

    def _cancel_hands_free_resume(self):
        if self.hands_free_after_id is not None:
            try:
                self.root.after_cancel(self.hands_free_after_id)
            except Exception:
                pass
            self.hands_free_after_id = None

    def _schedule_hands_free_resume(self, reason="", delay_ms=None):
        if self.is_closing:
            return
        if not self.hands_free_mode.get():
            return
        if self.state != AppState.IDLE:
            return

        actual_delay = self.safe_int(self.hands_free_delay_ms, 1500) if delay_ms is None else delay_ms
        actual_delay = max(300, actual_delay)

        self._cancel_hands_free_resume()

        def _resume():
            self.hands_free_after_id = None
            if self.is_closing:
                return
            if not self.hands_free_mode.get():
                return
            if self.state != AppState.IDLE:
                return

            if reason:
                self.write_system(f"Hands-free: znovu zapínám poslech ({reason}).")
            else:
                self.write_system("Hands-free: znovu zapínám poslech.")

            self.start_listening()

        self.hands_free_after_id = self.root.after(actual_delay, _resume)

    # ----------------------------
    # Events
    # ----------------------------

    def on_enter_pressed(self, event):
        if event.state & 0x1:
            return None
        self.send_message()
        return "break"

    def on_shift_enter_pressed(self, event):
        return None

    def on_ctrl_enter_force_listen(self, event=None):
        if self.state == AppState.SPEAKING:
            self.interrupt_speaking_and_listen()
            return "break"
        return None

    def on_voice_changed(self, event=None):
        selected = self.voice_choice.get()
        try:
            self.voice.set_voice(selected)
        except Exception as e:
            self.write_error(f"Nepodařilo se změnit hlas: {e}")
            return

        self.write_system(f"Zvolen hlas: {selected}")
        self.queue_save_config()

    def on_auto_speak_toggled(self):
        state = "zapnuto" if self.auto_speak.get() else "vypnuto"
        self.write_system(f"Automatické čtení odpovědí: {state}")
        self.refresh_mode_badges()

    def on_hands_free_toggled(self):
        enabled = self.hands_free_mode.get()
        if enabled:
            self.write_system("Hands-free režim zapnut.")
            self.set_status("Připraven")
            self._cancel_hands_free_resume()
            self.awaiting_followup_after_wake = False

            if self.state == AppState.IDLE:
                self.start_listening()
        else:
            self.write_system("Hands-free režim vypnut.")
            self._cancel_hands_free_resume()
            self.awaiting_followup_after_wake = False
            self.set_status("Připraven")

        self.refresh_mode_badges()

    def on_debug_visibility_toggled(self):
        self.refresh_debug_visibility()
        self.refresh_mode_badges()
        state = "zobrazen" if self.debug_visible.get() else "skryt"
        self.write_system(f"Debug log je nyní {state}.")

    def on_mic_button_pressed(self):
        if self.state == AppState.SPEAKING:
            self.interrupt_speaking_and_listen()
        else:
            self.start_listening()

    # ----------------------------
    # Microphones / STT
    # ----------------------------

    def list_microphones(self):
        try:
            names = sr.Microphone.list_microphone_names()
            self.write_system("Dostupné mikrofony:")
            for i, name in enumerate(names):
                self.write_system(f"[{i}] {name}")
        except Exception as e:
            self.write_error(f"Výpis mikrofonů selhal: {e}")

    def interrupt_speaking_and_listen(self):
        self.write_system("Barge-in: přerušuju hlas a přecházím na poslech.")
        self._cancel_hands_free_resume()
        self._cancel_voice_watchdog()
        self.voice.stop()
        self.set_state(AppState.IDLE)
        self.start_listening()

    def start_listening(self):
        if self.state != AppState.IDLE:
            self.write_system("Aplikace je právě zaneprázdněná.")
            return

        self._cancel_hands_free_resume()
        self.voice.stop()
        self._cancel_voice_watchdog()
        self.listen_cancel_requested = False
        self.write_system("Naslouchám...")
        self.set_state(AppState.LISTENING)

        worker = threading.Thread(target=self._listen_worker, daemon=True)
        worker.start()

    def stop_listening(self):
        self._cancel_hands_free_resume()
        self.awaiting_followup_after_wake = False

        if self.state == AppState.LISTENING:
            self.listen_cancel_requested = True
            self.write_system("Požadavek na zastavení poslechu odeslán...")

    def _listen_worker(self):
        recognizer = sr.Recognizer()
        recognizer.dynamic_energy_threshold = True
        recognizer.pause_threshold = self.safe_float(self.stt_pause_threshold, 0.8)
        recognizer.non_speaking_duration = 0.5

        timeout_value = self.safe_float(self.stt_timeout, 10.0)
        phrase_limit_value = self.safe_float(self.stt_phrase_time_limit, 15.0)

        try:
            self.root.after(0, lambda: self.write_system("Používám výchozí mikrofon Windows."))

            with sr.Microphone() as source:
                if self.listen_cancel_requested:
                    self.root.after(0, self._finish_listening_cancelled)
                    return

                self.root.after(0, lambda: self.write_system("Kalibrace mikrofonu..."))
                recognizer.adjust_for_ambient_noise(source, duration=1.0)

                if self.listen_cancel_requested:
                    self.root.after(0, self._finish_listening_cancelled)
                    return

                energy = recognizer.energy_threshold
                self.root.after(0, lambda: self.write_system(f"Energy threshold: {energy:.2f}"))
                self.root.after(
                    0,
                    lambda: self.write_system(
                        f"STT parametry: timeout={timeout_value}, phrase_limit={phrase_limit_value}, pause_threshold={recognizer.pause_threshold}"
                    )
                )
                self.root.after(0, lambda: self.write_system("Mluv teď..."))

                audio = recognizer.listen(
                    source,
                    timeout=timeout_value,
                    phrase_time_limit=phrase_limit_value
                )

            if self.listen_cancel_requested:
                self.root.after(0, self._finish_listening_cancelled)
                return

            self.root.after(0, lambda: self.set_state(AppState.TRANSCRIBING))
            self.root.after(0, lambda: self.write_system("Rozpoznávám řeč..."))

            text = recognizer.recognize_google(audio, language="cs-CZ")
            self.root.after(0, lambda: self._on_voice_input(text))

        except sr.WaitTimeoutError:
            self.root.after(0, lambda: self.write_system("Mikrofon: nebyla zachycena žádná řeč."))
            self.root.after(0, lambda: self.set_state(AppState.IDLE))
            self.root.after(0, lambda: self._schedule_hands_free_resume("timeout mikrofonu"))
        except sr.UnknownValueError:
            self.root.after(0, lambda: self.write_error("Mikrofon: nerozuměl jsem tomu."))
            self.root.after(0, lambda: self.set_state(AppState.IDLE))
            self.root.after(0, lambda: self._schedule_hands_free_resume("nerozpoznaná řeč"))
        except sr.RequestError as e:
            self.root.after(0, lambda: self.write_error(f"STT služba není dostupná: {e}"))
            self.root.after(0, lambda: self.set_state(AppState.IDLE))
        except Exception as e:
            self.root.after(0, lambda: self.write_error(f"STT: {e}"))
            self.root.after(0, lambda: self.set_state(AppState.IDLE))

    def _finish_listening_cancelled(self):
        self.write_system("Poslech byl zastaven.")
        self.set_state(AppState.IDLE)

    def _on_voice_input(self, text):
        cleaned = text.strip()
        self.write_system(f"Rozpoznaný vstup: {cleaned}")

        if not cleaned:
            self.set_state(AppState.IDLE)
            self._schedule_hands_free_resume("prázdný vstup")
            return

        wake_detected = self.wake_detector.detect(cleaned)

        if self.hands_free_mode.get() and not wake_detected and not self.awaiting_followup_after_wake:
            self.write_system("Wake word nezachycen. Čekám dál na 'Slyšíme se?'.")
            self.set_state(AppState.IDLE)
            self._schedule_hands_free_resume("čekání na wake word")
            return

        if wake_detected:
            cleaned_after_wake = self.wake_detector.remove_wake_phrase(cleaned).strip()
        else:
            cleaned_after_wake = cleaned

        if self.is_filler_text(cleaned_after_wake):
            cleaned_after_wake = ""

        if not cleaned_after_wake and wake_detected:
            self.awaiting_followup_after_wake = True
            self.write_system("Wake word zachycen. Čekám na další příkaz.")
            self.set_state(AppState.IDLE)
            self._schedule_hands_free_resume("wake potvrzen", delay_ms=300)
            return

        if self.awaiting_followup_after_wake:
            self.write_system("Navazující příkaz po wake wordu přijat.")
            self.awaiting_followup_after_wake = False

        self.entry.config(state="normal")
        self.entry.delete("1.0", "end")
        self.entry.insert("1.0", cleaned_after_wake)

        self.write_user(cleaned_after_wake)
        self.entry.delete("1.0", "end")
        self.set_state(AppState.THINKING)

        worker = threading.Thread(
            target=self.process_message,
            args=(cleaned_after_wake,),
            daemon=True
        )
        worker.start()

    # ----------------------------
    # Voice output
    # ----------------------------

    def stop_voice(self):
        self._cancel_hands_free_resume()
        self._cancel_voice_watchdog()
        self.voice.stop()
        self.write_system("Hlasový výstup zastaven.")
        self.set_state(AppState.IDLE)

    def replay_last_response(self):
        if self.state != AppState.IDLE:
            self.write_system("Přehrání teď není možné.")
            return

        if not self.last_response.strip():
            self.write_system("Zatím není co přehrát.")
            return

        self._cancel_hands_free_resume()
        self.voice.stop()
        self._start_voice_watchdog(self.last_response)
        self.voice.speak_async(
            self.last_response,
            on_start=lambda: self.root.after(0, self._voice_started_replay),
            on_finish=lambda: self.root.after(0, self._voice_finished),
            on_error=lambda err: self.root.after(0, lambda: self._voice_error(err))
        )

    def _voice_started_auto(self):
        self.write_system("Přehrávám hlasovou odpověď...")
        self.set_state(AppState.SPEAKING)

    def _voice_started_replay(self):
        self.write_system("Přehrávám poslední odpověď znovu...")
        self.set_state(AppState.SPEAKING)

    def _voice_finished(self):
        self._cancel_voice_watchdog()
        self.write_system("Hlasová odpověď dohrála.")
        self.set_state(AppState.IDLE)
        self._schedule_hands_free_resume("odpověď dokončena")

    def _voice_error(self, err):
        self._cancel_voice_watchdog()
        self.write_error(f"Hlas: {err}")
        self.set_state(AppState.IDLE)
        self._schedule_hands_free_resume("chyba hlasu")

    # ----------------------------
    # Messaging
    # ----------------------------

    def send_message(self):
        if self.state != AppState.IDLE:
            self.write_system("Aplikace je právě zaneprázdněná.")
            return

        self._cancel_hands_free_resume()

        user_input = self.entry.get("1.0", "end-1c").strip()
        if not user_input:
            return

        self.entry.delete("1.0", "end")
        self.write_user(user_input)

        self.set_state(AppState.THINKING)

        worker = threading.Thread(
            target=self.process_message,
            args=(user_input,),
            daemon=True
        )
        worker.start()

    def process_message(self, user_input: str):
        try:
            decision = decide_route(user_input)
            self.root.after(0, lambda: self.write_router(f"Router rozhodl: {decision}"))

            self.update_memory_from_user_input(user_input)

            enriched_memory = self.build_model_memory()

            debug_model_name = "gpt-5.4-mini"

            self.root.after(
                0,
                lambda: self.log_token_snapshot(
                    user_input=user_input,
                    enriched_memory=enriched_memory,
                    result=None,
                    model_name=debug_model_name
                )
            )

            if decision == "FILE":
                self.root.after(0, lambda: self.write_router("Použit agent: FileAgent"))
                result = self.file_agent.run(user_input, enriched_memory)
            elif decision == "TASK":
                self.root.after(0, lambda: self.write_router("Použit agent: TaskAgent"))
                result = self.task_agent.run(user_input, enriched_memory)
            else:
                self.root.after(0, lambda: self.write_router("Použit agent: ChatAgent"))
                result = self.chat_agent.run(user_input, enriched_memory)

            self.memory_manager.append_turn("user", user_input)
            self.memory_manager.append_turn("assistant", result)
            self.memory = self.memory_manager.load()

            self.root.after(
                0,
                lambda: self.log_token_snapshot(
                    user_input=user_input,
                    enriched_memory=enriched_memory,
                    result=result,
                    model_name=debug_model_name
                )
            )

            self.last_response = result
            self.root.after(0, lambda: self.write_assistant(result))
            self.root.after(0, self.update_controls)

            if self.auto_speak.get():
                self.voice.stop()
                self.root.after(0, lambda: self._start_voice_watchdog(result))
                self.voice.speak_async(
                    result,
                    on_start=lambda: self.root.after(0, self._voice_started_auto),
                    on_finish=lambda: self.root.after(0, self._voice_finished),
                    on_error=lambda err: self.root.after(0, lambda: self._voice_error(err))
                )
            else:
                self.root.after(0, lambda: self.set_state(AppState.IDLE))
                self.root.after(
                    0,
                    lambda: self._schedule_hands_free_resume("textová odpověď bez hlasu")
                )

        except Exception as e:
            self.root.after(0, lambda: self.write_error(str(e)))
            self.root.after(0, lambda: self.set_state(AppState.IDLE))

    # ----------------------------
    # Close
    # ----------------------------

    def on_close(self):
        print("AIAssistantApp.on_close - closing")
        self.is_closing = True
        try:
            self.queue_save_config()
            self._flush_save_config()
            self._cancel_hands_free_resume()
            self._cancel_voice_watchdog()
            self.voice.stop()
        except Exception:
            pass
        self.root.destroy()


if __name__ == "__main__":
    print("1 - start")
    root = tk.Tk()
    print("2 - tk created")

    app = AIAssistantApp(root)
    print("3 - app created")

    root.update_idletasks()
    root.deiconify()
    root.lift()
    root.focus_force()
    root.attributes("-topmost", True)
    root.after(500, lambda: root.attributes("-topmost", False))

    print("4 - entering mainloop")
    root.mainloop()
    print("5 - mainloop ended")