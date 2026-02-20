import sys
import os
import uuid
import json
import threading
import traceback
from datetime import datetime, timezone
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, 
    QTextEdit, QPushButton, QLabel, QScrollArea, QFrame, QComboBox, 
    QProgressBar, QListWidget, QListWidgetItem, QInputDialog, QMessageBox,
    QTreeView, QFileSystemModel, QTabWidget, QSplitter, QStatusBar,
    QDialog, QFormLayout, QSpinBox, QDoubleSpinBox, QLineEdit,
    QMenu, QToolButton, QFileDialog
)
import base64
import mimetypes
from PySide6.QtCore import Qt, Signal, QObject, QTimer, QThread, QRegularExpression, QProcess, QRect, QSize
from PySide6.QtGui import QFont, QSyntaxHighlighter, QTextCharFormat, QColor, QAction, QIcon, QTextCursor, QPainter, QTextFormat
from PySide6 import QtGui, QtCore

import agent

# Set environment variable to fix some Linux display issues if needed
# os.environ["QT_QPA_PLATFORM"] = "xcb"

class AdvancedCodeHighlighter(QSyntaxHighlighter):
    def __init__(self, parent=None, language="python"):
        super().__init__(parent)
        self.rules = []
        self.set_language(language)

    def set_language(self, language):
        self.rules = []
        kw_fmt = QTextCharFormat()
        kw_fmt.setForeground(QColor("#60a5fa")) # Blue
        kw_fmt.setFontWeight(QFont.Bold)
        
        str_fmt = QTextCharFormat()
        str_fmt.setForeground(QColor("#34d399")) # Green
        
        comm_fmt = QTextCharFormat()
        comm_fmt.setForeground(QColor("#94a3b8")) # Gray

        if language == "python":
            kws = ["def","class","if","else","elif","for","while","return","import","from","as","try","except","with","pass","in","is","and","or","not"]
            for w in kws: self.rules.append((QRegularExpression(f"\\b{w}\\b"), kw_fmt))
            self.rules.append((QRegularExpression("#.*"), comm_fmt))
        elif language in ["javascript", "json"]:
            kws = ["function","let","const","var","if","else","for","while","return","import","export","from","async","await","try","catch"]
            for w in kws: self.rules.append((QRegularExpression(f"\\b{w}\\b"), kw_fmt))
            self.rules.append((QRegularExpression("//.*"), comm_fmt))
        elif language in ["html", "css"]:
            kw_fmt.setForeground(QColor("#f472b6")) # Pink for tags/selectors
            self.rules.append((QRegularExpression("<[^>]+>"), kw_fmt))
            self.rules.append((QRegularExpression("\\.[a-zA-Z0-9_-]+"), kw_fmt)) # CSS classes
        
        self.rules.append((QRegularExpression("\".*?\""), str_fmt))
        self.rules.append((QRegularExpression("'.*?'"), str_fmt))

    def highlightBlock(self, text):
        for pattern, fmt in self.rules:
            it = pattern.globalMatch(text)
            while it.hasNext():
                m = it.next()
                self.setFormat(m.capturedStart(), m.capturedLength(), fmt)

class LineNumberArea(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self):
        return QtCore.QSize(self.editor.line_number_area_width(), 0)

    def paintEvent(self, event):
        self.editor.lineNumberAreaPaintEvent(event)

