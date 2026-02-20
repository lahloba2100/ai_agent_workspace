import os
import subprocess
import requests
import shlex
import json

# ===== الإعدادات =====
# نستخدم المجلد الذي يحتوي على هذا الملف كمجلد للمشروع
PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL = "phi4-mini" # تأكد من تطابقه مع اسم المودل في Ollama

# ملفات النظام التي يمنع على المودل تعديلها
AGENT_FILES = ["agent.py", "ui.py", "main.py", "implementation_plan.md"]

ALLOWED_COMMANDS = ["ls", "pwd", "cat", "echo", "python", "touch"]

# =====================

def is_safe_path(path):
    real = os.path.realpath(path)
    return real.startswith(PROJECT_DIR)

def _ollama_base_url() -> str:
    # اشتقاق العنوان الأساسي من OLLAMA_URL لتجنب تكرار الإعدادات
    if "/api/" in OLLAMA_URL:
        return OLLAMA_URL.split("/api/", 1)[0]
    return OLLAMA_URL.rstrip("/")


def list_models() -> list:
    """إرجاع أسماء المودلات المتاحة من Ollama. في حال الفشل يرجع []."""
    base = _ollama_base_url()
    url = f"{base}/api/tags"
    try:
        r = requests.get(url, timeout=5)
        r.raise_for_status()
        data = r.json() or {}
        models = data.get("models") or []
        names = []
        for m in models:
            name = (m.get("name") or "").strip()
            if name:
                names.append(name)
        return names
    except Exception:
        return []


def ask_model(prompt, model: str | None = None, json_mode: bool = False):
    if not model:
        model = MODEL

    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0.2,
            "num_ctx": 8192
        }
    }
    if json_mode:
        payload["format"] = "json"

    r = requests.post(OLLAMA_URL, json=payload)
    return r.json()["response"]


def ask_model_stream(prompt, model: str | None = None, json_mode: bool = False):
    """إرجاع أجزاء الرد تدريجيًا (chunks) من Ollama.

    ملاحظة: هذا لا يُرجع النص النهائي دفعة واحدة، بل yield لقطع متتابعة.
    """
    if not model:
        model = MODEL

    payload = {
        "model": model,
        "prompt": prompt,
        "stream": True,
        "options": {
            "temperature": 0.2,
            "num_ctx": 8192
        }
    }
    if json_mode:
        payload["format"] = "json"

    with requests.post(OLLAMA_URL, json=payload, stream=True) as r:
        r.raise_for_status()
        for line in r.iter_lines(decode_unicode=True):
            if not line:
                continue
            try:
                data = json.loads(line)
            except Exception:
                continue

            chunk = data.get("response") or ""
            if chunk:
                yield chunk
            if data.get("done") is True:
                break


def clean_command(cmd: str) -> str:
    # خذ أول سطر فقط
    cmd = cmd.strip().splitlines()[0]

    # احذف أي شرح عربي أو إنجليزي بعد الأمر
    for stop in ["#", "(", "؛"]:
        if stop in cmd:
            cmd = cmd.split(stop)[0].strip()

    return cmd.strip()


