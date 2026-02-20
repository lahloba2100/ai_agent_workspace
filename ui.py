#!/usr/bin/env python3
import threading
import tkinter as tk
from tkinter import ttk
from tkinter import scrolledtext, messagebox, simpledialog
import json
import uuid
import os
import time
from datetime import datetime, timezone

import agent


def _has_arabic(text: str) -> bool:
    for ch in text:
        o = ord(ch)
        if 0x0600 <= o <= 0x06FF or 0x0750 <= o <= 0x077F or 0x08A0 <= o <= 0x08FF:
            return True
    return False


def _shape_arabic_if_possible(text: str) -> str:
    try:
        import arabic_reshaper  # type: ignore
        from bidi.algorithm import get_display  # type: ignore

        # Configuration for reshaping to ensure proper joining
        configuration = {
            'delete_harakat': False,
            'support_ligatures': True,
        }
        reshaper = arabic_reshaper.ArabicReshaper(config=configuration)
        reshaped_text = reshaper.reshape(text)
        return get_display(reshaped_text)
    except Exception:
        return text


def display_text(text: str) -> str:
    text = text or ""
    return _shape_arabic_if_possible(text) if _has_arabic(text) else text


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class DesktopAssistantUI:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(("المساعد الذكي"))
        self.root.geometry("820x560")
        self.root.minsize(720, 520)

        self.root.configure(bg="#0f172a")

        self.root.grid_rowconfigure(1, weight=1)
        self.root.grid_columnconfigure(0, weight=1)

        self.header = tk.Frame(self.root, bg="#0f172a")
        self.header.grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 8))
        self.header.grid_columnconfigure(0, weight=1)

        self.font_family = self._pick_font_family()

        self.header_top = tk.Frame(self.header, bg="#0f172a")
        self.header_top.grid(row=0, column=0, sticky="ew")
        self.header_top.grid_columnconfigure(0, weight=1)

        self.header_bottom = tk.Frame(self.header, bg="#0f172a")
        self.header_bottom.grid(row=1, column=0, sticky="ew", pady=(6, 0))
        self.header_bottom.grid_columnconfigure(0, weight=1)

        self.title_lbl = tk.Label(
            self.header_top,
            text=display_text("المساعد الذكي"),
            fg="#e2e8f0",
            bg="#0f172a",
            font=(self.font_family, 18, "bold"),
        )
        self.title_lbl.grid(row=0, column=0, sticky="w")

        self.subtitle_lbl = tk.Label(
            self.header_bottom,
            text="",
            fg="#94a3b8",
            bg="#0f172a",
            font=(self.font_family, 10),
            anchor="w",
            justify="left",
            wraplength=760,
        )
        self.subtitle_lbl.grid(row=0, column=0, sticky="ew")

        self.settings_path = os.path.join(agent.PROJECT_DIR, "assistant_settings.json")
        self.model_enabled = tk.BooleanVar(value=True)
        self.selected_model = tk.StringVar(value=agent.MODEL)
        self.available_models = []

        self.model_frame = tk.Frame(self.header_top, bg="#0f172a")
        self.model_frame.grid(row=0, column=1, sticky="e")

        self.model_label = tk.Label(
            self.model_frame,
            text=display_text("النموذج:"),
            fg="#94a3b8",
            bg="#0f172a",
            font=(self.font_family, 10),
        )
        self.model_label.pack(side="left", padx=(0, 6))

        self.model_combo = ttk.Combobox(
            self.model_frame,
            textvariable=self.selected_model,
            width=18,
            state="readonly",
        )
        self.model_combo.pack(side="left", padx=(0, 6))
        self.model_combo.bind("<<ComboboxSelected>>", self._on_model_change)

        self.refresh_models_btn = tk.Button(
            self.model_frame,
            text=display_text("تحديث"),
            command=self._refresh_models,
            bg="#334155",
            fg="#e2e8f0",
            activebackground="#475569",
            activeforeground="#e2e8f0",
            relief=tk.FLAT,
            font=(self.font_family, 10, "bold"),
            padx=10,
            pady=6,
        )
        self.refresh_models_btn.pack(side="left", padx=(0, 6))

        self.toggle_model_btn = tk.Button(
            self.model_frame,
            text=display_text("إيقاف"),
            command=self.toggle_model_enabled,
            bg="#991b1b",
            fg="#ffffff",
            activebackground="#b91c1c",
            activeforeground="#ffffff",
            relief=tk.FLAT,
            font=(self.font_family, 10, "bold"),
            padx=10,
            pady=6,
        )
        self.toggle_model_btn.pack(side="left")

        self.body = tk.Frame(self.root, bg="#0f172a")
        self.body.grid(row=1, column=0, sticky="nsew", padx=16, pady=(0, 10))
        self.body.grid_rowconfigure(0, weight=1)
        self.body.grid_columnconfigure(1, weight=1)

        self.sessions_dir = os.path.join(agent.PROJECT_DIR, "chat_sessions")
        self.archive_dir = os.path.join(self.sessions_dir, "archive")
        os.makedirs(self.sessions_dir, exist_ok=True)
        os.makedirs(self.archive_dir, exist_ok=True)
        self.current_session_id = None
        self.current_messages = []
        self.current_title = ""
        self.showing_archive = False

        self.sidebar = tk.Frame(self.body, bg="#0f172a", width=200)
        self.sidebar.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        self.sidebar.grid_propagate(False)

        self.new_chat_btn = tk.Button(
            self.sidebar,
            text=display_text("محادثة جديدة"),
            command=self.new_chat,
            bg="#334155",
            fg="#e2e8f0",
            activebackground="#475569",
            activeforeground="#e2e8f0",
            relief=tk.FLAT,
            font=(self.font_family, 11, "bold"),
            padx=12,
            pady=8,
        )
        self.new_chat_btn.pack(side="top", fill="x", pady=(0, 10))

        self.copy_chat_btn = tk.Button(
            self.sidebar,
            text=display_text("نسخ المحادثة"),
            command=self.copy_chat_to_clipboard,
            bg="#334155",
            fg="#e2e8f0",
            activebackground="#475569",
            activeforeground="#e2e8f0",
            relief=tk.FLAT,
            font=(self.font_family, 11, "bold"),
            padx=12,
            pady=8,
        )
        self.copy_chat_btn.pack(side="top", fill="x", pady=(0, 10))

        self.view_archive_btn = tk.Button(
            self.sidebar,
            text=display_text("عرض الأرشيف"),
            command=self.toggle_archive_view,
            bg="#1e293b",
            fg="#e2e8f0",
            activebackground="#334155",
            activeforeground="#e2e8f0",
            relief=tk.FLAT,
            font=(self.font_family, 11, "bold"),
            padx=12,
            pady=8,
        )
        self.view_archive_btn.pack(side="top", fill="x", pady=(0, 10))

        self.chat_actions_frame = tk.Frame(self.sidebar, bg="#0f172a")
        self.chat_actions_frame.pack(side="top", fill="x", pady=(0, 10))

        self.rename_chat_btn = tk.Button(
            self.chat_actions_frame,
            text=display_text("تسمية"),
            command=self.rename_current_session,
            bg="#1e293b",
            fg="#e2e8f0",
            activebackground="#334155",
            activeforeground="#e2e8f0",
            relief=tk.RAISED,
            font=(self.font_family, 10, "bold"),
            padx=2,
            pady=6,
        )
        self.rename_chat_btn.pack(side="left", fill="x", expand=True, padx=(0, 2))

        self.archive_chat_btn = tk.Button(
            self.chat_actions_frame,
            text=display_text("أرشفة"),
            command=self.archive_current_session,
            bg="#1e293b",
            fg="#e2e8f0",
            activebackground="#334155",
            activeforeground="#e2e8f0",
            relief=tk.RAISED,
            font=(self.font_family, 10, "bold"),
            padx=2,
            pady=6,
        )
        self.archive_chat_btn.pack(side="left", fill="x", expand=True, padx=(2, 2))

        self.delete_chat_btn = tk.Button(
            self.chat_actions_frame,
            text=display_text("حذف"),
            command=self.delete_current_session,
            bg="#991b1b",
            fg="#ffffff",
            activebackground="#b91c1c",
            activeforeground="#ffffff",
            relief=tk.RAISED,
            font=(self.font_family, 10, "bold"),
            padx=2,
            pady=6,
        )
        self.delete_chat_btn.pack(side="left", fill="x", expand=True, padx=(2, 0))

        self.sessions_list = tk.Listbox(
            self.sidebar,
            bg="#0b1220",
            fg="#e2e8f0",
            selectbackground="#1d4ed8",
            selectforeground="#ffffff",
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground="#334155",
            font=(self.font_family, 10),
        )
        self.sessions_list.pack(side="top", fill="both", expand=True)
        self.sessions_list.bind("<<ListboxSelect>>", self._on_session_select)

        self.chat_frame = tk.Frame(self.body, bg="#0f172a")
        self.chat_frame.grid(row=0, column=1, sticky="nsew")
        self.chat_frame.grid_rowconfigure(0, weight=1)
        self.chat_frame.grid_columnconfigure(0, weight=1)

        self.chat = scrolledtext.ScrolledText(
            self.chat_frame,
            wrap=tk.WORD,
            bg="#0b1220",
            fg="#e2e8f0",
            insertbackground="#e2e8f0",
            relief=tk.FLAT,
            font=(self.font_family, 11),
        )
        self.chat.grid(row=0, column=0, sticky="nsew")
        self.chat.tag_configure("rtl", justify="right")
        self.chat.tag_configure("ltr", justify="left")
        self.chat.tag_configure("code", font=("Courier", 10), background="#1e293b", foreground="#f8fafc")
        self.chat.configure(state="disabled")

        self.sidebar.grid_rowconfigure(4, weight=1)

        self.footer = tk.Frame(self.root, bg="#0f172a")
        self.footer.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 12))
        self.footer.grid_columnconfigure(1, weight=1)

        self.footer.grid_rowconfigure(2, weight=0)

        self.preview_lbl = None

        self.hint_lbl = tk.Label(
            self.footer,
            text=display_text("اكتب هنا:"),
            fg="#94a3b8",
            bg="#0f172a",
            font=(self.font_family, 11),
        )
        self.hint_lbl.grid(row=1, column=0, sticky="w", padx=(0, 10))

        self.input_text = tk.Text(
            self.footer,
            height=3,
            bg="#111827",
            fg="#e2e8f0",
            insertbackground="#e2e8f0",
            relief=tk.FLAT,
            font=(self.font_family, 11),
            highlightthickness=1,
            highlightbackground="#334155",
            highlightcolor="#60a5fa",
            padx=8,
            pady=8,
        )
        self.input_text.grid(row=1, column=1, sticky="ew")
        self.input_text.bind("<Control-Return>", lambda e: self.on_send())
        self.input_text.bind("<Return>", self._on_enter_key)

        self.send_btn = tk.Button(
            self.footer,
            text=display_text("إرسال"),
            command=self.on_send,
            bg="#2563eb",
            fg="white",
            activebackground="#1d4ed8",
            activeforeground="white",
            relief=tk.FLAT,
            font=(self.font_family, 12, "bold"),
            padx=16,
            pady=8,
        )
        self.send_btn.grid(row=1, column=2, sticky="e", padx=(8, 4))

        self.stop_btn = tk.Button(
            self.footer,
            text=display_text("إيقاف"),
            command=self.stop_generation,
            bg="#991b1b",
            fg="white",
            activebackground="#b91c1c",
            activeforeground="white",
            relief=tk.FLAT,
            font=(self.font_family, 12, "bold"),
            padx=16,
            pady=8,
        )
        self.stop_btn.grid(row=1, column=3, sticky="e", padx=(4, 8))
        self.stop_btn.grid_remove() # يظهر فقط أثناء البث

        self.paste_btn = tk.Button(
            self.footer,
            text=display_text("لصق"),
            command=self.paste_from_clipboard,
            bg="#475569",
            fg="white",
            activebackground="#64748b",
            activeforeground="white",
            relief=tk.FLAT,
            font=(self.font_family, 12, "bold"),
            padx=12,
            pady=8,
        )
        self.paste_btn.grid(row=1, column=4, sticky="e", padx=(8, 0))

        self.status_lbl = tk.Label(
            self.footer,
            text="",
            fg="#94a3b8",
            bg="#0f172a",
            font=(self.font_family, 10),
            anchor="w",
            justify="left",
        )
        self.status_lbl.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))

        self.progress = ttk.Progressbar(
            self.footer,
            mode="indeterminate",
            length=180,
        )
        self.progress.grid(row=2, column=2, columnspan=2, sticky="e", pady=(8, 0))
        self.progress.grid_remove()

        self._stop_requested = False
        self._is_streaming = False

        self._busy_started_at = None
        self._busy_after_id = None
        self._busy_phase = ""

        self._set_busy(False)
        self._load_settings()
        self._refresh_models(initial=True)
        self._update_model_status_ui()
        self._load_sessions_index()
        self.new_chat(initial=True)

        self.root.after(50, self.input_text.focus_set)

    def _on_enter_key(self, event):
        # السماح بـ Shift+Enter للسطر الجديد، و Enter للإرسال
        if event.state & 0x1: # Shift key
            return None
        self.on_send()
        return "break"

    def stop_generation(self):
        self._stop_requested = True
        self.stop_btn.configure(state="disabled", text=display_text("جاري الإيقاف..."))

    def _pick_font_family(self) -> str:
        try:
            families = set(tkfont.families(self.root))
        except Exception:
            return "Arial"

        preferred = [
            "Noto Naskh Arabic",
            "Noto Sans Arabic",
            "DejaVu Sans Mono",
            "Amiri",
            "Scheherazade New",
            "Courier New",
            "Tahoma",
            "Arial",
        ]
        for f in preferred:
            if f in families:
                return f
        return "Arial"

    def _set_busy(self, busy: bool):
        self._is_streaming = busy
        state = "disabled" if busy else "normal"
        self.send_btn.configure(state=state)
        # السماح ببعض العمليات أثناء انشغال المودل
        self.new_chat_btn.configure(state=state)
        self.copy_chat_btn.configure(state=state)
        self.view_archive_btn.configure(state=state)
        
        if busy:
            self.stop_btn.grid()
            self.stop_btn.configure(state="normal", text=display_text("إيقاف"))
            self._start_busy_indicator()
        else:
            self.stop_btn.grid_remove()
            self._stop_busy_indicator()
            self.input_text.focus_set()

    def _start_busy_indicator(self):
        self._busy_started_at = time.time()
        if self._busy_after_id is not None:
            try:
                self.root.after_cancel(self._busy_after_id)
            except Exception:
                pass
            self._busy_after_id = None

        if not self._busy_phase:
            self._busy_phase = "جارٍ التفكير"
        self.status_lbl.configure(text=display_text(f"{self._busy_phase}... 0ث"))
        try:
            self.progress.grid()
        except Exception:
            pass
        try:
            self.progress.start(12)
        except Exception:
            pass

        self._busy_after_id = self.root.after(500, self._tick_busy_indicator)

    def _tick_busy_indicator(self):
        if self._busy_started_at is None:
            return
        elapsed = int(max(0, time.time() - self._busy_started_at))
        phase = self._busy_phase or "جارٍ التفكير"
        self.status_lbl.configure(text=display_text(f"{phase}... {elapsed}ث"))
        self._busy_after_id = self.root.after(500, self._tick_busy_indicator)

    def _stop_busy_indicator(self):
        self._busy_started_at = None
        self._busy_phase = ""
        if self._busy_after_id is not None:
            try:
                self.root.after_cancel(self._busy_after_id)
            except Exception:
                pass
            self._busy_after_id = None

        self.status_lbl.configure(text="")
        try:
            self.progress.stop()
        except Exception:
            pass
        try:
            self.progress.grid_remove()
        except Exception:
            pass

    def _set_phase(self, phase: str):
        self._busy_phase = (phase or "").strip()

    def _update_subtitle(self):
        model = self.selected_model.get().strip() or agent.MODEL
        enabled = self.model_enabled.get()
        status = "✅" if enabled else "⛔"
        project_name = os.path.basename(os.path.normpath(agent.PROJECT_DIR)) or agent.PROJECT_DIR
        self.subtitle_lbl.configure(
            text=display_text(f"المجلد: {project_name} | النموذج: {model} {status}")
        )

    def _update_model_status_ui(self):
        enabled = self.model_enabled.get()
        if enabled:
            self.toggle_model_btn.configure(text=display_text("إيقاف"), bg="#991b1b", activebackground="#b91c1c")
        else:
            self.toggle_model_btn.configure(text=display_text("تشغيل"), bg="#15803d", activebackground="#16a34a")
        self._update_subtitle()

    def _load_settings(self):
        try:
            if not os.path.exists(self.settings_path):
                return
            with open(self.settings_path, "r", encoding="utf-8") as f:
                data = json.load(f) or {}
            saved_model = (data.get("model") or "").strip()
            saved_enabled = data.get("model_enabled")
            if isinstance(saved_enabled, bool):
                self.model_enabled.set(saved_enabled)
            if saved_model:
                self.selected_model.set(saved_model)
        except Exception:
            return

    def _save_settings(self):
        try:
            payload = {
                "model": (self.selected_model.get() or "").strip(),
                "model_enabled": bool(self.model_enabled.get()),
            }
            with open(self.settings_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
        except Exception:
            return

    def toggle_model_enabled(self):
        self.model_enabled.set(not self.model_enabled.get())
        self._save_settings()
        self._update_model_status_ui()

    def _on_model_change(self, _evt=None):
        self._save_settings()
        self._update_subtitle()

    def _refresh_models(self, initial: bool = False):
        models = agent.list_models()
        if models:
            self.available_models = models
        else:
            self.available_models = [agent.MODEL]

        self.model_combo["values"] = self.available_models
        current = (self.selected_model.get() or "").strip()
        if current not in self.available_models:
            self.selected_model.set(self.available_models[0])
            self._save_settings()

        self._update_subtitle()
        if (not initial) and (not models):
            messagebox.showwarning(
                display_text("تنبيه"),
                display_text("تعذر جلب قائمة المودلات من Ollama. تأكد أن Ollama يعمل."),
            )

    def rename_current_session(self):
        if not self.current_session_id:
            return
        
        old_title = self.current_title or "محادثة"
        new_title = simpledialog.askstring(
            display_text("تغيير اسم المحادثة"),
            display_text("أدخل الاسم الجديد للمحادثة:"),
            initialvalue=old_title
        )
        if new_title:
            self.current_title = new_title
            self._save_current_session()
            self._load_sessions_index()

    def copy_chat_to_clipboard(self):
        lines = []
        for m in self.current_messages:
            role = m.get("role")
            text = (m.get("text") or "").strip("\n")
            who = "أنت" if role == "user" else ("مساعد" if role == "assistant" else "النظام")
            lines.append(f"{who}: {text}")

        payload = "\n\n".join(lines).strip()
        if not payload:
            payload = ""

        self.root.clipboard_clear()
        self.root.clipboard_append(payload)
        try:
            self.root.update()
        except Exception:
            pass

    def paste_from_clipboard(self):
        try:
            pasted_text = self.root.clipboard_get()
            if pasted_text:
                self.input_text.insert(tk.INSERT, pasted_text)
                self.input_text.see(tk.INSERT)
        except Exception:
            # في حالة عدم وجود نص في الحافظة
            pass

    def archive_current_session(self):
        if not self.current_session_id:
            return
        
        # تحديد المسار الحالي (قد يكون في الجلسات النشطة أو في الأرشيف بالفعل)
        path = self._session_path(self.current_session_id)
        if not os.path.exists(path):
            # محاولة البحث في المجلد الآخر
            other_dir = self.sessions_dir if self.showing_archive else self.archive_dir
            path = os.path.join(other_dir, f"{self.current_session_id}.json")
            
        if not os.path.exists(path):
            self.new_chat(initial=True)
            return
        
        if self.showing_archive:
            # إذا كنا في الأرشيف، فالزر يعمل كـ "إلغاء الأرشفة"
            msg = "هل تريد إلغاء أرشفة هذه المحادثة وإعادتها للقائمة الرئيسية؟"
            target_dir = self.sessions_dir
            success_msg = "تمت إعادة المحادثة بنجاح"
        else:
            msg = "هل تريد أرشفة هذه المحادثة؟"
            target_dir = self.archive_dir
            success_msg = "تمت الأرشفة بنجاح"

        ok = messagebox.askyesno(display_text("تأكيد"), display_text(msg))
        if not ok:
            return
            
        archive_path = os.path.join(target_dir, f"{self.current_session_id}.json")
        try:
            if os.path.exists(archive_path):
                os.remove(archive_path)
            
            import shutil
            shutil.move(path, archive_path)
            
            self.current_session_id = None
            self.current_messages = []
            
            self._load_sessions_index()
            self.new_chat(initial=True)
            messagebox.showinfo(display_text("تم"), display_text(success_msg))
        except Exception as e:
            messagebox.showerror(display_text("خطأ"), display_text(f"فشلت العملية: {e}"))

    def toggle_archive_view(self):
        self.showing_archive = not self.showing_archive
        if self.showing_archive:
            self.view_archive_btn.configure(text=display_text("عرض المحادثات النشطة"), bg="#475569")
            self.archive_chat_btn.configure(text=display_text("إلغاء الأرشفة"))
        else:
            self.view_archive_btn.configure(text=display_text("عرض الأرشيف"), bg="#1e293b")
            self.archive_chat_btn.configure(text=display_text("أرشفة"))
        
        self.current_session_id = None
        self.current_messages = []
        self._clear_chat()
        self._load_sessions_index()

    def delete_current_session(self):
        if not self.current_session_id:
            return
        
        path = self._session_path(self.current_session_id)
        
        if not os.path.exists(path):
            self.current_session_id = None
            self.current_messages = []
            self._load_sessions_index()
            self.new_chat(initial=True)
            return
            
        ok = messagebox.askyesno(display_text("تأكيد الحذف"), display_text("هل تريد حذف هذه المحادثة نهائيًا؟"))
        if not ok:
            return
            
        try:
            if os.path.exists(path):
                os.remove(path)
            
            self._cleanup_empty_sessions()
            
            self.current_session_id = None
            self.current_messages = []
            
            self._load_sessions_index()
            self.new_chat(initial=True)
            messagebox.showinfo(display_text("تم"), display_text("تم الحذف بنجاح"))
        except Exception as e:
            messagebox.showerror(display_text("خطأ"), display_text(f"فشل الحذف: {e}"))

    def _session_path(self, session_id: str) -> str:
        base = self.archive_dir if self.showing_archive else self.sessions_dir
        return os.path.join(base, f"{session_id}.json")

    def _load_sessions_index(self):
        self.sessions = []
        target_dir = self.archive_dir if self.showing_archive else self.sessions_dir
        if not os.path.exists(target_dir):
            os.makedirs(target_dir, exist_ok=True)
            
        for name in os.listdir(target_dir):
            if not name.endswith(".json"):
                continue
            session_id = name[:-5]
            path = os.path.join(target_dir, name)
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                title = data.get("title") or session_id
                updated_at = data.get("updated_at") or ""
                self.sessions.append({"id": session_id, "title": title, "updated_at": updated_at})
            except Exception:
                continue

        def _sort_key(x):
            return x.get("updated_at") or ""

        self.sessions.sort(key=_sort_key, reverse=True)
        self.sessions_list.delete(0, tk.END)
        for s in self.sessions:
            self.sessions_list.insert(tk.END, display_text(s["title"]))

    def _save_current_session(self):
        if not self.current_session_id:
            return

        # منع حفظ المحادثة إذا لم تحتوي على أي رسالة من المستخدم
        has_user_msg = any(m.get("role") == "user" for m in self.current_messages)
        if not has_user_msg:
            return

        now = utc_now_iso()
        if self.current_title:
             title = self.current_title
        elif self.current_messages:
            first_user = next((m["text"] for m in self.current_messages if m.get("role") == "user"), "")
            title = first_user.strip()[:40] or "محادثة"
        else:
            title = "محادثة"

        payload = {
            "id": self.current_session_id,
            "title": title,
            "updated_at": now,
            "created_at": self.current_created_at,
            "messages": self.current_messages,
        }
        path = self._session_path(self.current_session_id)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)

    def _load_session(self, session_id: str):
        path = self._session_path(session_id)
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        self.current_session_id = data.get("id") or session_id
        self.current_created_at = data.get("created_at") or utc_now_iso()
        self.current_messages = data.get("messages") or []
        self.current_title = data.get("title") or ""

        self._clear_chat()
        for m in self.current_messages:
            role = m.get("role")
            text = m.get("text") or ""
            who = "أنت" if role == "user" else ("مساعد" if role == "assistant" else "النظام")
            self._append(who, text, save=False)
        
        # اختيار الجلسة في القائمة بصرياً
        for i, s in enumerate(self.sessions):
            if s["id"] == session_id:
                self.sessions_list.selection_clear(0, tk.END)
                self.sessions_list.selection_set(i)
                self.sessions_list.see(i)
                break

    def _on_session_select(self, _evt=None):
        if not self.sessions_list.curselection():
            return
        sel = self.sessions_list.curselection()
        idx = int(sel[0])
        if idx < 0 or idx >= len(self.sessions):
            return
        session_id = self.sessions[idx]["id"]
        
        # حفظ الجلسة الحالية قبل الانتقال (إذا لم تكن هي نفسها)
        if self.current_session_id and self.current_session_id != session_id:
            self._save_current_session()
            
        self._load_session(session_id)

    def _clear_chat(self):
        self.chat.configure(state="normal")
        self.chat.delete("1.0", tk.END)
        self.chat.configure(state="disabled")

    def new_chat(self, initial: bool = False):
        self._save_current_session()
        self._cleanup_empty_sessions()

        self.current_session_id = uuid.uuid4().hex
        self.current_created_at = utc_now_iso()
        self.current_messages = []
        self.current_title = ""
        self._clear_chat()
        self._append("مساعد", "مرحبًا! اكتب طلبك بالعربية (تنفيذ أمر أو كتابة ملف داخل المشروع).", save=False)
        self._load_sessions_index()

    def _cleanup_empty_sessions(self):
        """حذف ملفات الجلسات التي لا تحتوي على رسائل مستخدم"""
        if not os.path.exists(self.sessions_dir):
            return
        for name in os.listdir(self.sessions_dir):
            if not name.endswith(".json"):
                continue
            path = os.path.join(self.sessions_dir, name)
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                messages = data.get("messages") or []
                if not any(m.get("role") == "user" for m in messages):
                    os.remove(path)
            except Exception:
                continue

    def _append(self, who: str, text: str, save: bool = True):
        self.chat.configure(state="normal")
        
        # إضافة اسم المرسل
        sender_label = f"{who}: "
        tag_side = "rtl" if _has_arabic(sender_label) else "ltr"
        self.chat.insert(tk.END, display_text(sender_label), (tag_side, "bold_label"))
        
        # معالجة النص للبحث عن أكواد برمجية
        if "```" in text:
            parts = text.split("```")
            for i, part in enumerate(parts):
                if i % 2 == 1: # هذا جزء كود
                    # إزالة اسم اللغة إذا وجد في أول سطر
                    lines = part.split("\n")
                    if lines and lines[0].strip() and not _has_arabic(lines[0]):
                        code_content = "\n".join(lines[1:])
                    else:
                        code_content = part
                    self.chat.insert(tk.END, f"\n{code_content.strip()}\n", "code")
                else:
                    if part.strip():
                        tag = "rtl" if _has_arabic(part) else "ltr"
                        self.chat.insert(tk.END, display_text(part), tag)
        else:
            tag = "rtl" if _has_arabic(text) else "ltr"
            self.chat.insert(tk.END, display_text(text), tag)
            
        self.chat.insert(tk.END, "\n\n")
        self.chat.see(tk.END)
        self.chat.configure(state="disabled")
        
        # تعريف الوسوم للخط العريض للأسماء (في حال لم يتم تعريفها)
        self.chat.tag_configure("bold_label", font=(self.font_family, 11, "bold"))

        if save:
            role = "assistant" if "مساعد" in who else "user" if who == "أنت" else "system"
            self.current_messages.append({"role": role, "text": text, "ts": utc_now_iso()})
            self._save_current_session()
            self._load_sessions_index()

    def _remove_last_message(self):
        self.chat.configure(state="normal")
        # حذف آخر فقرتين (السطر الفارغ + سطر الرسالة)
        # هذا تقريبي ويعتمد على طريقة الـ append
        # سنحاول حذف آخر 4 أسطر لأن كل رسالة تنتهي بـ \n\n
        end_index = self.chat.index("end-1c")
        # البحث عن بداية الرسالة الأخيرة ليس دقيقاً جداً بالأسطر
        # لكن سنفترض أن آخر رسالة هي سطر واحد (جاري التفكير...)
        # لذا سنحذف من line_count-2 إلى النهاية
        # الأفضل: استخدام marks، لكن للتبسيط سنحذف آخر 50 حرف أو آخر سطرين
        
        # طريقة آمنة: 
        # 1. الحصول على عدد الأسطر
        # 2. حذف السطرين الأخيرين
        
        # "end" هو بعد آخر حرف. "end-1c" هو آخر حرف (new line).
        # الرسالة: "مساعد: جاري التفكير...\n\n"
        # نحتاج حذف هذا الجزء.
        
        # سنجرب حذف آخر 3 أسطر منطقية
        self.chat.delete("end-3l", "end")
        self.chat.configure(state="disabled")

    def on_send(self):
        if self._is_streaming:
            return
            
        user_text = self.input_text.get("1.0", tk.END).strip()
        if not user_text:
            return

        self.input_text.delete("1.0", tk.END)
        self._append("أنت", user_text)
        self._set_busy(True)
        self._stop_requested = False

        t = threading.Thread(target=self._model_roundtrip, args=(user_text,), daemon=True)
        t.start()
    
    def _build_prompt(self, user: str) -> str:
        files = agent.list_files()
        forbidden = ", ".join(agent.AGENT_FILES)
        # تقليل الهلوسة عبر تحديد الدور بصرامة
        return f"""أنت المساعد الذكي Agi، مهندس برمجيات محترف وخبير في تطوير الأنظمة.
تعمل حالياً في المجلد: {agent.PROJECT_DIR}

الملفات المتاحة:
{files}

القيود:
- يمنع تعديل ملفات النظام التالية: {forbidden}

المطلوب منك:
1. الرد دائماً بصيغة JSON حصراً.
2. عند بناء تطبيقات، احرص على التصميم المعياري (Modular Design).
3. قم بإنشاء ملفات منفصلة للمنطق (Logic) والواجهة (UI) والتنسيق (CSS) إذا لزم الأمر، واشرح للمستخدم كيف ترتبط ببعضها.
4. استخدم "WRITE_FILE" للكود الكامل، و "COMMAND" للتنفيذ، و "CHAT" للنقاش.
5. الأوامر المسموحة: {', '.join(agent.ALLOWED_COMMANDS)}

الهيكل المطلوب للرد:
{{
  "type": "COMMAND" | "WRITE_FILE" | "CHAT",
  "command": "أمر التنفيذ",
  "filename": "اسم الملف",
  "content": "محتوى الكود الكامل",
  "message": "اشرح هنا بوضوح ما قمت به وكيفية ربط الملفات الجديدة ببعضها"
}}

طلب المستخدم: {user}
"""

    def _model_roundtrip(self, user_text: str):
        try:
            if not self.model_enabled.get():
                self.root.after(0, lambda: self._handle_action("⚠️ تم إيقاف استخدام المودل. شغّله من أعلى الواجهة.", {"type": "ASK", "question": "هل تريد تشغيل المودل أو تغيير المودل المستخدم؟"}))
                return

            self._set_phase("جاري التفكير (JSON Mode)")
            prompt = self._build_prompt(user_text)

            # إضافة رسالة مبدئية
            self.root.after(0, lambda: self._append("مساعد", "", save=False))

            # متغيرات لتتبع حالة البث
            stream_state = {"mark_set": False, "collected": []}

            # دالة لتحديث الرسالة الأخيرة بالنص القادم (يجب تشغيلها في الـ Main Thread)
            def _ui_insert_chunk(chunk):
                 self.chat.configure(state="normal")
                 
                 # تحديد مكان البداية في أول مرة فقط
                 if not stream_state["mark_set"]:
                     # الدالة _append تضيف "\n\n" في النهاية. نريد الكتابة قبلها.
                     # "end-1c" هو السطر الجديد الأخير. "end-2c" هو السطر الجديد قبله.
                     # لذا نبدأ من "end-2c".
                     self.chat.mark_set("stream_start", "end-2c")
                     self.chat.mark_gravity("stream_start", tk.LEFT)
                     stream_state["mark_set"] = True

                 stream_state["collected"].append(chunk)
                 full_text = "".join(stream_state["collected"])
                 
                 # معالجة النص بالكامل (Reshaping + Bidi) لضمان الترتيب الصحيح
                 reshaped_text = display_text(full_text)
                 
                 # حذف المحتوى القديم للبث (من العلامة إلى ما قبل السطرين الجديدين)
                 self.chat.delete("stream_start", "end-2c")
                 
                 # إدخال النص المعالج الجديد
                 # نستخدم tag="ltr" لأن بنية JSON إنجليزية، لكن Bidi سيعالج العربية داخلها
                 self.chat.insert("stream_start", reshaped_text, "ltr")
                 
                 self.chat.see(tk.END)
                 self.chat.configure(state="disabled")

            # بدء البث
            for chunk in agent.ask_model_stream(prompt, json_mode=True):
                if self._stop_requested:
                    break
                if chunk:
                    # نجدول التحديث في الـ Main Thread
                    self.root.after(0, lambda c=chunk: _ui_insert_chunk(c))
            
            model_text = "".join(stream_state["collected"]).strip()
            
            # بعد اكتمال النص، نحذفه بالكامل لنعيد صياغته بشكل جميل (Formatted)
            try:
                self.root.after(0, lambda: self._remove_last_message())
            except:
                pass

            # تنظيف JSON من علامات الماركداون والزوائد
            clean_text = model_text.strip()
            if "```json" in clean_text:
                clean_text = clean_text.split("```json")[1].split("```")[0].strip()
            elif "```" in clean_text:
                clean_text = clean_text.split("```")[1].split("```")[0].strip()
            
            # محاولة إصلاح الـ JSON إذا كان يبدأ بـ { وينتهي بـ } لكن معه نص خارجي
            if not clean_text.startswith("{") and "{" in clean_text:
                clean_text = clean_text[clean_text.find("{"):]
            if not clean_text.endswith("}") and "}" in clean_text:
                clean_text = clean_text[:clean_text.rfind("}")+1]

            try:
                action = json.loads(clean_text)
            except json.JSONDecodeError:
                # إذا فشل التحليل، نحاول معاملته كدردشة عادية إذا لم يكن JSON إطلاقاً
                if not (clean_text.startswith("{") and clean_text.endswith("}")):
                    action = {"type": "CHAT", "message": model_text}
                else:
                    action = agent.parse_model_output(model_text)

            self.root.after(0, lambda: self._handle_action(model_text, action))
        except Exception as e:
            self.root.after(0, lambda: self._handle_error(e))

    def _handle_action(self, model_text: str, action: dict):
        # بدلاً من عرض النص الخام (JSON) للمستخدم، نعرض رسالة ودية بناءً على الإجراء
        action_type = (action.get("type") or "").upper()
        
        msg = action.get("message") or action.get("question") or ""
        
        friendly_msg = ""
        if action_type == "COMMAND":
            cmd = action.get("command") or ""
            friendly_msg = f"أقترح تنفيذ الأمر التالي: {cmd}"
        elif action_type == "WRITE_FILE":
            fname = action.get("filename") or ""
            friendly_msg = f"أقترح إنشاء/تعديل الملف: {fname}"
        elif action_type == "CHAT" or action_type == "ASK":
            friendly_msg = msg or model_text
        elif action_type == "LS":
             friendly_msg = "سأقوم بعرض محتويات المجلد."
        elif action_type == "READ_FILE":
             fname = action.get("filename") or ""
             friendly_msg = f"سأقوم بقراءة الملف: {fname}"
        else:
             friendly_msg = model_text

        # إذا كان هناك رسالة نصية مع الإجراء (مثل شرح)، نقوم بإضافتها
        if msg and action_type not in ("CHAT", "ASK"):
             friendly_msg = f"{msg}\n\n{friendly_msg}"

        # إضافة اسم المودل للمتحدث
        current_model = (self.selected_model.get() or agent.MODEL).strip()
        assistant_label = f"مساعد ({current_model})"
        self._append(assistant_label, friendly_msg)
        self._execute_action(action)

    def _append_stream_chunk(self, chunk: str):
        # إضافة chunk إلى سجل المحادثة (بدون تكرار 'مساعد:' في كل مرة)
        tag = "rtl" if _has_arabic(chunk) else "ltr"
        self.chat.configure(state="normal")
        self.chat.insert(tk.END, display_text(chunk), tag)
        self.chat.see(tk.END)
        self.chat.configure(state="disabled")

    def _execute_action(self, action: dict):
        action_type = (action.get("type") or "").upper()
        
        # قائمة الإجراءات المعروفة
        known = {"ASK", "CHAT", "COMMAND", "WRITE_FILE", "READ_FILE", "LS"}
        if action_type not in known:
            self._set_busy(False)
            return

        if action_type in ("ASK", "CHAT"):
            self._set_busy(False)
            return

        # الدوال التي ستعمل في الخلفية
        def _bg_command():
            cmd = (action.get("command") or "").strip()
            if not cmd:
                self.root.after(0, lambda: self._append("مساعد", "❌ لم يتم تحديد الأمر"))
                self.root.after(0, lambda: self._set_busy(False))
                return

            # طلب التأكيد يجب أن يكون في الـ Main Thread
            # لكننا هنا في الخلفية؟ لا، نحن سنطلب التأكيد قبل الدخول للخلفية أفضل، 
            # أو نستخدم root.after وننتظر النتيجة (وهو معقد).
            # الأفضل: نطلب التأكيد هنا (في الـ Main Thread) قبل تشغيل الـ Thread.
            pass # سيتم التعامل معه في الخارج

        # سنقوم بطلب التأكيد أولاً بشكل متزامن (لأنه dialog سريع)، ثم نطلق الـ Thread للتنفيذ الطويل
        if action_type == "COMMAND":
            cmd = (action.get("command") or "").strip()
            if not cmd:
                self._append("مساعد", "❌ لم يتم تحديد الأمر")
                self._set_busy(False)
                return

            ok = messagebox.askyesno(
                display_text("تأكيد التنفيذ"),
                display_text(f"هل تريد تنفيذ هذا الأمر؟\n\n{cmd}"),
            )
            if not ok:
                self._set_busy(False)
                return
            
            self._set_phase("جاري التنفيذ...")
            threading.Thread(target=self._run_command_n_update, args=(cmd,), daemon=True).start()
            return

        if action_type == "WRITE_FILE":
            filename = (action.get("filename") or "").strip()
            content = action.get("content") or ""
            if not filename:
                self._append("مساعد", "❌ لم يتم تحديد اسم الملف")
                self._set_busy(False)
                return

            ok = messagebox.askyesno(
                display_text("تأكيد الكتابة"),
                display_text(f"هل تريد كتابة الملف؟\n\n{filename}"),
            )
            if not ok:
                self._set_busy(False)
                return

            self._set_phase("جاري الكتابة...")
            threading.Thread(target=self._run_write_n_update, args=(filename, content), daemon=True).start()
            return
            
        if action_type == "READ_FILE":
            filename = (action.get("filename") or "").strip()
            if not filename:
                self._append("مساعد", "❌ لم يتم تحديد اسم الملف")
                self._set_busy(False)
                return
            
            self._set_phase("جاري القراءة...")
            threading.Thread(target=self._run_read_n_update, args=(filename,), daemon=True).start()
            return

        if action_type == "LS":
            path = (action.get("path") or ".").strip()
            self._set_phase("جاري الفحص...")
            threading.Thread(target=self._run_ls_n_update, args=(path,), daemon=True).start()
            return
            
        self._set_busy(False)

    # --- Helper methods for background execution ---
    
    def _run_command_n_update(self, cmd):
        output = agent.safe_run(cmd)
        self.root.after(0, lambda: self._append("النظام", output.strip() or "(لا يوجد خرج)"))
        self.root.after(0, lambda: self._set_busy(False))

    def _run_write_n_update(self, filename, content):
        result = agent.write_file(filename, content)
        self.root.after(0, lambda: self._append("النظام", result))
        self.root.after(0, lambda: self._set_busy(False))

    def _run_read_n_update(self, filename):
        result = agent.read_file_content(filename)
        self.root.after(0, lambda: self._append("النظام", result))
        self.root.after(0, lambda: self._set_busy(False))
        
    def _run_ls_n_update(self, path):
        result = agent.list_files(path)
        self.root.after(0, lambda: self._append("النظام", result))
        self.root.after(0, lambda: self._set_busy(False))


def main():
    root = tk.Tk()
    DesktopAssistantUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