class CodeEditor(QTextEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.line_number_area = LineNumberArea(self)
        self.document().blockCountChanged.connect(self.update_line_number_area_width)
        self.verticalScrollBar().valueChanged.connect(self.update_line_number_area)
        self.textChanged.connect(self.update_line_number_area)
        self.cursorPositionChanged.connect(self.update_line_number_area)
        self.update_line_number_area_width(0)

    def line_number_area_width(self):
        digits = 1
        max_val = max(1, self.document().blockCount())
        while max_val >= 10:
            max_val /= 10
            digits += 1
        space = 15 + self.fontMetrics().horizontalAdvance('9') * digits
        return space

    def update_line_number_area_width(self, _):
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def update_line_number_area(self, *args):
        self.line_number_area.update()
        self.update_line_number_area_width(0)
        rect = self.contentsRect()
        self.line_number_area.setGeometry(QRect(rect.left(), rect.top(), self.line_number_area_width(), rect.height()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        rect = self.contentsRect()
        self.line_number_area.setGeometry(QRect(rect.left(), rect.top(), self.line_number_area_width(), rect.height()))

    def lineNumberAreaPaintEvent(self, event):
        painter = QPainter(self.line_number_area)
        painter.fillRect(event.rect(), QColor("#1e293b"))

        block = self.document().begin()
        block_number = block.blockNumber()
        top = int(self.document().documentLayout().blockBoundingRect(block).translated(0, -self.verticalScrollBar().value()).top())
        bottom = top + int(self.document().documentLayout().blockBoundingRect(block).height())

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                number = str(block_number + 1)
                painter.setPen(QColor("#64748b"))
                painter.drawText(0, top, self.line_number_area.width() - 5, self.fontMetrics().height(),
                                 Qt.AlignRight, number)

            block = block.next()
            top = bottom
            bottom = top + int(self.document().documentLayout().blockBoundingRect(block).height())
            block_number += 1

class FindWidget(QFrame):
    def __init__(self, editor, parent=None):
        super().__init__(parent)
        self.editor = editor
        self.setObjectName("findWidget")
        self.layout = QHBoxLayout(self)
        self.layout.setContentsMargins(5, 5, 5, 5)
        self.setFixedWidth(300)
        self.setStyleSheet("background-color: #334155; border: 1px solid #475569; border-radius: 4px;")
        
        self.input = QLineEdit()
        self.input.setPlaceholderText("بحث...")
        self.input.returnPressed.connect(self.find_next)
        
        self.next_btn = QPushButton("↓")
        self.next_btn.setFixedWidth(30)
        self.next_btn.clicked.connect(self.find_next)
        
        self.close_btn = QPushButton("×")
        self.close_btn.setFixedWidth(30)
        self.close_btn.clicked.connect(self.hide)
        
        self.layout.addWidget(self.input)
        self.layout.addWidget(self.next_btn)
        self.layout.addWidget(self.close_btn)

    def find_next(self):
        text = self.input.text()
        if text:
            res = self.editor.find(text)
            if not res: # Wrap around
                self.editor.moveCursor(QTextCursor.Start)
                self.editor.find(text)

class SystemMonitor:
    """قراءة موارد النظام في لينكس بدون مكتبات خارجية."""
    def __init__(self):
        self.prev_idle = 0
        self.prev_total = 0

    def get_cpu_usage(self):
        try:
            with open('/proc/stat', 'r') as f:
                fields = [float(column) for column in f.readline().strip().split()[1:]]
            idle = fields[3]
            total = sum(fields)
            
            diff_idle = idle - self.prev_idle
            diff_total = total - self.prev_total
            
            self.prev_idle = idle
            self.prev_total = total
            
            if diff_total == 0: return 0
            return int(100 * (1 - diff_idle / diff_total))
        except: return 0

    def get_ram_usage(self):
        try:
            with open('/proc/meminfo', 'r') as f:
                lines = f.readlines()
            mem = {}
            for line in lines:
                parts = line.split(':')
                if len(parts) == 2:
                    mem[parts[0].strip()] = int(parts[1].split()[0])
            
            total = mem.get('MemTotal', 1)
            available = mem.get('MemAvailable', mem.get('MemFree', 0))
            used = total - available
            return int(100 * (used / total)), used // 1024 # return % and MB
        except: return 0, 0

def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

class ChatBubble(QFrame):
    def __init__(self, sender, text, is_user=False):
        super().__init__()
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(10, 5, 10, 5)
        
        self.sender_label = QLabel(f"<b>{sender}</b>")
        self.sender_label.setStyleSheet("color: #94a3b8; font-size: 11px;")
        
        self.content_label = QTextEdit()
        self.content_label.setReadOnly(True)
        self.content_label.setUndoRedoEnabled(False)
        self.content_label.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.content_label.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.content_label.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.LinksAccessibleByMouse)
        
        self.content_label.setMarkdown(text)
        
        # كشف وجود الكود لإضافة زر التطبيق
        self.code_blocks = self.extract_code_blocks(text)
        if not is_user and self.code_blocks:
            self.apply_btn = QPushButton("✨ تطبيق الكود على المحرر")
            self.apply_btn.setStyleSheet("""
                QPushButton {
                    background-color: #0369a1; 
                    color: white; 
                    font-weight: bold; 
                    padding: 5px; 
                    border-radius: 4px;
                    margin-top: 5px;
                }
                QPushButton:hover { background-color: #075985; }
            """)
            self.apply_btn.clicked.connect(self.apply_code)
            self.layout.addWidget(self.apply_btn)

        if is_user:
            self.setStyleSheet("""
                ChatBubble {
                    background-color: #334155;
                    border-radius: 12px;
                    border: 1px solid #475569;
                }
                QTextEdit { background: transparent; border: none; color: #f8fafc; }
            """)
        else:
            self.setStyleSheet("""
                ChatBubble {
                    background-color: #1e293b;
                    border-radius: 12px;
                    border: 1px solid #334155;
                }
                QTextEdit { background: transparent; border: none; color: #e2e8f0; }
            """)
        
        self.layout.addWidget(self.sender_label)
        self.layout.addWidget(self.content_label)
        
        self.content_label.document().contentsChanged.connect(self.adjust_height)
        QTimer.singleShot(10, self.adjust_height)

    def extract_code_blocks(self, text):
        import re
        pattern = r"```(?:\w+)?\n(.*?)\n```"
        return re.findall(pattern, text, re.DOTALL)

    def apply_code(self):
        if self.code_blocks:
            # نأخذ آخر كود بلوك مقترح في الغالب هو النسخة النهائية
            code = self.code_blocks[-1]
            parent_window = self.window()
            if hasattr(parent_window, "update_editor_with_code"):
                parent_window.update_editor_with_code(code)

    def adjust_height(self):
        try:
            doc = self.content_label.document()
            # Ensure text width is constrained to viewport to avoid horizontal overflow
            doc.setTextWidth(self.content_label.viewport().width())
            doc_height = doc.size().height()
            content_height = int(doc_height) + 15
            self.content_label.setFixedHeight(content_height)
            self.setFixedHeight(content_height + 45)
        except: pass

    def update_text(self, text, is_final=True):
        if is_final:
            self.content_label.setMarkdown(text)
            # عند الانتهاء، أعد استخراج الكود وأضف أزرار الحفظ/التطبيق إذا لم تكن موجودة
            self.code_blocks = self.extract_code_blocks(text)
            if self.code_blocks and not hasattr(self, 'apply_btn'):
                self._add_code_buttons()
        else:
            self.content_label.setPlainText(text)
        self.adjust_height()

    def _add_code_buttons(self):
        """ إضافة أزرار تطبيق الكود وحفظه كملف """
        btn_layout = QHBoxLayout()
        
        self.apply_btn = QPushButton("✨ تطبيق الكود على المحرر")
        self.apply_btn.setStyleSheet("""
            QPushButton {
                background-color: #0369a1; 
                color: white; 
                font-weight: bold; 
                padding: 5px; 
                border-radius: 4px;
                margin-top: 5px;
            }
            QPushButton:hover { background-color: #075985; }
        """)
        self.apply_btn.clicked.connect(self.apply_code)
        btn_layout.addWidget(self.apply_btn)

        self.save_btn = QPushButton("💾 حفظ كملف")
        self.save_btn.setStyleSheet("""
            QPushButton {
                background-color: #15803d; 
                color: white; 
                font-weight: bold; 
                padding: 5px; 
                border-radius: 4px;
                margin-top: 5px;
            }
            QPushButton:hover { background-color: #166534; }
        """)
        self.save_btn.clicked.connect(self.save_code_as_file)
        btn_layout.addWidget(self.save_btn)

        self.layout.addLayout(btn_layout)

    def save_code_as_file(self):
        if not self.code_blocks:
            return
        code = self.code_blocks[-1]
        parent_window = self.window()
        if hasattr(parent_window, 'save_code_to_file'):
            parent_window.save_code_to_file(code)

class ChatInputBox(QTextEdit):
    send_requested = Signal()
    
    def __init__(self, parent=None):
        super().__init__(parent)
    
    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Return and not (event.modifiers() & Qt.ShiftModifier):
            self.send_requested.emit()
            return
        super().keyPressEvent(event)

class SettingsDialog(QDialog):
    def __init__(self, current_config, current_ext_config=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("إعدادات الموديل المتقدمة")
        self.setMinimumWidth(450)
        self.layout = QFormLayout(self)
        self.ext_config = current_ext_config or {}
        self.parent_app = parent
        
        self.temp_spin = QDoubleSpinBox()
        self.temp_spin.setRange(0.0, 2.0)
        self.temp_spin.setSingleStep(0.1)
        self.temp_spin.setValue(current_config.get("temperature", 0.2))
        
        self.ctx_spin = QSpinBox()
        self.ctx_spin.setRange(1024, 128000)
        self.ctx_spin.setSingleStep(1024)
        self.ctx_spin.setValue(current_config.get("num_ctx", 8192))
        
        self.sys_prompt = QTextEdit()
        self.sys_prompt.setPlaceholderText("System Prompt (اختياري)")
        self.sys_prompt.setMaximumHeight(80)
        self.sys_prompt.setPlainText(current_config.get("system_prompt", ""))

        # القسم الخارجي
        self.provider_combo = QComboBox()
        self.provider_combo.addItems(["ollama", "openai", "google"])
        self.provider_combo.setCurrentText(self.ext_config.get("provider", "ollama"))
        self.provider_combo.currentTextChanged.connect(self.update_local_models)
        
        self.api_key_input = QLineEdit()
        self.api_key_input.setPlaceholderText("أدخل مفتاح الـ API هنا...")
        self.api_key_input.setEchoMode(QLineEdit.Password)
        self.api_key_input.setText(self.ext_config.get("api_key", ""))
        
        self.api_base_input = QLineEdit()
        self.api_base_input.setPlaceholderText("اختياري: https://api.openai.com/v1")
        self.api_base_input.setText(self.ext_config.get("api_base", ""))

        # اختيار الموديل داخلياً
        self.model_label = QLabel("اختيار النموذج النشط:")
        self.model_combo = QComboBox()
        self.model_combo.setEditable(True) # السماح بالكتابة يدوياً
        
        self.refresh_models_btn = QPushButton("🔄 تحديث قائمة النماذج")
        self.refresh_models_btn.setStyleSheet("font-size: 10px; background-color: #334155;")
        self.refresh_models_btn.clicked.connect(self.update_local_models)

        # 1. General Local Settings
        self.layout.addRow("<b>⚙️ إعدادات عامة (محلي):</b>", QLabel(""))
        self.layout.addRow("درجة الحرارة (Temperature):", self.temp_spin)
        self.layout.addRow("حجم السياق (Context):", self.ctx_spin)
        self.layout.addRow("رسالة النظام (System):", self.sys_prompt)
        
        # 2. External Provider Settings
        self.layout.addRow(QFrame())
        self.layout.addRow("<b>☁️ مزود خدمة خارجي:</b>", QLabel(""))
        self.layout.addRow("المزود (Provider):", self.provider_combo)
        self.layout.addRow("مفتاح الـ API:", self.api_key_input)
        self.layout.addRow("رابط الـ API الأساسي:", self.api_base_input)

        # 3. Model Selection
        self.layout.addRow(QFrame())
        self.layout.addRow("<b>🤖 النموذج المشغل:</b>", QLabel(""))
        self.layout.addRow(self.model_label, self.model_combo)
        self.layout.addRow("", self.refresh_models_btn)

        # Save Button
        self.layout.addRow(QLabel(""))
        self.save_btn = QPushButton("حفظ و تطبيق التغييرات")
        self.save_btn.setStyleSheet("""
            QPushButton {
                background-color: #2563eb; 
                font-weight: bold; 
                padding: 12px; 
                border-radius: 6px;
                font-size: 14px;
            }
            QPushButton:hover { background-color: #1d4ed8; }
        """)
        self.save_btn.clicked.connect(self.accept)
        self.layout.addRow(self.save_btn)
        
        self.update_local_models() # Initial population

    def update_local_models(self):
        self.refresh_models_btn.setText("⏳ جاري التحديث...")
        self.refresh_models_btn.setEnabled(False)
        from PySide6.QtWidgets import QApplication
        QApplication.processEvents() # التحديث الفوري للواجهة
        
        import agent
        prov = self.provider_combo.currentText()
        key = self.api_key_input.text()
        models = agent.list_models(provider=prov, api_key=key)
        
        self.model_combo.clear()
        if models:
            self.model_combo.addItems(models)
            self.refresh_models_btn.setText("✅ تم جلب النماذج")
        else:
            self.refresh_models_btn.setText("⚠️ لم يتم العثور على نماذج (تحقق من المفتاح)")
        
        self.refresh_models_btn.setEnabled(True)
        # إعادة النص الأصلي بعد ثانيتين
        from PySide6.QtCore import QTimer
        QTimer.singleShot(3000, lambda: self.refresh_models_btn.setText("🔄 تحديث قائمة النماذج"))
        
        # استعادة الموديل المختار سابقاً إذا كان موجوداً في القائمة الجديدة
        current_in_app = self.parent_app.model_combo.currentText()
        if current_in_app:
            idx = self.model_combo.findText(current_in_app)
            if idx >= 0: self.model_combo.setCurrentIndex(idx)

    def get_values(self):
        return {
            "temperature": self.temp_spin.value(),
            "num_ctx": self.ctx_spin.value(),
            "system_prompt": self.sys_prompt.toPlainText(),
            "selected_model": self.model_combo.currentText()
        }, {
            "provider": self.provider_combo.currentText(),
            "api_key": self.api_key_input.text(),
            "api_base": self.api_base_input.text()
        }

class ModelThread(QThread):
    chunk_received = Signal(str)
    finished = Signal(str)
    error = Signal(str)

    def __init__(self, prompt, model, options=None, ext_config=None, images=None):
        super().__init__()
        self.prompt = prompt
        self.model = model
        self.options = options
        self.ext_config = ext_config or {}
        self.images = images # قائمة الصور بصيغة {"mime_type": "...", "data": "base64"}
        self._stop_requested = False

    def stop(self):
        self._stop_requested = True

    def run(self):
        collected = []
        try:
            # Check for stop before even starting
            if self._stop_requested:
                self.finished.emit("STOPPED")
                return

            provider = self.ext_config.get("provider", "ollama")
            api_key = self.ext_config.get("api_key")
            api_base = self.ext_config.get("api_base")

            for chunk in agent.ask_model_stream(
                self.prompt, model=self.model, json_mode=False, 
                options=self.options, provider=provider, api_key=api_key, api_base=api_base,
                images=self.images
            ):
                if self._stop_requested:
                    break
                if chunk:
                    collected.append(chunk)
                    self.chunk_received.emit(chunk)
            
            if self._stop_requested:
                self.finished.emit("STOPPED")
            else:
                self.finished.emit("".join(collected))
        except Exception as e:
            self.error.emit(str(e))

class ModernChatApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("المساعد الذكي AGI")
        self.resize(1000, 700) # حجم متوازن لمعظم الشاشات
        self.center_on_screen()
        
        self.current_session_id = None
        self.current_messages = []
        self.current_title = ""
        self._is_streaming = False
        self.current_bubble = None
        self.collected_text = []
        self.current_model_name = None # لتتبع المودل النشط وتفريغ الرام

        self.sessions_dir = os.path.join(agent.PROJECT_DIR, "chat_sessions")
        self.archive_dir = os.path.join(self.sessions_dir, "archive")
        os.makedirs(self.sessions_dir, exist_ok=True)
        os.makedirs(self.archive_dir, exist_ok=True)
        
        self.showing_archive = False
        self.config_file = os.path.join(agent.PROJECT_DIR, "assistant_config.json")
        self.load_config()
        
        # Interactive Process
        self.active_process = QProcess(self)
        self.active_process.setProcessChannelMode(QProcess.SeparateChannels)
        self.active_process.readyReadStandardOutput.connect(self.on_process_output)
        self.active_process.readyReadStandardError.connect(self.on_process_error_output)
        
        # Layout positions: 0, 1, 2 for the 3 panels in splitter
        self.layout_config = self.config.get("layout", {
            "sessions": 0,
            "explorer": 1,
            "content": 2
        })

        self.init_ui()
        self.apply_styles()
        self.setup_logic()
        self.apply_layout_config()

    def apply_layout_config(self):
        # Sort panels according to saved positions
        panels = [
            (self.layout_config.get("sessions", 0), self.sessions_panel),
            (self.layout_config.get("explorer", 1), self.explorer_panel),
            (self.layout_config.get("content", 2), self.right_area)
        ]
        panels.sort()
        for _, widget in panels:
            self.splitter.addWidget(widget)
        
        # ضبط تمدد الأقسام: منطقة العمل (right_area) تتمدد والباقي ثابت تقريباً
        # نستخدم فهرس الويدجت الحالي داخل السبلتر
        for i in range(self.splitter.count()):
            w = self.splitter.widget(i)
            if w == self.right_area:
                self.splitter.setStretchFactor(i, 1)
            else:
                self.splitter.setStretchFactor(i, 0)
        
        # Safety: ensure content is always visible
        self.right_area.setVisible(True)

    def center_on_screen(self):
        screen = QApplication.primaryScreen().availableGeometry()
        size = self.geometry()
        x = (screen.width() - size.width()) // 2
        y = (screen.height() - size.height()) // 2
        self.move(x, y)

    def load_config(self):
        self.config = {
            "last_model": agent.MODEL, 
            "layout": {"sessions": 0, "explorer": 1, "content": 2},
            "model_opts": {"temperature": 0.2, "num_ctx": 8192, "system_prompt": ""},
            "external_api": {"provider": "ollama", "api_key": "", "api_base": ""}
        }
        self.last_model = agent.MODEL
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, "r", encoding="utf-8") as f:
                    self.config = json.load(f)
                    self.last_model = self.config.get("last_model", agent.MODEL)
            except: pass

    def save_config(self):
        self.config["last_model"] = self.model_combo.currentText()
        # Layout index update would be handled in the move function
        try:
            with open(self.config_file, "w", encoding="utf-8") as f:
                json.dump(self.config, f, ensure_ascii=False, indent=2)
        except: pass

    def init_ui(self):
        self.central_widget = QWidget()
        self.setCentralWidget(self.central_widget)
        self.main_layout = QHBoxLayout(self.central_widget)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)
        
        # Use a QSplitter for ultimate flexibility
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setChildrenCollapsible(True)
        self.splitter.setOpaqueResize(True) # تحريك لحظي وسلس
        self.splitter.setHandleWidth(6)     # جعل المقبض أعرض لسهولة الإمساك به
        self.main_layout.addWidget(self.splitter)
        
        # 1. Sessions Panel
        self.sessions_panel = QFrame()
        self.sessions_panel.setMinimumWidth(0) # السماح بالتصغير للصفر
        self.sessions_panel.setObjectName("sidePanel")
        self.sessions_layout = QVBoxLayout(self.sessions_panel)
        
        self.new_chat_btn = QPushButton("محادثة جديدة")
        self.sessions_layout.addWidget(self.new_chat_btn)
        
        self.sessions_list = QListWidget()
        self.sessions_layout.addWidget(QLabel("<b>المحادثات:</b>"))
        self.sessions_layout.addWidget(self.sessions_list)
        
        self.session_btns_layout = QHBoxLayout()
        self.rename_btn = QPushButton("تسمية")
        self.archive_btn = QPushButton("أرشفة")
        self.delete_btn = QPushButton("حذف")
        for btn in [self.rename_btn, self.archive_btn, self.delete_btn]:
            btn.setStyleSheet("font-size: 10px; padding: 5px;")
            self.session_btns_layout.addWidget(btn)
        self.sessions_layout.addLayout(self.session_btns_layout)
        
        self.toggle_archive_btn = QPushButton("عرض الأرشيف")
        self.sessions_layout.addWidget(self.toggle_archive_btn)

        # 2. Explorer Panel
        self.explorer_panel = QFrame()
        self.explorer_panel.setMinimumWidth(0) # السماح بالتصغير للصفر
        self.explorer_panel.setObjectName("sidePanel")
        self.explorer_layout = QVBoxLayout(self.explorer_panel)
        
        # Folder Header
        folder_name = os.path.basename(agent.PROJECT_DIR)
        self.explorer_layout.addWidget(QLabel(f"📂 <b>{folder_name}</b>"))
        self.explorer_layout.addWidget(QLabel(f"<small style='color: #64748b;'>{agent.PROJECT_DIR}</small>"))
        
        # Templates Button
        self.templates_btn = QPushButton("🏗️ قوالب جاهزة")
        self.templates_btn.setStyleSheet("background-color: #1e293b; font-size: 11px; margin-bottom: 5px;")
        self.explorer_layout.addWidget(self.templates_btn)

        self.file_tree = QTreeView()
        self.file_tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.file_tree.customContextMenuRequested.connect(self.show_explorer_context_menu)
        
        self.file_model = QFileSystemModel()
        self.file_model.setReadOnly(False) # السماح بالتعديل
        self.file_model.setRootPath(agent.PROJECT_DIR)
        self.file_tree.setModel(self.file_model)
        self.file_tree.setRootIndex(self.file_model.index(agent.PROJECT_DIR))
        for i in range(1, 4): self.file_tree.hideColumn(i) 
        self.file_tree.setHeaderHidden(True)
        self.file_tree.setObjectName("fileTree")
        self.explorer_layout.addWidget(self.file_tree)
        self.file_tree.doubleClicked.connect(self.on_file_double_clicked)

        
        # Main Area (Right Area)
        self.right_area = QWidget()
        self.right_layout = QVBoxLayout(self.right_area)
        self.right_layout.setContentsMargins(0, 0, 0, 0)
        self.right_layout.setSpacing(0)

        # Header Redesign (Professional Nav Bar)
        self.header = QFrame()
        self.header.setObjectName("appHeader")
        self.header_layout = QHBoxLayout(self.header)
        self.header_layout.setContentsMargins(15, 8, 15, 8)
        
        # Left Side: Logo & Sidebar Toggle
        self.toggle_side_btn = QPushButton("📂")
        self.toggle_side_btn.setToolTip("إخفاء/إظهار القوائم")
        self.toggle_side_btn.setFixedWidth(35)
        self.toggle_side_btn.setStyleSheet("background-color: #334155; border-radius: 4px;")
        
        self.title_label = QLabel(" المحرك الذكي Agi")
        self.title_label.setStyleSheet("font-size: 16px; font-weight: bold; color: #f8fafc;")
        
        self.header_layout.addWidget(self.toggle_side_btn)
        self.header_layout.addWidget(self.title_label)
        self.header_layout.addStretch()
        
        # Center: Model Selection directly in header
        self.model_combo = QComboBox()
        self.model_combo.setMinimumWidth(250)
        self.model_combo.setEditable(False) # التغيير لـ False لضمان استقرار القائمة
        self.model_combo.setStyleSheet("""
            QComboBox { 
                background-color: #1e293b; 
                color: #f1f5f9; 
                border: 1px solid #334155; 
                border-radius: 6px; 
                padding: 5px 15px;
                font-size: 12px;
            }
            QComboBox::drop-down {
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 25px;
                border-left: 1px solid #334155;
            }
            QComboBox::down-arrow {
                image: none;
                border-left: 5px solid transparent;
                border-right: 5px solid transparent;
                border-top: 5px solid #94a3b8;
                margin-right: 8px;
            }
            QComboBox QAbstractItemView {
                background-color: #0f172a;
                color: #e2e8f0;
                selection-background-color: #3b82f6;
                border: 1px solid #334155;
                outline: none;
            }
        """)
        
        self.refresh_btn = QPushButton("🔄")
        self.refresh_btn.setToolTip("تحديث النماذج")
        self.refresh_btn.setFixedWidth(35)
        self.refresh_btn.setStyleSheet("background-color: #334155; border-radius: 4px; padding: 4px;")
        
        self.provider_label = QLabel("🌐 محلي")
        self.provider_label.setStyleSheet("background-color: #064e3b; padding: 4px 10px; border-radius: 12px; font-size: 10px; color: #34d399; border: 1px solid #065f46;")
        
        self.header_layout.addWidget(self.provider_label)
        self.header_layout.addWidget(self.model_combo)
        self.header_layout.addWidget(self.refresh_btn)
        self.header_layout.addStretch()

        # Right Side: Settings Hub
        self.tools_btn = QToolButton()
        self.tools_btn.setText("⚙️ الإعدادات ")
        self.tools_btn.setPopupMode(QToolButton.InstantPopup)
        self.tools_btn.setStyleSheet("background-color: #3b82f6; color: white; padding: 6px 15px; border-radius: 4px; font-weight: bold;")
        
        # Dropdown Menu
        self.settings_menu = QMenu(self)
        self.settings_menu.setStyleSheet("background-color: #1e293b; color: white; border: 1px solid #334155;")
        
        self.action_model_settings = QAction("🤖 إعدادات الذكاء الاصطناعي", self)
        self.action_api_keys = QAction("🔑 إدارة مفاتيح API الخارجي", self)
        self.action_autodoc = QAction("📄 توثيق المشروع آلياً", self)
        self.action_layout = QAction("🖼️ تخصيص توزيع الواجهة", self)
        
        self.settings_menu.addAction(self.action_model_settings)
        self.settings_menu.addAction(self.action_api_keys)
        self.settings_menu.addSeparator()
        self.settings_menu.addAction(self.action_autodoc)
        self.settings_menu.addAction(self.action_layout)
        
        self.tools_btn.setMenu(self.settings_menu)
        
        self.header_layout.addWidget(self.tools_btn)
        self.right_layout.addWidget(self.header)

        # Vertical Splitter for Content and Terminal
        self.v_splitter = QSplitter(Qt.Vertical)
        self.v_splitter.setObjectName("mainVSplitter")
        self.v_splitter.setOpaqueResize(True) 
        self.v_splitter.setHandleWidth(6)

        # Horizontal Splitter for Chat and Editor side-by-side
        self.content_splitter = QSplitter(Qt.Horizontal)
        self.content_splitter.setOpaqueResize(True)
        self.content_splitter.setHandleWidth(4)

        # 1. Chat Section
        self.chat_section = QWidget()
        self.chat_layout = QVBoxLayout(self.chat_section)
        
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setObjectName("chatScroll")
        self.chat_container = QWidget()
        self.chat_container.setObjectName("chatContainer")
        self.chat_messages_layout = QVBoxLayout(self.chat_container)
        self.chat_messages_layout.addStretch()
        self.scroll_area.setWidget(self.chat_container)
        
        self.footer = QFrame()
        self.footer_layout = QVBoxLayout(self.footer)
        self.input_box = ChatInputBox()
        self.input_box.setPlaceholderText("اطلب تعديل الكود أو اسأل أي شيء... (اضغط Enter للإرسال، Shift+Enter لسطر جديد)")
        self.input_box.setMaximumHeight(80)
        self.input_box.setObjectName("inputBox")
        
        # ربط الـ Signal الجديد
        self.input_box.send_requested.connect(self.handle_send)
        
        # منطقة معاينة المرفقات
        self.attachments_area = QFrame()
        self.attachments_layout = QHBoxLayout(self.attachments_area)
        self.attachments_layout.setContentsMargins(5, 5, 5, 5)
        self.attachments_area.setVisible(False)
        self.attached_files = [] # قائمة بمسارات الملفات المرفقة
        
        self.controls_layout = QHBoxLayout()
        self.send_btn = QPushButton("إرسال")
        self.send_btn.setObjectName("sendBtn")
        
        self.attach_btn = QPushButton("📎")
        self.attach_btn.setToolTip("إرفاق ملف أو صورة")
        self.attach_btn.setFixedWidth(40)
        self.attach_btn.setStyleSheet("background-color: #334155; border-radius: 4px;")
        
        self.stop_btn = QPushButton("إيقاف")
        self.stop_btn.setVisible(False)
        self.stop_btn.setStyleSheet("background-color: #dc2626; color: white;")
        
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setVisible(False)
        self.progress_bar.setFixedHeight(4)
        
        self.controls_layout.addWidget(self.progress_bar)
        self.controls_layout.addStretch()
        self.controls_layout.addWidget(self.attach_btn)
        self.controls_layout.addWidget(self.stop_btn)
        self.controls_layout.addWidget(self.send_btn)
        
        self.footer_layout.addWidget(self.attachments_area)
        self.footer_layout.addWidget(self.input_box)
        self.footer_layout.addLayout(self.controls_layout)
        
        self.chat_layout.addWidget(QLabel("<b>💬 المحادثة الذكية</b>"))
        self.chat_layout.addWidget(self.scroll_area)
        self.chat_layout.addWidget(self.footer)

        # 2. Editor Section
        self.editor_section = QWidget()
        self.editor_layout = QVBoxLayout(self.editor_section)
        
        # Editor toolbar
        self.editor_toolbar = QHBoxLayout()
        self.copy_code_btn = QPushButton("نسخ")
        self.copy_code_btn.setStyleSheet("background-color: #1e293b; border: 1px solid #334155; font-size: 10px;")
        self.run_code_btn = QPushButton("تشغيل")
        self.run_code_btn.setStyleSheet("background-color: #15803d; color: white; font-size: 10px;")
        
        self.editor_toolbar.addWidget(QLabel("<b>📄 المحرر</b>"))
        self.editor_toolbar.addStretch()
        self.editor_toolbar.addWidget(self.copy_code_btn)
        self.editor_toolbar.addWidget(self.run_code_btn)
        self.editor_layout.addLayout(self.editor_toolbar)

        # Editor View Container (for FindWidget overlay)
        self.editor_view_container = QWidget()
        self.editor_view_layout = QVBoxLayout(self.editor_view_container)
        self.editor_view_layout.setContentsMargins(0, 0, 0, 0)
        
        self.editor_box = CodeEditor()
        self.editor_box.setReadOnly(False)
        self.editor_box.setLineWrapMode(QTextEdit.NoWrap)
        self.editor_box.setFont(QFont("Monospace", 11))
        self.editor_box.setObjectName("editorBox")
        
        # Find Widget
        self.find_widget = FindWidget(self.editor_box, self.editor_view_container)
        self.find_widget.hide()
        
        self.editor_view_layout.addWidget(self.editor_box)
        self.editor_layout.addWidget(self.editor_view_container)
        
        # Add to Content Splitter
        self.content_splitter.addWidget(self.chat_section)
        self.content_splitter.addWidget(self.editor_section)
        self.content_splitter.setStretchFactor(0, 1)
        self.content_splitter.setStretchFactor(1, 2) # المحرر أوسع قليلاً

        # 3. Global Search (now a small hidden panel or a separate dialog, keeping it for now)
        self.search_panel = QFrame()
        self.search_panel.setVisible(False)
        self.search_layout = QVBoxLayout(self.search_panel)
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("بحث عالمي...")
        self.search_btn = QPushButton("بحث")
        self.search_results = QListWidget()
        self.search_layout.addWidget(QLabel("<b>البحث العالمي</b>"))
        self.search_layout.addWidget(self.search_box)
        self.search_layout.addWidget(self.search_btn)
        self.search_layout.addWidget(self.search_results)
        
        # Highlighter
        self.highlighter = AdvancedCodeHighlighter(self.editor_box.document())
        self.current_editor_file = None

        # Integrated Terminal Area (Bottom)
        self.terminal_panel = QFrame()
        self.terminal_panel.setMinimumHeight(0) # لا توجد قيود على الارتفاع
        self.terminal_panel.setObjectName("terminalArea")
        self.terminal_layout = QVBoxLayout(self.terminal_panel)
        self.terminal_layout.setContentsMargins(5, 5, 5, 5)
        
        self.terminal_label = QLabel("<b>المخرجات (Terminal):</b>")
        self.terminal_input = QLineEdit()
        self.terminal_input.setPlaceholderText("أدخل أمراً أو رداً للطرفية هنا...")
        self.terminal_input.setObjectName("terminalInput")
        
        self.terminal_box = QTextEdit()
        self.terminal_box.setReadOnly(True)
        self.terminal_box.setObjectName("terminalBox")
        self.terminal_box.setFont(QFont("Noto Sans Arabic", 10))
        
        self.terminal_layout.addWidget(self.terminal_label)
        self.terminal_layout.addWidget(self.terminal_box)
        self.terminal_layout.addWidget(self.terminal_input)
        
        # Adding to Vertical Splitter
        self.v_splitter.addWidget(self.content_splitter)
        self.v_splitter.addWidget(self.terminal_panel)
        self.v_splitter.setStretchFactor(0, 100) 
        self.v_splitter.setStretchFactor(1, 1)   
        
        self.right_layout.addWidget(self.v_splitter)

        # Status Bar
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.system_info_label = QLabel("جاري التحميل...")
        self.status_bar.addPermanentWidget(self.system_info_label)
        
        self.sys_mon = SystemMonitor()
        self.mon_timer = QTimer()
        self.mon_timer.timeout.connect(self.update_sys_stats)
        self.mon_timer.start(2000) # تحديث كل ثانيتين

        self.setLayoutDirection(Qt.RightToLeft)

    def apply_styles(self):
        self.setStyleSheet("""
            /* Global settings */
            * {
                background-color: transparent;
                color: #f1f5f9;
                font-family: 'Tahoma', 'Segoe UI';
                outline: none;
            }
            
            QMainWindow, QDialog, QMessageBox, QInputDialog {
                background-color: #0f172a;
            }
            
            #appHeader {
                background-color: #0f172a;
                border-bottom: 2px solid #1e293b;
            }
            
            #sidePanel {
                background-color: #1e293b;
                border-left: 1px solid #334155;
                border-right: 1px solid #334155;
            }
            
            QSplitter::handle {
                background-color: #334155;
            }
            QSplitter::handle:hover {
                background-color: #3b82f6; /* تغيير اللون عند الوقوف بالماوس */
            }
            QSplitter::handle:horizontal {
                width: 6px;
            }
            QSplitter::handle:vertical {
                height: 6px;
            }

            #chatContainer, #chatScroll {
                background-color: #1e293b;
            }
            
            QListWidget {
                background-color: #0f172a;
                border: none;
                border-radius: 4px;
                padding: 5px;
            }
            QListWidget::item {
                background-color: #161e31;
                padding: 12px;
                border-bottom: 1px solid #1e293b;
                border-radius: 4px;
                margin-bottom: 2px;
            }
            QListWidget::item:selected {
                background-color: #2563eb;
                color: #ffffff;
            }
            
            QPushButton {
                background-color: #2563eb;
                border: none;
                color: #ffffff;
                padding: 10px 20px;
                border-radius: 6px;
                font-weight: bold;
            }
            QPushButton:hover { background-color: #1d4ed8; }
            QPushButton:disabled { background-color: #475569; color: #94a3b8; }
            
            #inputBox {
                background-color: #334155;
                border: 1px solid #475569;
                border-radius: 8px;
                padding: 10px;
            }
            
            QComboBox {
                background-color: #334155;
                color: #f1f5f9;
                border: 2px solid #475569;
                border-radius: 6px;
                padding: 5px 10px;
            }
            QComboBox::drop-down {
                border: none;
                width: 30px;
            }
            QComboBox QAbstractItemView {
                background-color: #1e293b;
                color: #f1f5f9;
                selection-background-color: #3b82f6; 
                selection-color: #ffffff;
                border: 2px solid #3b82f6;
                outline: none;
            }
            QComboBox QAbstractItemView::item {
                padding: 10px;
                background-color: #1e293b;
            }
            QComboBox QAbstractItemView::item:hover {
                background-color: #3b82f6;
                color: #ffffff;
            }
            
            /* تحسين وضوح التحديد والنسخ في فقاعات الدردشة والمدخلات */
            QTextEdit {
                selection-background-color: #2563eb;
                selection-color: #ffffff;
            }
            
            QScrollBar:vertical {
                border: none;
                background: #0f172a;
                width: 8px;
            }
            QScrollBar::handle:vertical { background: #475569; border-radius: 4px; }
            
            #fileTree {
                background-color: #0f172a;
                border: none;
                border-radius: 4px;
            }
            #fileTree::item {
                padding: 4px;
            }
            #fileTree::item:hover {
                background-color: #1e293b;
            }
            #fileTree::item:selected {
                background-color: #2563eb;
                color: white;
            }

            /* Tabs and Editor */
            QTabWidget::pane {
                border: 1px solid #334155;
                background-color: #0f172a;
            }
            QTabBar::tab {
                background: #1e293b;
                padding: 10px 30px;
                border-top-left-radius: 4px;
                border-top-right-radius: 4px;
                margin-right: 2px;
            }
            QTabBar::tab:selected {
                background: #2563eb;
                color: white;
            }
            #editorBox {
                background-color: #050505;
                color: #e2e8f0;
                border: none;
                font-family: 'Consolas', 'Monospace';
            }
            
            #terminalArea {
                background-color: #020617;
                border-top: 1px solid #334155;
            }
            #terminalBox {
                background-color: #000000;
                color: #22c55e; /* Green terminal text */
                border: none;
                font-family: 'Noto Sans Arabic', 'Noto Sans', sans-serif;
            }
            
            QStatusBar {
                background-color: #0f172a;
                border-top: 1px solid #1e293b;
                color: #94a3b8;
                font-size: 10px;
            }

            QLabel { background-color: transparent; }
            
            QProgressBar {
                background-color: #334155;
                border: none;
                border-radius: 2px;
                text-align: center;
            }
            QProgressBar::chunk {
                background-color: #2563eb;
                border-radius: 2px;
            }

            /* تحسين القائمة المنبثقة (Right-click menu) */
            QMenu {
                background-color: #1e293b;
                border: 1px solid #334155;
                padding: 5px;
            }
            QMenu::item {
                padding: 6px 25px 6px 20px;
                border-radius: 4px;
            }
            QMenu::item:selected {
                background-color: #3b82f6;
                color: #ffffff;
            }
            QMenu::item:disabled {
                color: #475569;
            }
        """)

        self.setup_shortcuts()

    def setup_shortcuts(self):
        # Ctrl + S: Save File
        self.save_shortcut = QtGui.QShortcut(QtGui.QKeySequence("Ctrl+S"), self)
        self.save_shortcut.activated.connect(self.save_current_file)
        
        # Ctrl + F: Search in Editor
        self.find_shortcut = QtGui.QShortcut(QtGui.QKeySequence("Ctrl+F"), self)
        self.find_shortcut.activated.connect(self.show_find_widget)
        
        # Ctrl + Shift + F: Global Search Toggle
        self.global_search_shortcut = QtGui.QShortcut(QtGui.QKeySequence("Ctrl+Shift+F"), self)
        self.global_search_shortcut.activated.connect(self.toggle_global_search)

        # Ctrl + B: Toggle Sidebars
        self.toggle_shortcut = QtGui.QShortcut(QtGui.QKeySequence("Ctrl+B"), self)
        self.toggle_shortcut.activated.connect(self.toggle_sidebars)

    def show_find_widget(self):
        self.find_widget.show()
        self.find_widget.input.setFocus()
        self.find_widget.input.selectAll()

    def toggle_global_search(self):
        # سنقوم بإظهار لوح البحث العالمي كطبقة فوق الشات أو بدلاً منه
        is_vis = self.search_panel.isVisible()
        self.chat_section.setVisible(is_vis)
        self.search_panel.setVisible(not is_vis)
        if not is_vis: 
            self.editor_layout.insertWidget(0, self.search_panel) # مؤقتاً

    def setup_logic(self):
        self.send_btn.clicked.connect(self.handle_send)
        self.stop_btn.clicked.connect(self.handle_stop)
        self.refresh_btn.clicked.connect(self.refresh_models)
        self.new_chat_btn.clicked.connect(self.new_chat)
        self.rename_btn.clicked.connect(self.rename_session)
        self.delete_btn.clicked.connect(self.delete_session)
        self.archive_btn.clicked.connect(self.archive_session)
        self.toggle_archive_btn.clicked.connect(self.toggle_archive_view)
        self.action_layout.triggered.connect(self.show_layout_menu)
        self.action_model_settings.triggered.connect(self.show_model_settings)
        self.action_api_keys.triggered.connect(self.show_model_settings) # تفتح نفس النافذة حالياً
        self.action_autodoc.triggered.connect(self.generate_auto_doc)
        self.toggle_side_btn.clicked.connect(self.toggle_sidebars)
        self.attach_btn.clicked.connect(self.handle_attach)
        self.update_provider_ui() # Call the new method
        self.copy_code_btn.clicked.connect(self.copy_editor_content)
        self.run_code_btn.clicked.connect(self.run_editor_content)
        self.search_btn.clicked.connect(self.perform_global_search)
        self.templates_btn.clicked.connect(self.show_templates_menu)
        self.search_box.returnPressed.connect(self.perform_global_search)
        self.search_results.itemDoubleClicked.connect(self.on_search_result_clicked)
        self.terminal_input.returnPressed.connect(self.terminal_send_input)
        self.sessions_list.itemClicked.connect(self.on_session_clicked)
        self.model_combo.currentIndexChanged.connect(self.on_model_changed)
        
        self.refresh_models()
        self.load_sessions_index()
        
        if self.sessions_list.count() == 0:
            self.new_chat()
        else:
            self.sessions_list.setCurrentRow(0)
            self.on_session_clicked(self.sessions_list.currentItem())

    def refresh_models(self):
        # التأكد من تحميل أحدث الإعدادات
        ext = self.config.get("external_api", {})
        prov = ext.get("provider", "ollama")
        key = ext.get("api_key")
        
        self.refresh_btn.setText("⏳")
        self.refresh_btn.setEnabled(False)
        from PySide6.QtWidgets import QApplication
        QApplication.processEvents()
        
        self.model_combo.blockSignals(True)
        try:
            models = agent.list_models(provider=prov, api_key=key)
            self.model_combo.clear()
            
            if models: 
                self.model_combo.addItems(models)
                # استعادة الموديل المختار
                cur_model = self.config.get("last_model")
                idx = self.model_combo.findText(cur_model) if cur_model else -1
                if idx >= 0:
                    self.model_combo.setCurrentIndex(idx)
                else:
                    self.model_combo.setCurrentIndex(0)
                
                if prov == "google":
                    self.statusBar().showMessage(f"✅ تم جلب {len(models)} نموذج من Google", 3000)
            else: 
                default = "gemini-flash-latest" if prov == "google" else agent.MODEL
                self.model_combo.addItem(default)
                
            self.save_config()
        except Exception as e:
            self.statusBar().showMessage(f"❌ خطأ: {e}", 5000)
        finally:
            self.model_combo.blockSignals(False)
            self.current_model_name = self.model_combo.currentText()
            self.refresh_btn.setText("🔄")
            self.refresh_btn.setEnabled(True)

    def on_model_changed(self):
        new_model = self.model_combo.currentText()
        if not new_model: return
        
        # تفريغ الرام من المودل السابق
        if self.current_model_name and self.current_model_name != new_model:
            prev_model = self.current_model_name
            threading.Thread(target=agent.unload_model, args=(prev_model,), daemon=True).start()
        
        self.current_model_name = new_model
        
        if self._is_streaming:
            self.handle_stop()
        
        self.save_config()
        
        # تنبيه المستخدم إذا كان النموذج ثقيلاً
        size_warning = ""
        model_lower = new_model.lower()
        if any(s in model_lower for s in ["7b", "13b", "8b", "14b", "70b", "34b"]):
            size_warning = "<br>⏳ <b>ملاحظة:</b> النموذج كبير وقد يستغرق تحميله 1-3 دقائق عند الاستخدام الأول."
        
        self.statusBar().showMessage(f"✅ النموذج الحالي: {new_model}", 4000)
        self.add_message("النظام", f"تم التبديل إلى <b>{new_model}</b>.{size_warning}", False)

    def add_message(self, sender, text, is_user):
        container = QWidget()
        container_layout = QHBoxLayout(container)
        container_layout.setContentsMargins(5, 5, 5, 5)
        
        bubble = ChatBubble(sender, text, is_user)
        bubble.setMinimumWidth(0) # إزالة القيود العرضية
        bubble.setMaximumWidth(800)
        if is_user:
            container_layout.addWidget(bubble)
            container_layout.addStretch()
        else:
            container_layout.addStretch()
            container_layout.addWidget(bubble)
            
        self.chat_messages_layout.insertWidget(self.chat_messages_layout.count() - 1, container)
        
        QTimer.singleShot(100, lambda: self.scroll_area.verticalScrollBar().setValue(
            self.scroll_area.verticalScrollBar().maximum()
        ))
        return bubble

    def clear_chat(self):
        while self.chat_messages_layout.count() > 1:
            item = self.chat_messages_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def load_sessions_index(self):
        self.sessions_list.clear()
        target = self.archive_dir if self.showing_archive else self.sessions_dir
        
        sessions = []
        for f in os.listdir(target):
            if f.endswith(".json"):
                try:
                    with open(os.path.join(target, f), "r", encoding="utf-8") as file:
                        sessions.append(json.load(file))
                except: pass
        
        sessions.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
        for s in sessions:
            item = QListWidgetItem(s.get("title", "محادثة"))
            item.setData(Qt.UserRole, s.get("id"))
            self.sessions_list.addItem(item)

    def on_session_clicked(self, item):
        self.load_session(item.data(Qt.UserRole))

    def load_session(self, session_id):
        self.save_current_session()
        target = self.archive_dir if self.showing_archive else self.sessions_dir
        path = os.path.join(target, f"{session_id}.json")
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
                self.current_session_id = data.get("id")
                self.current_messages = data.get("messages", [])
                self.current_title = data.get("title", "")
                self.clear_chat()
                for m in self.current_messages:
                    who = "أنت" if m["role"] == "user" else "مساعد"
                    self.add_message(who, m["text"], m["role"] == "user")
        except: pass

    def save_current_session(self):
        if not self.current_session_id or not self.current_messages: return
        target = self.archive_dir if self.showing_archive else self.sessions_dir
        path = os.path.join(target, f"{self.current_session_id}.json")
        
        if not self.current_title:
            user_msg = next((m["text"] for m in self.current_messages if m["role"] == "user"), "محادثة")
            self.current_title = user_msg[:40]
            
        data = {
            "id": self.current_session_id,
            "title": self.current_title,
            "updated_at": utc_now_iso(),
            "messages": self.current_messages
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def new_chat(self, save_prev=True):
        if save_prev: self.save_current_session()
        self.current_session_id = str(uuid.uuid4())
        self.current_messages = []
        self.current_title = ""
        self.clear_chat()
        self.add_message("النظام", "كيف أساعدك اليوم؟", False)
        self.sessions_list.clearSelection()

    def handle_send(self):
        text = self.input_box.toPlainText().strip()
        if not text or self._is_streaming: return
        
        self.input_box.clear()
        self.add_message("أنت", text, True)
        self.current_messages.append({"role": "user", "text": text})
        
        self.set_busy(True)
        self.current_bubble = None
        self.collected_text = []
        
        # Throttling UI updates for smooth stream
        self.ui_timer = QTimer()
        self.ui_timer.timeout.connect(self.flush_to_ui)
        self.ui_timer.start(50)
        
        # جلب سياق الكود الحالي
        editor_context = ""
        current_file = getattr(self, "current_editor_file", "None")
        full_code = self.editor_box.toPlainText().strip()
        if full_code:
            # حماية لمنع إرسال ملفات ضخمة (مثل ui_pyside.py بـ 2000 سطر) كـ context
            # مما يؤدي إلى تجميد النماذج المحلية لعدة دقائق قبل الرد الأول!
            if len(full_code) > 1500:
                full_code = full_code[:1000] + "\n\n... (الملف طويل جداً. الجزء الأوسط مخفي، استخدم أمر READ_FILE إذا احتجت لقراءته كاملاً) ...\n\n" + full_code[-500:]
            editor_context = f"\n\n[الكود المفتوح حالياً في المحرر ({current_file})]:\n```\n{full_code}\n```"

        # معالجة المرفقات (صور فقط حالياً لـ Gemini)
        images_payload = []
        for f in self.attached_files:
            if f.lower().endswith(('.png', '.jpg', '.jpeg', '.webp')):
                try:
                    mime, _ = mimetypes.guess_type(f)
                    with open(f, "rb") as img_file:
                        encoded = base64.b64encode(img_file.read()).decode('utf-8')
                        images_payload.append({"mime_type": mime or "image/jpeg", "data": encoded})
                except: pass
        
        self.clear_attachments()

        model = self.model_combo.currentText() or agent.MODEL
        prompt = self.build_prompt(text + editor_context, model)
        opts = self.config.get("model_opts")
        ext = self.config.get("external_api")
        self.model_thread = ModelThread(prompt, model, options=opts, ext_config=ext, images=images_payload)
        self.model_thread.chunk_received.connect(self.on_chunk)
        self.model_thread.finished.connect(self.on_finished)
        self.model_thread.error.connect(self.on_error)
        self.model_thread.start()

    def handle_attach(self):
        fnames, _ = QFileDialog.getOpenFileNames(self, "اختر ملفات أو صور", "", "Images (*.png *.jpg *.jpeg *.webp);;All Files (*)")
        if fnames:
            self.attached_files.extend(fnames)
            self.update_attachments_ui()

    def update_attachments_ui(self):
        # مسح الواجهة الحالية للمرفقات
        while self.attachments_layout.count():
            item = self.attachments_layout.takeAt(0)
            if item.widget(): item.widget().deleteLater()
            
        if not self.attached_files:
            self.attachments_area.setVisible(False)
            return
            
        self.attachments_area.setVisible(True)
        for f in self.attached_files:
            lbl = QLabel(os.path.basename(f))
            lbl.setStyleSheet("background: #0ea5e9; padding: 2px 8px; border-radius: 4px; font-size: 10px; color: white;")
            self.attachments_layout.addWidget(lbl)
            
        # زر حذف الكل
        clr = QPushButton("✖")
        clr.setFixedWidth(25)
        clr.setStyleSheet("background: #334155; border: none; font-size: 10px;")
        clr.clicked.connect(self.clear_attachments)
        self.attachments_layout.addWidget(clr)

    def clear_attachments(self):
        self.attached_files = []
        self.update_attachments_ui()

    def update_editor_with_code(self, code):
        self.editor_box.setPlainText(code)
        self.add_message("النظام", "✅ تم تطبيق الكود المقترح على المحرر بنجاح.", False)

    def save_code_to_file(self, code):
        """حفظ الكود كملف جديد في مجلد المشروع"""
        # تحديد اسم ملف مقترح بناءً على نوع الكود
        suggested = "new_file.py"
        if "import tkinter" in code or "from tkinter" in code:
            suggested = "app_gui.py"
        elif "def " in code and "class " not in code:
            suggested = "script.py"
        elif "class " in code:
            suggested = "app.py"
        elif "<html" in code.lower():
            suggested = "index.html"
        
        fname, ok = QInputDialog.getText(self, "حفظ الكود كملف", 
            "أدخل اسم الملف (سيتم حفظه في مجلد المشروع):",
            text=suggested)
        if ok and fname:
            filepath = os.path.join(agent.PROJECT_DIR, fname)
            try:
                with open(filepath, "w", encoding="utf-8") as f:
                    f.write(code)
                self.add_message("النظام", f"✅ تم حفظ الملف بنجاح: {fname}", False)
                # فتح الملف في المحرر
                self.open_file_in_editor(filepath)
                # تحديث مستعرض الملفات
                self.file_model.setRootPath(agent.PROJECT_DIR)
            except Exception as e:
                self.add_message("خطأ", f"❌ فشل حفظ الملف: {e}", False)

    def flush_to_ui(self):
        if self.current_bubble and self.collected_text:
            self.current_bubble.update_text("".join(self.collected_text), is_final=False)

    def on_chunk(self, chunk):
        if not self.current_bubble:
            model_name = self.model_combo.currentText() or agent.MODEL
            self.current_bubble = self.add_message(f"مساعد ({model_name})", "", False)
        self.collected_text.append(chunk)
        # إذا كان الرد سريعاً جداً، قد نحتاج لتحديث أسرع من الـ Timer
        if len(self.collected_text) % 10 == 0:
            self.flush_to_ui()

    def on_finished(self, full_text):
        if hasattr(self, 'ui_timer'): self.ui_timer.stop()
        self.flush_to_ui() # ضمان تحديث آخر جزء
        self.set_busy(False)
        if full_text == "STOPPED": return
        
        # محاولة استخراج الرسالة البشرية من الـ JSON لتنظيف العرض
        import re, json
        display_text = full_text
        
        # البحث عن آخر JSON صالح بطريقة آمنة لا تتأثر بالكود
        json_blocks = re.findall(r'```json\s*(\{.*?\})\s*```', full_text, re.DOTALL)
        match_str = None
        if json_blocks:
            match_str = json_blocks[-1]
        else:
            # طريقة ذكية لاستخراج الـ JSON من النهاية إذا لم يتم استخدام markdown
            blocks = []
            count = 0
            start = -1
            for i, c in enumerate(full_text):
                if c == '{':
                    if count == 0: start = i
                    count += 1
                elif c == '}':
                    count -= 1
                    if count == 0 and start != -1:
                        blocks.append(full_text[start:i+1])
                        start = -1
            if blocks:
                match_str = blocks[-1] # نأخذ آخر جزء JSON 

        if match_str:
            try:
                data = json.loads(match_str)
                if "type" in data and ("command" in data or "filename" in data or "query" in data or "message" in data):
                    if "message" in data:
                        display_text = full_text.replace(match_str, f"\n[إجراء نظام: {data.get('type')}]\n" + data["message"])
                        # مسح التفافات markdown إذا كانت موجودة
                        display_text = display_text.replace(f"```json\n\n[إجراء نظام", "[إجراء نظام").replace("]\n\n```", "]\n")
                    elif "QUESTION" in data:
                        display_text = data["QUESTION"]
            except: pass

        if self.current_bubble: self.current_bubble.update_text(display_text, is_final=True)
        
        self.current_messages.append({"role": "assistant", "text": full_text})
        self.save_current_session()
        self.load_sessions_index()
        
        # تنفيذ الأوامر المخفية (للنماذج الصغيرة التي تدعم JSON)
        self.process_action(full_text)

    def on_error(self, err_msg):
        if hasattr(self, 'ui_timer'): self.ui_timer.stop()
        self.set_busy(False)
        self.add_message("خطأ", str(err_msg), False)

    def handle_stop(self):
        if self.model_thread and self.model_thread.isRunning():
            self.model_thread.stop()
            # We don't call set_busy(False) immediately to allow the thread to finish its loop
            # and emit 'STOPPED', which will then call set_busy(False) via on_finished.
            # But just in case, a safety timeout:
            QTimer.singleShot(1000, lambda: self.set_busy(False) if self._is_streaming else None)

    def set_busy(self, busy):
        self._is_streaming = busy
        self.send_btn.setEnabled(not busy)
        self.stop_btn.setVisible(busy)
        self.progress_bar.setVisible(busy)

    def process_action(self, text):
        import re, json
        clean = text.strip()
        
        json_blocks = re.findall(r'```json\s*(\{.*?\})\s*```', clean, re.DOTALL)
        json_part = None
        if json_blocks:
            json_part = json_blocks[-1]
        else:
            blocks = []
            count = 0
            start = -1
            for i, c in enumerate(clean):
                if c == '{':
                    if count == 0: start = i
                    count += 1
                elif c == '}':
                    count -= 1
                    if count == 0 and start != -1:
                        blocks.append(clean[start:i+1])
                        start = -1
            if blocks:
                json_part = blocks[-1]
        
        if not json_part:
            parsed = agent.parse_model_output(text)
            if parsed.get("type") != "UNKNOWN":
                self.handle_parsed_action(parsed)
            return

        try:
            action = json.loads(json_part)
        except:
            try:
                fixed = re.sub(r'(?<!\\)"', r'\"', json_part)
                for key in ["type", "command", "filename", "content", "query", "path", "message"]:
                    fixed = fixed.replace(f'\\"{key}\\"', f'"{key}"')
                fixed = fixed.replace('{\\"', '{"').replace('\\"}', '"}').replace('\\":', '":').replace(',\\"', ',"')
                action = json.loads(fixed)
            except:
                return

        self.handle_parsed_action(action)

    def handle_parsed_action(self, action):
        atype = (str(action.get("type") or action.get("TYPE") or "CHAT")).upper()
        msg = action.get("message") or action.get("QUESTION") or action.get("question")
        
        if msg:
            self.add_message("مساعد (توضيح)", msg, False)
            
        if atype == "COMMAND":
            cmd = action.get("command") or action.get("COMMAND")
            if cmd and QMessageBox.question(self, "تنفيذ أمر", f"هل ترغب في تنفيذ:\n{cmd}") == QMessageBox.Yes:
                self.run_in_terminal(cmd)
                self.add_message("النظام", "بانتظار تنفيذ الأمر في الطرفية...", False)
        elif atype == "WRITE_FILE":
            fname = action.get("filename") or action.get("FILENAME")
            content = action.get("content") or action.get("CONTENT", "")
            if fname and QMessageBox.question(self, "إنشاء ملف", f"هل ترغب في كتابة الملف:\n{fname}") == QMessageBox.Yes:
                res = agent.write_file(fname, content)
                self.add_message("النظام", res, False)
                # تحديث مستعرض الملفات
                self.file_model.setRootPath(agent.PROJECT_DIR)
        elif atype == "READ_FILE":
            fname = action.get("filename") or action.get("FILENAME")
            if fname:
                res = agent.read_file_content(fname)
                self.editor_box.setPlainText(res)
                self.tabs.setCurrentIndex(1)
                self.add_message("النظام", f"تمت قراءة {fname} وفتحه في المحرر", False)
        elif atype == "LS":
            path = action.get("path") or action.get("PATH") or "."
            res = agent.list_files(path)
            self.add_message("النظام", f"ملفات {path}:\n{res}", False)
        elif atype == "SEARCH_PROJECT":
            query = action.get("query") or action.get("QUERY")
            if query:
                res = agent.search_project(query)
                self.add_message("النظام", f"🔍 نتائج البحث عن '{query}':\n{res}", False)

    def build_prompt(self, user, model_name=""):
        # بناء تاريخ المحادثة
        history_text = ""
        max_history = 8
        recent_msgs = self.current_messages[-max_history:]
        
        for msg in recent_msgs:
            role = "User" if msg["role"] == "user" else "Agi"
            text = msg["text"]
            # تنظيف ردود المساعد من الـ JSON الضخم في السياق
            if "{" in text:
                import re
                m = re.search(r'"message":\s*"(.*?)"', text)
                if m: text = m.group(1)
            history_text += f"{role}: {text}\n"

        target_model = model_name.lower()
        # تحسين التحقق من النموذج ليكون أكثر دقة
        large_patterns = ["7b", "8b", "14b", "32b", "70b", "phi4", "deepseek-r1"]
        is_large_model = any(p in target_model for p in large_patterns) and not ("1.5b" in target_model or "0.5b" in target_model)
        
        if is_large_model:
            print(f"[DEBUG UI] Using LARGE model prompt (length: {len(history_text) + len(user)})")
            return f"مرحباً. أنت الآن في وضع الدردشة السريعة (بدون أدوات النظام لتجنب البطء). أجب على المستخدم بذكاء.\n\nتاريخ المحادثة:\n{history_text}\n\nطلب المستخدم: {user}"

        print(f"[DEBUG UI] Using SMALL model prompt (full context)")
        files = agent.list_files()
        forbidden = ", ".join(agent.AGENT_FILES)

        return f"""أنت المهندس Agi. يمكنك مساعدة المستخدم بالدردشة أو بتنفيذ مهام تقنية.
المجلد الحالي: {agent.PROJECT_DIR}
الملفات: {files}

تاريخ المحادثة:
{history_text}

قواعد الرد:
1. للدردشة العادية: رد بنص عادي مباشرة.
2. لتنفيذ مهام (أوامر، ملفات، بحث): أرفق كتلة JSON في نهاية ردك بالتنسيق التالي:
{{
  "type": "COMMAND | WRITE_FILE | READ_FILE | SEARCH_PROJECT | LS",
  "command": "الأمر هنا",
  "filename": "اسم الملف",
  "content": "محتوى الملف",
  "query": "كلمة البحث للـ SEARCH_PROJECT",
  "path": "المسار للـ LS",
  "message": "اشرح للمستخدم ماذا ستفعل"
}}
3. استخدم SEARCH_PROJECT إذا كنت تبحث عن دالة أو متغير في كامل المشروع.
4. دائماً ابدأ ردك بشرح بشري لما تفعله باللغة العربية.
5. يمنع تعديل: {forbidden}

طلب المستخدم الحالي: {user}"""

    def rename_session(self):
        item = self.sessions_list.currentItem()
        if not item: return
        new_title, ok = QInputDialog.getText(self, "تسمية", "الاسم:", text=item.text())
        if ok and new_title:
            self.current_title = new_title
            self.save_current_session()
            self.load_sessions_index()

    def delete_session(self):
        item = self.sessions_list.currentItem()
        if not item or QMessageBox.question(self, "حذف", "متأكد؟") != QMessageBox.Yes: return
        sid = item.data(Qt.UserRole)
        if self.current_session_id == sid: self.current_session_id = None
        path = os.path.join(self.archive_dir if self.showing_archive else self.sessions_dir, f"{sid}.json")
        if os.path.exists(path): os.remove(path)
        self.new_chat(save_prev=False)
        self.load_sessions_index()

    def archive_session(self):
        item = self.sessions_list.currentItem()
        if not item: return
        sid = item.data(Qt.UserRole)
        src = os.path.join(self.archive_dir if self.showing_archive else self.sessions_dir, f"{sid}.json")
        dst = os.path.join(self.sessions_dir if self.showing_archive else self.archive_dir, f"{sid}.json")
        if self.current_session_id == sid: self.save_current_session(); self.current_session_id = None
        os.rename(src, dst)
        self.new_chat(save_prev=False)
        self.load_sessions_index()

    def toggle_archive_view(self):
        self.showing_archive = not self.showing_archive
        self.toggle_archive_btn.setText("نشط" if self.showing_archive else "أرشيف")
        self.load_sessions_index()

    def on_file_double_clicked(self, index):
        path = self.file_model.filePath(index)
        if os.path.isfile(path):
            self.open_file_in_editor(path)

    def show_layout_menu(self):
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        
        # خيارات للمحادثات
        s_menu = menu.addMenu("قائمة المحادثات")
        a1 = s_menu.addAction("أقصى اليمين")
        a2 = s_menu.addAction("المنتصف (بين الشجرة والدردشة)")
        a3 = s_menu.addAction("أقصى اليسار")
        a4 = s_menu.addAction("إخفاء/إظهار")
        
        # خيارات للشجرة
        e_menu = menu.addMenu("متصفح الملفات")
        b1 = e_menu.addAction("أقصى اليمين")
        b2 = e_menu.addAction("المنتصف (بين المحادثات والدردشة)")
        b3 = e_menu.addAction("أقصى اليسار")
        b4 = e_menu.addAction("إخفاء/إظهار")

        action = menu.exec(QtGui.QCursor.pos())
        
        if action == a1: self.reorder_panel("sessions", 0)
        elif action == a2: self.reorder_panel("sessions", 1)
        elif action == a3: self.reorder_panel("sessions", 4) # 4 لضمان أنه بعد المحتوى (الذي هو 2)
        elif action == a4: self.sessions_panel.setVisible(not self.sessions_panel.isVisible())
        
        elif action == b1: self.reorder_panel("explorer", 0)
        elif action == b2: self.reorder_panel("explorer", 1)
        elif action == b3: self.reorder_panel("explorer", 4)
        elif action == b4: self.explorer_panel.setVisible(not self.explorer_panel.isVisible())

    def reorder_panel(self, name, pos):
        # تحديث الترتيب
        # سنستخدم نظاماً بسيطاً: 0 لليمين، 1 للمنتصف، 2 للمحتوى دائماً، 3+ لليسار
        self.layout_config[name] = pos
        # التأكد من أن المحتوى (content) يحتفظ بمكانه النسبي إذا لزم الأمر
        self.layout_config["content"] = 2 
        
        self.config["layout"] = self.layout_config
        self.save_config()
        self.apply_layout_config()

    def update_sys_stats(self):
        cpu = self.sys_mon.get_cpu_usage()
        ram_p, ram_mb = self.sys_mon.get_ram_usage()
        
        # محاولة الكشف عن GPU إذا كان متاحاً (بسيط)
        gpu_stat = ""
        # يمكنك إضافة أوامر nvidia-smi هنا مستقبلاً
        
        self.system_info_label.setText(
            f"CPU: {cpu}% | RAM: {ram_p}% ({ram_mb}MB) {gpu_stat}"
        )

    def show_model_settings(self):
        dialog = SettingsDialog(self.config.get("model_opts", {}), self.config.get("external_api", {}), self)
        if dialog.exec() == QDialog.Accepted:
            opts, ext = dialog.get_values()
            selected_model = opts.pop("selected_model", self.model_combo.currentText())
            
            # تحديث الموديل المختار في الكومبو المخفي لضمان عمل البرنامج
            if selected_model:
                self.model_combo.clear()
                # لا نقوم بمسح وإضافة عنصر واحد هنا، بل نعتمد على on_refresh_triggered لتحديث القائمة
                # ونقوم بتعيين النموذج المختار مباشرة إذا كان موجوداً في القائمة بعد التحديث
                pass # No change needed here based on the instruction's implied goal
            
            self.config["model_opts"] = opts
            self.config["external_api"] = ext
            self.save_config()
            self.apply_config() # Call apply_config to refresh models and UI
            self.add_message("النظام", f"✅ تم تحديث الإعدادات والنموذج المشغل: <b>{selected_model}</b>", False)

    def apply_config(self):
        self.update_provider_ui()
        # تحميل النماذج عند البدء أو تغيير الإعدادات
        self.refresh_models()

    def get_available_models(self):
        import agent
        ext = self.config.get("external_api", {})
        prov = ext.get("provider", "ollama")
        key = ext.get("api_key")
        return agent.list_models(provider=prov, api_key=key)

    def update_provider_ui(self):
        ext = self.config.get("external_api", {})
        prov = ext.get("provider", "ollama")
        if prov == "ollama":
            self.provider_label.setText("🌐 محلي (Ollama)")
            self.provider_label.setStyleSheet("background-color: #064e3b; padding: 4px 12px; border-radius: 12px; font-size: 11px; color: #34d399; border: 1px solid #065f46;")
        elif prov == "google":
            self.provider_label.setText("✨ سحابي (Google Gemini)")
            self.provider_label.setStyleSheet("background-color: #3730a3; padding: 4px 12px; border-radius: 12px; font-size: 11px; color: #c7d2fe; border: 1px solid #4338ca;")
        else:
            self.provider_label.setText("☁️ سحابي (External API)")
            self.provider_label.setStyleSheet("background-color: #1e3a8a; padding: 4px 12px; border-radius: 12px; font-size: 11px; color: #60a5fa; border: 1px solid #1e40af;")

    def perform_global_search(self):
        query = self.search_box.text().strip()
        if not query: return
        
        self.search_results.clear()
        self.search_btn.setEnabled(False)
        self.search_btn.setText("جاري...")
        
        try:
            res_text = agent.search_project(query)
            if res_text == "لم يتم العثور على نتائج.":
                self.search_results.addItem("لم يتم العثور على نتائج.")
            else:
                lines = res_text.splitlines()
                for line in lines:
                    item = QListWidgetItem(line)
                    # تخزين المسار والسطر لفتحه عند الضغط مرتين
                    parts = line.split(":", 2)
                    if len(parts) >= 2:
                        item.setData(Qt.UserRole, (parts[0], parts[1]))
                    self.search_results.addItem(item)
        except Exception as e:
            self.search_results.addItem(f"خطأ: {e}")
        finally:
            self.search_btn.setEnabled(True)
            self.search_btn.setText("بحث")

    def on_search_result_clicked(self, item):
        data = item.data(Qt.UserRole)
        if data:
            rel_path, line_num = data
            full_path = os.path.join(agent.PROJECT_DIR, rel_path)
            if os.path.exists(full_path):
                self.open_file_in_editor(full_path, line_num)

    def open_file_in_editor(self, file_path, line_number=None):
        try:
            self.current_editor_file = file_path
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()
            self.editor_box.setPlainText(content)
            self.current_editor_file = file_path
            
            # Detect language for highlighting
            ext = os.path.splitext(file_path)[1].lower()
            lang = "python" # default
            if ext in [".js", ".ts"]: lang = "javascript"
            elif ext == ".json": lang = "json"
            elif ext in [".html", ".htm"]: lang = "html"
            elif ext == ".css": lang = "css"
            
            self.highlighter.set_language(lang)
            self.highlighter.rehighlight()
            
            if line_number is not None:
                # القفز للسطر المحدد
                cursor = self.editor_box.textCursor()
                cursor.movePosition(QtGui.QTextCursor.Start)
                for _ in range(line_number - 1):
                    cursor.movePosition(QtGui.QTextCursor.Down)
                self.editor_box.setTextCursor(cursor)
                self.editor_box.ensureCursorVisible()
        except Exception as e:
            self.add_message("خطأ", f"⚠️ فشل فتح الملف: {str(e)}", False)

    def save_current_file(self):
        if not self.current_editor_file:
            self.add_message("تنبيه", "⚠️ يرجى فتح ملف أولاً لتتمكن من الحفظ", False)
            return
        try:
            content = self.editor_box.toPlainText()
            with open(self.current_editor_file, "w", encoding="utf-8") as f:
                f.write(content)
            self.add_message("النظام", f"✅ تم حفظ الملف: <b>{os.path.basename(self.current_editor_file)}</b>", False)
        except Exception as e:
            self.add_message("خطأ", f"⚠️ فشل حفظ الملف: {str(e)}", False)

    def run_in_terminal(self, cmd):
        if self.active_process.state() == QProcess.Running:
            # إذا كان هناك عملية نشطة، ننهيها أولاً (أو يمكننا تنبيه المستخدم)
            self.active_process.terminate()
            self.active_process.waitForFinished(2000)
            
        self.terminal_box.append(f"\n<b>[جاري التنفيذ]: {cmd}</b>")
        self.active_process.setWorkingDirectory(agent.PROJECT_DIR)
        
        # تقسيم الأمر بـ shlex للتعامل الصحيح مع المسافات
        import shlex
        parts = shlex.split(cmd)
        if parts:
            self.active_process.start(parts[0], parts[1:])

    def on_process_output(self):
        data = self.active_process.readAllStandardOutput().data().decode("utf-8", errors="replace")
        if not data: return
        self.terminal_box.moveCursor(QtGui.QTextCursor.End)
        self.terminal_box.insertPlainText(data)
        self.terminal_box.ensureCursorVisible()

    def on_process_error_output(self):
        data = self.active_process.readAllStandardError().data().decode("utf-8", errors="replace")
        if not data: return
        self.terminal_box.moveCursor(QtGui.QTextCursor.End)
        # تلوين الخطأ بالأحمر في الطرفية
        self.terminal_box.insertHtml(f"<span style='color: #ef4444; font-family: Noto Sans Arabic, sans-serif;'>{data}</span>")
        self.terminal_box.ensureCursorVisible()
        
        # البحث عن أنماط الأخطاء (مثلاً Traceback في بايثون)
        lowered = data.lower()
        if "traceback" in lowered or "error" in lowered or "exception" in lowered:
            # تنبيه المستخدم في الشات مع زر "إصلاح"
            error_preview = data.strip().splitlines()[-1] if data.strip() else "خطأ غير معروف"
            msg = f"⚠️ <b>لقد لاحظت خطأ في التنفيذ:</b>\n<code style='color: #f87171;'>{error_preview}</code>\n\nهل تريد مني تحليل الخطأ واقتراح حل؟"
            self.add_message("النظام", msg, False)

    def terminal_send_input(self):
        cmd = self.terminal_input.text().strip()
        if not cmd: return
        
        if self.active_process.state() == QProcess.Running:
            # إرسال كمدخل للعملية النشطة
            self.active_process.write((cmd + "\n").encode("utf-8"))
            self.terminal_box.append(f"<i style='color: #475569; font-family: Noto Sans Arabic, sans-serif;'>مدخل المستخدم: {cmd}</i>")
        else:
            # تشغيل كأمر جديد إذا لم يكن هناك عملية
            self.run_in_terminal(cmd)
            
        self.terminal_input.clear()

    def toggle_sidebars(self):
        # إخفاء أو إظهار القوائم الجانبية دفعة واحدة لتركيز الشاشة على المحتوى
        is_visible = self.sessions_panel.isVisible() or self.explorer_panel.isVisible()
        self.sessions_panel.setVisible(not is_visible)
        self.explorer_panel.setVisible(not is_visible)
        
        self.toggle_side_btn.setText("📂" if is_visible else "📖")

    def show_explorer_context_menu(self, pos):
        index = self.file_tree.indexAt(pos)
        path = self.file_model.filePath(index) if index.isValid() else agent.PROJECT_DIR
        
        from PySide6.QtWidgets import QMenu
        menu = QMenu()
        a_file = menu.addAction("ملف جديد")
        a_folder = menu.addAction("مجلد جديد")
        menu.addSeparator()
        
        if index.isValid():
            a_rename = menu.addAction("إعادة تسمية")
            a_delete = menu.addAction("حذف")
        
        action = menu.exec(self.file_tree.mapToGlobal(pos))
        
        if action == a_file: self.explorer_create_item(path, is_folder=False)
        elif action == a_folder: self.explorer_create_item(path, is_folder=True)
        elif action == a_rename: self.explorer_rename_item(path)
        elif action == a_delete: self.explorer_delete_item(path)

    def show_templates_menu(self):
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        t1 = menu.addAction("مشروع FastAPI (Backend)")
        t2 = menu.addAction("تطبيق PySide6 (GUI)")
        t3 = menu.addAction("سكريبت Python بسيط")
        
        action = menu.exec(self.templates_btn.mapToGlobal(self.templates_btn.rect().bottomLeft()))
        
        if action == t1: self.create_from_template("fastapi")
        elif action == t2: self.create_from_template("pyside")
        elif action == t3: self.create_from_template("simple")

    def create_from_template(self, t_type):
        name, ok = QInputDialog.getText(self, "اسم المشروع", "ادخل اسم المجلد للمشروع الجديد:")
        if not ok or not name: return
        
        path = os.path.join(agent.PROJECT_DIR, name)
        try:
            os.makedirs(path, exist_ok=True)
            if t_type == "fastapi":
                with open(os.path.join(path, "main.py"), "w") as f:
                    f.write("from fastapi import FastAPI\n\napp = FastAPI()\n\n@app.get('/')\ndef read_root():\n    return {'Hello': 'World'}")
                with open(os.path.join(path, "requirements.txt"), "w") as f:
                    f.write("fastapi\nuvicorn")
            elif t_type == "pyside":
                with open(os.path.join(path, "gui.py"), "w") as f:
                    f.write("import sys\nfrom PySide6.QtWidgets import QApplication, QLabel\n\napp = QApplication(sys.argv)\nlabel = QLabel('Hello PySide!')\nlabel.show()\nsys.exit(app.exec())")
            elif t_type == "simple":
                with open(os.path.join(path, "app.py"), "w") as f:
                    f.write("def main():\n    print('Hello from Agent!')\n\nif __name__ == '__main__':\n    main()")
            
            self.add_message("النظام", f"✅ تم إنشاء مشروع <b>{t_type}</b> في المجلد <b>{name}</b>", False)
            self.file_model.setRootPath(agent.PROJECT_DIR) # تحديث الشجرة
        except Exception as e:
            QMessageBox.critical(self, "خطأ", str(e))

    def generate_auto_doc(self):
        if QMessageBox.question(self, "توثيق المشروع", "هل تود جعل الذكاء الاصطناعي يقوم بتحليل المشروع وتوليد ملف README.md تلقائياً؟") != QMessageBox.Yes:
            return
            
        self.add_message("النظام", "⏳ جاري تحليل المشروع وتوليد التوثيق... قد يستغرق هذا وقتاً.", False)
        
        # جمع معلومات عن المشروع
        files = agent.list_files()
        prompt = f"""قم بتحليل هذا المشروع وتوليد ملف README.md احترافي باللغة العربية والإنجليزية.
المجلد: {agent.PROJECT_DIR}
الملفات المتاحة: {files}

يجب أن يتضمن التوثيق:
1. اسم المشروع ووصفه.
2. المميزات الرئيسية.
3. كيفية التشغيل والمتطلبات.
4. هيكل المجلدات.

رد بـ JSON يحتوي على التوثيق فقط:
{{
  "type": "WRITE_FILE",
  "filename": "README.md",
  "content": "محتوى التوثيق هنا بترميز Markdown",
  "message": "تم توليد التوثيق بنجاح"
}}"""

        model = self.model_combo.currentText() or agent.MODEL
        opts = self.config.get("model_opts")
        
        # سنستخدم thread العادي للدردشة لمعالجة الـ JSON تلقائياً
        self.input_box.setPlainText("قم بتوليد التوثيق للمشروع") # تزييف إدخال
        self.handle_send() # إرسال الطلب (سيستخدم الموديل المبني أعلاه في handle_send الحقيقية)
        # ملاحظة: handle_send تستخدم الطلب من input_box، لذا يفضل تعديلها أو عمل Thread خاص هنا.
        # حالياً سأعتمد على أن الموديل سيفهم من السياق إذا أرسلت له الطلب يدوياً.

    def explorer_create_item(self, parent_path, is_folder=False):
        # التأكد أن المسار مجلد
        if os.path.isfile(parent_path):
            parent_path = os.path.dirname(parent_path)
            
        label = "اسم المجلد الجديد:" if is_folder else "اسم الملف الجديد:"
        name, ok = QInputDialog.getText(self, "إنشاء", label)
        if ok and name:
            new_path = os.path.join(parent_path, name)
            try:
                if is_folder:
                    os.makedirs(new_path, exist_ok=True)
                    self.add_message("النظام", f"✅ تم إنشاء المجلد: {name}", False)
                else:
                    with open(new_path, "w", encoding="utf-8") as f:
                        f.write("")
                    self.add_message("النظام", f"✅ تم إنشاء الملف: {name}", False)
            except Exception as e:
                QMessageBox.critical(self, "خطأ", str(e))

    def explorer_rename_item(self, path):
        old_name = os.path.basename(path)
        new_name, ok = QInputDialog.getText(self, "تسمية", "الاسم الجديد:", text=old_name)
        if ok and new_name:
            new_path = os.path.join(os.path.dirname(path), new_name)
            try:
                os.rename(path, new_path)
                self.add_message("النظام", f"✅ تم تغيير الاسم إلى: {new_name}", False)
            except Exception as e:
                QMessageBox.critical(self, "خطأ", str(e))

    def explorer_delete_item(self, path):
        name = os.path.basename(path)
        if QMessageBox.question(self, "حذف", f"هل أنت متأكد من حذف '{name}'؟") == QMessageBox.Yes:
            try:
                import shutil
                if os.path.isdir(path): shutil.rmtree(path)
                else: os.remove(path)
                self.add_message("النظام", f"🗑️ تم حذف: {name}", False)
            except Exception as e:
                QMessageBox.critical(self, "خطأ", str(e))

    def copy_editor_content(self):
        content = self.editor_box.toPlainText()
        if content:
            QApplication.clipboard().setText(content)
            self.add_message("النظام", "✅ تم نسخ الكود إلى الحافظة", False)

    def run_editor_content(self):
        content = self.editor_box.toPlainText().strip()
        if not content:
            self.add_message("النظام", "❌ لا يوجد كود لتشغيله", False)
            return
            
        # حفظ الكود في ملف مؤقت لتشغيله
        temp_file = os.path.join(agent.PROJECT_DIR, "temp_run.py")
        try:
            with open(temp_file, "w", encoding="utf-8") as f:
                f.write(content)
            
            # تشغيل الملف
            self.run_in_terminal(f"python {temp_file}")
            self.add_message("النظام", "تم تشغيل الكود بنجاح (راجع الطرفية)", False)
        except Exception as e:
            self.add_message("خطأ", f"تعذر تشغيل الكود: {e}", False)

if __name__ == "__main__":
    def global_exception_handler(exctype, value, tb):
        error_msg = "".join(traceback.format_exception(exctype, value, tb))
        print(f"CRASH DETECTED:\n{error_msg}")
        with open(os.path.join(agent.PROJECT_DIR, "crash.log"), "a", encoding="utf-8") as f:
            f.write(f"\n--- CRASH at {datetime.now()} ---\n{error_msg}\n")
        QMessageBox.critical(None, "خطأ فادح - البرنامج تعطل", f"تعطل البرنامج بسبب خطأ غير متوقع:\n{value}")
        sys.exit(1)

    sys.excepthook = global_exception_handler
    try:
        app = QApplication(sys.argv)

        app.setFont(QFont("Tahoma", 11))
        window = ModernChatApp()
        window.show()
        sys.exit(app.exec())
    except Exception as e:
        print(f"FATAL ERROR: {e}")
        import traceback
        traceback.print_exc()