def safe_run(command):
    command = clean_command(command)
    try:
        parts = shlex.split(command)
    except ValueError:
        return "❌ صيغة الأمر غير صحيحة"

    if not parts:
        return "❌ أمر فارغ"

    # منع النجوم والبايب للسلامة
    forbidden = ["*", "|", "&&", ";", ">", "<", "`", "$", "\n"]
    if any(x in command for x in forbidden):
        return "❌ الأمر يحتوي رموز غير مسموحة"

    if parts[0] not in ALLOWED_COMMANDS:
        return "❌ الأمر غير مسموح"

    # إذا كان الأمر هو python، نقوم بتشغيله في نافذة طرفية مستقلة لأنه تفاعلي
    if parts[0] == "python":
        terminal_emulators = [
            ["gnome-terminal", "--", "python3"],
            ["xterm", "-hold", "-e", "python3"],
            ["konsole", "-e", "python3"],
            ["xfce4-terminal", "-e", "python3"],
            ["kitty", "python3"],
            ["alacritty", "-e", "python3"]
        ]
        
        script_args = parts[1:]
        
        for term in terminal_emulators:
            try:
                cmd_to_run = term + script_args
                subprocess.Popen(cmd_to_run, cwd=PROJECT_DIR)
                return f"✅ تم تشغيل البرنامج في نافذة {term[0]} مستقلة."
            except FileNotFoundError:
                continue
            except Exception:
                continue
        
        # إذا فشلنا في العثور على محاكي طرفية، نزيد المهلة للأمر العادي
        timeout_val = 300 # 5 دقائق للأوامر التفاعلية
    else:
        timeout_val = 60

    try:
        result = subprocess.run(
            parts,
            shell=False,
            cwd=PROJECT_DIR,
            capture_output=True,
            text=True,
            timeout=timeout_val,
        )
        return result.stdout + result.stderr
    except Exception as e:
        return f"❌ خطأ: {e}"


def read_file_content(filename):
    filepath = os.path.join(PROJECT_DIR, filename)
    if not is_safe_path(filepath):
        return "❌ هذا الملف خارج مجلد المشروع"
    if not os.path.exists(filepath):
        return "❌ الملف غير موجود"
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            return f.read()
    except Exception as e:
        return f"❌ خطأ في القراءة: {e}"


def list_files(path="."):
    target_path = os.path.join(PROJECT_DIR, path)
    if not is_safe_path(target_path):
        return "❌ المسار خارج مجلد المشروع"
    try:
        items = os.listdir(target_path)
        return "\n".join(items)
    except Exception as e:
        return f"❌ خطأ: {e}"


def parse_model_output(text: str):
    text = (text or "").strip()
    if not text:
        return {"type": "UNKNOWN", "raw": ""}

    lines_all = [ln.rstrip("\r") for ln in text.splitlines()]

    def _norm(s: str) -> str:
        return (s or "").strip().upper()

    # قبول صيغ TYPE: X أو X مباشرة (بدون TYPE)
    def _detect_action_type_from_line(ln: str) -> str | None:
        s = (ln or "").strip()
        su = s.upper()

        # دعم TYPE بلغات/أشكال أخرى
        if su.startswith("TYPE:") or s.startswith("タイプ:") or s.startswith("نوع:"):
            rest = s.split(":", 1)[1].strip()
            if not rest:
                return None
            # قد يأتي payload في نفس السطر: TYPE: COMMAND python sum.py
            t = rest.split(None, 1)[0].strip().upper()
            if t in {"COMMAND", "WRITE_FILE", "READ_FILE", "LS", "ASK"}:
                return t
            return t or None

        bare = su.replace(":", "").strip()
        if bare in {"COMMAND", "WRITE_FILE", "READ_FILE", "LS", "ASK"}:
            return bare

        # صيغ بدون نقطتين
        if s.strip() in {"タイプ", "TYPE", "نوع"}:
            return None
        return None

    # تحديد بداية أول إجراء في النص
    start_idx = 0
    action_type = _detect_action_type_from_line(lines_all[0])
    if not action_type:
        for i, ln in enumerate(lines_all):
            t = _detect_action_type_from_line(ln)
            if t:
                start_idx = i
                action_type = t
                break
    if not action_type:
        return {"type": "UNKNOWN", "raw": text}

    # تحديد نهاية أول إجراء: عند بداية TYPE/أكشن آخر
    end_idx = len(lines_all)
    for j in range(start_idx + 1, len(lines_all)):
        t2 = _detect_action_type_from_line(lines_all[j])
        if t2 and t2 != action_type:
            end_idx = j
            break

    block_lines = lines_all[start_idx:end_idx]
    # إزالة سطر الهيدر من البلوك (TYPE: ... أو WRITE_FILE ...)
    header = block_lines[0].strip()
    lines = block_lines
    if _detect_action_type_from_line(header):
        lines = block_lines
    # raw ينبغي أن يعكس فقط الإجراء الأول لتجنب خلط المحتوى
    raw_block = "\n".join(block_lines).strip()
    data = {"type": action_type, "raw": raw_block}

    def inline_payload_from_header(expected_type: str) -> str:
        """بعض المودلات تضع قيمة الحقل في نفس سطر TYPE مثل: TYPE: COMMAND python a.py"""
        h = (header or "").strip()
        if not h:
            return ""

        # TYPE: COMMAND python sum.py
        if h.upper().startswith("TYPE:"):
            rest = h.split(":", 1)[1].strip()
            if not rest:
                return ""
            parts = rest.split(None, 1)
            if not parts:
                return ""
            t = parts[0].strip().upper()
            payload = parts[1].strip() if len(parts) > 1 else ""
            return payload if t == expected_type.upper() else ""

        # COMMAND python sum.py
        parts = h.split(None, 1)
        if not parts:
            return ""
        t = parts[0].strip().upper().replace(":", "")
        payload = parts[1].strip() if len(parts) > 1 else ""
        return payload if t == expected_type.upper() else ""

    def get_field(*prefixes: str) -> str:
        wanted = [p.strip() for p in prefixes if p and p.strip()]
        for ln in lines[1:]:
            s = ln.strip()
            su = s.upper()
            for p in wanted:
                pu = p.upper()
                if su.startswith(pu) or s.startswith(p):
                    if ":" in ln:
                        return ln.split(":", 1)[1].strip()
                    # في حال كانت الصيغة بدون نقطتين
                    return s[len(p):].strip()
        return ""

    def first_nonempty_after_header() -> str:
        for ln in lines[1:]:
            s = ln.strip()
            if not s or s.upper().startswith("TYPE:"):
                continue
            return s
        return ""

    if action_type == "COMMAND":
        cmd = get_field("COMMAND:", "العمل:", "الأمر:", "امر:")
        if not cmd:
            cmd = inline_payload_from_header("COMMAND")
        if not cmd:
            cmd = first_nonempty_after_header()
        data["command"] = cmd
    elif action_type == "WRITE_FILE":
        filename = get_field("FILENAME:", "اسم الملف:", "الملف:")
        if not filename:
            for ln in lines[1:]:
                s = ln.strip()
                if s.upper().startswith("CONTENT") or s.upper().startswith("QUESTION") or s.upper().startswith("COMMAND"):
                    break
                if s and not s.upper().startswith("TYPE:") and ":" not in s:
                    filename = s
                    break
        data["filename"] = filename
        content = get_field("CONTENT:", "المحتوى:")
        if content:
            data["content"] = content
        else:
            content_start = None
            for i, ln in enumerate(lines):
                if ln.strip().upper() == "CONTENT:":
                    content_start = i + 1
                    break
            if content_start is None:
                data["content"] = ""
            else:
                # اقطع المحتوى عند بداية أي إجراء جديد داخل نفس الرد (مثل LS/READ_FILE...)
                content_lines = []
                for ln in lines[content_start:]:
                    if _detect_action_type_from_line(ln):
                        break
                    content_lines.append(ln)
                data["content"] = "\n".join(content_lines)
    elif action_type == "READ_FILE":
        fname = get_field("FILENAME:", "اسم الملف:", "الملف:")
        if not fname:
            fname = first_nonempty_after_header()
        data["filename"] = fname
    elif action_type == "LS":
        path = get_field("PATH:", "المسار:")
        if not path:
            # إذا لم يوجد PATH، نفترض المجلد الحالي أو أول سطر غير فارغ
            path = first_nonempty_after_header() or "."
        data["path"] = path
    elif action_type == "ASK":
        q = get_field("QUESTION:", "السؤال:")
        if not q:
            q = first_nonempty_after_header()
        data["question"] = q

    return data


def write_file(filename, content):
    blocked = {"agent.py", "main.py", "ui.py"}
    if os.path.basename(filename) in blocked:
        return "❌ غير مسموح بالكتابة فوق ملفات التشغيل الأساسية"

    # تنظيف markdown code fences إذا وجدت
    lines = content.strip().splitlines()
    if lines and lines[0].strip().startswith("```"):
        # إزالة أول سطر (البداية) وآخر سطر (النهاية) إذا كان ينتهي بـ ```
        content_lines = lines[1:]
        if content_lines and content_lines[-1].strip() == "```":
            content_lines = content_lines[:-1]
        content = "\n".join(content_lines).strip()

    filepath = os.path.join(PROJECT_DIR, filename)
    if not is_safe_path(filepath):
        return "❌ هذا الملف خارج مجلد المشروع"
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(content)
    return f"✅ تم كتابة {filename}"

def main():
    print("🤖 Agent ready (project folder only)")
    while True:
        try:
            user = input("\n🧑 أنت: ")
        except EOFError:
            print("\n👋 تم إنهاء الجلسة")
            break

        full_prompt = f"""أنت مساعد عربي يعمل على الكمبيوتر داخل مجلد مشروع واحد فقط.

المطلوب: اختر نوع إجراء واحد فقط، واكتب المخرجات بصيغة واضحة بدون JSON وبدون شرح إضافي.

قواعد مهمة:
- إذا كان الطلب واضحًا مثل "اكتب ملف [اسم] بداخله [محتوى]" أو "أنشئ ملف [اسم] يحتوي على [محتوى]"، استخدم TYPE: WRITE_FILE مباشرة دون ASK.
- استخدم TYPE: ASK فقط إذا كان الطلب غامضًا أو غير محدد (مثل عدم ذكر اسم الملف أو المحتوى).

الأنواع المسموحة:
1) TYPE: COMMAND
   COMMAND: <أمر واحد فقط من القائمة المسموحة>

2) TYPE: WRITE_FILE
   FILENAME: <اسم ملف داخل مجلد المشروع>
   CONTENT: <المحتوى بالكامل>

3) TYPE: READ_FILE
   FILENAME: <اسم ملف لقراءة محتواه>

4) TYPE: LS
   PATH: <المسار، افتراضيًا .>

5) TYPE: ASK
   QUESTION: <سؤال واحد لتوضيح المطلوب إذا لزم الأمر>

قيود صارمة:
- الأوامر المسموحة فقط: {', '.join(ALLOWED_COMMANDS)}
- لا تستخدم bash ولا تكتب أكثر من أمر.
- لا تكتب أي نص خارج الصيغة أعلاه.

طلب المستخدم: {user}
"""






        model_text = ask_model(full_prompt).strip()
        action = parse_model_output(model_text)
        print(f"\n🧠 اقتراح المساعد:\n{model_text}")

        if action.get("type") == "ASK":
            q = action.get("question") or "هل يمكنك توضيح طلبك؟"
            print(f"\n❓ سؤال:\n{q}")
            continue

        confirm = input("تنفيذ؟ (y/n): ")
        if confirm.lower() != "y":
            continue

        if action.get("type") == "COMMAND":
            output = safe_run(action.get("command", ""))
            print("\n📤 النتيجة:\n", output)
        elif action.get("type") == "WRITE_FILE":
            filename = (action.get("filename") or "").strip()
            content = action.get("content") or ""
            if not filename:
                print("\n❌ لم يتم تحديد اسم الملف")
                continue
            result = write_file(filename, content)
            print("\n📤 النتيجة:\n", result)
        else:
            print("\n❌ صيغة مخرجات غير مفهومة")

if __name__ == "__main__":
    main()
