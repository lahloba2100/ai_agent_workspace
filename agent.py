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


def list_models(provider: str = "ollama", api_key: str | None = None) -> list:
    """إرجاع الموديلات المتاحة بناءً على المزود."""
    if provider == "google" and api_key:
        url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
        try:
            r = requests.get(url, timeout=10)
            r.raise_for_status()
            data = r.json()
            models = []
            for m in data.get("models", []):
                name = m.get("name", "").split("/")[-1]
                methods = m.get("supportedGenerationMethods", [])
                # إضافة الموديلات التي تدعم الإنتاج النصي الصريح أو التفاعلي
                if "generateContent" in methods or "bidiGenerateContent" in methods:
                    models.append(name)
            return sorted(list(set(models))) # نستخدم set لإزالة التكرار إن وجد
        except Exception as e:
            print(f"Error fetching Google models: {e}")
            return ["gemini-1.5-flash", "gemini-1.5-pro", "gemini-2.0-flash-exp"]

    if provider == "openai" and api_key:
        return ["gpt-4o-mini", "gpt-4o", "gpt-3.5-turbo"]

    # الافتراضي OLLAMA
    base = _ollama_base_url()
    url = f"{base}/api/tags"
    try:
        r = requests.get(url, timeout=5)
        r.raise_for_status()
        data = r.json() or {}
        return [m.get("name") for m in data.get("models", []) if m.get("name")]
    except: return []


def ask_model(prompt, model: str | None = None, json_mode: bool = False, options: dict | None = None, provider: str = "ollama", api_key: str | None = None, api_base: str | None = None):
    # خيار استخدام Gemini (Google)
    if provider == "google" and api_key:
        # تأكيد: يجب أن يكون الموديل متوافقاً مع جوجل
        gemini_model = model if (model and "gemini" in model.lower()) else "gemini-flash-latest"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{gemini_model}:generateContent?key={api_key}"
        headers = {'Content-Type': 'application/json'}
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": options.get("temperature", 0.2) if options else 0.2,
                "maxOutputTokens": options.get("num_ctx", 2048) if options else 2048
            }
        }
        if json_mode:
            payload["generationConfig"]["response_mime_type"] = "application/json"
        
        r = requests.post(url, headers=headers, json=payload)
        r.raise_for_status()
        res = r.json()
        return res['candidates'][0]['content']['parts'][0]['text']

    # خيار استخدام مزود خارجي (OpenAI API متوافق)
    if provider == "openai" and api_key:
        from openai import OpenAI
        client = OpenAI(api_key=api_key, base_url=api_base or "https://api.openai.com/v1")
        response = client.chat.completions.create(
            model=model or "gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            temperature=options.get("temperature", 0.2) if options else 0.2,
            response_format={"type": "json_object"} if json_mode else None
        )
        return response.choices[0].message.content

    # الوضع الافتراضي: Ollama
    if not model:
        model = MODEL

    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": options or {
            "temperature": 0.2,
            "num_ctx": 8192
        }
    }
    if json_mode:
        payload["format"] = "json"

    r = requests.post(OLLAMA_URL, json=payload)
    r.raise_for_status()
    return r.json()["response"]


def unload_model(model: str):
    """إخبار Ollama بتفريغ الموديل من الذاكرة فوراً."""
    base = _ollama_base_url()
    url = f"{base}/api/generate"
    payload = {"model": model, "keep_alive": 0}
    try:
        requests.post(url, json=payload, timeout=10)
        print(f"[Ollama] Unloaded: {model}")
    except:
        pass


def ask_model_stream(prompt, model: str | None = None, json_mode: bool = False, options: dict | None = None, provider: str = "ollama", api_key: str | None = None, api_base: str | None = None, images: list | None = None):
    """إرجاع أجزاء الرد تدريجيًا (chunks) من Ollama أو مزود خارجي مع دعم الصور."""
    
    # خيار استخدام Gemini (Google)
    if provider == "google" and api_key:
        # تأكيد: إذا كان الموديل المختار من Ollama نغيره لـ Flash تلقائياً
        gemini_model = model if (model and "gemini" in model.lower()) else "gemini-flash-latest"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{gemini_model}:streamGenerateContent?key={api_key}"
        headers = {'Content-Type': 'application/json'}
        parts = [{"text": prompt}]
        if images:
            for img in images:
                # img expected to be {"mime_type": "...", "data": "base64..."}
                parts.append({"inline_data": img})
        
        payload = {
            "contents": [{"parts": parts}]
        }
        try:
            with requests.post(url, headers=headers, json=payload, stream=True, timeout=30) as r:
                if r.status_code == 404:
                    yield f"❌ خطأ 404: النموذج '{gemini_model}' غير موجود أو مفتاحك لا يدعمه. يرجى اختيار 'gemini-1.5-flash' من الإعدادات."
                    return
                if r.status_code == 429:
                    yield "⚠️ تجاوزت حد الطلبات المسموح. انتظر 30 ثانية أو اختر 'gemini-1.5-flash' فهو الأسرع."
                    return
                r.raise_for_status()
                buffer = ""
                for chunk_raw in r.iter_content(chunk_size=None, decode_unicode=True):
                    if not chunk_raw: continue
                    buffer += chunk_raw
                    
                    while True:
                        start = buffer.find('{')
                        if start == -1:
                            if len(buffer) > 1000: buffer = "" 
                            break
                        
                        # تتبع الأقواس مع مراعاة السلاسل النصية والهروب (Escaping)
                        bracket_level = 0
                        in_string = False
                        escape = False
                        end_pos = -1
                        
                        for i in range(start, len(buffer)):
                            char = buffer[i]
                            if not in_string:
                                if char == '{': bracket_level += 1
                                elif char == '}':
                                    bracket_level -= 1
                                    if bracket_level == 0:
                                        end_pos = i + 1
                                        break
                                elif char == '"': in_string = True
                            else:
                                if escape: escape = False
                                elif char == '\\': escape = True
                                elif char == '"': in_string = False
                        
                        if end_pos != -1:
                            chunk_json = buffer[start:end_pos]
                            buffer = buffer[end_pos:]
                            try:
                                data = json.loads(chunk_json)
                                if 'candidates' in data and data['candidates']:
                                    cand = data['candidates'][0]
                                    # معالجة سبب التوقف إذا وجد
                                    if cand.get('finishReason') == 'SAFETY':
                                        yield "\n⚠️ [توقف الرد لأسباب تتعلق بالسلامة]"
                                        return
                                    
                                    if 'content' in cand and 'parts' in cand['content']:
                                        text = cand['content']['parts'][0].get('text', '')
                                        if text: yield text
                            except: continue
                        else:
                            # الكائن غير مكتمل في هذا الجزء من البيانات
                            break
        except Exception as e:
            yield f"\n⚠️ حدث خطأ في الاتصال: {str(e)}"
        return 

    if provider == "openai" and api_key:
        from openai import OpenAI
        client = OpenAI(api_key=api_key, base_url=api_base or "https://api.openai.com/v1")
        stream = client.chat.completions.create(
            model=model or "gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            temperature=options.get("temperature", 0.2) if options else 0.2,
            stream=True
        )
        for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content
        return

    if not model:
        model = MODEL

    base_options = {"temperature": 0.2, "num_ctx": 4096}
    if options:
        base_options.update(options)
    
    # حماية النظام من التجميد: وضع سقف للـ Context لمنع استخدام الـ Swap Memory
    if base_options.get("num_ctx", 4096) > 4096:
        base_options["num_ctx"] = 4096

    payload = {
        "model": model,
        "prompt": prompt,
        "stream": True,
        "keep_alive": 300, # إبقاء النموذج في الرام لمدة 5 دقائق بعد كل طلب
        "options": base_options
    }
    if json_mode:
        payload["format"] = "json"

    # timeout=None حتى ينتهي تحميل النموذج مهما استغرق
    try:
        with requests.post(OLLAMA_URL, json=payload, stream=True, timeout=(15, None)) as r:
            r.raise_for_status()
            has_data = False
            for line in r.iter_lines(decode_unicode=True):
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    if "error" in data:
                        yield f"❌ خطأ من Ollama: {data['error']}"
                        return
                    chunk = data.get("response") or ""
                    if chunk:
                        has_data = True
                        yield chunk
                    if data.get("done") is True:
                        break
                except:
                    continue
            
            if not has_data:
                yield "⚠️ تنبيه: استلمت رداً فارغاً من النموذج. قد يكون هذا بسبب استهلاك كامل موارد الجهاز (RAM/CPU)."





    except requests.exceptions.ConnectionError:
        print("[DEBUG agent] Connection Error")
        yield "❌ لم يتم الاتصال بـ Ollama. تأكد من تشغيله أولاً."
    except Exception as e:
        print(f"[DEBUG agent] General Error: {e}")
        yield f"❌ خطأ: {str(e)}"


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


def search_project(query):
    """البحث عن نص في كامل ملفات المشروع."""
    if not query: return "❌ استعلام فارغ"
    results = []
    try:
        for root, dirs, files in os.walk(PROJECT_DIR):
            dirs[:] = [d for d in dirs if not d.startswith('.') and d not in ['node_modules', '__pycache__', 'chat_sessions', '.venv']]
            for file in files:
                if file.endswith(('.py', '.md', '.txt', '.sh', '.json', '.html', '.css', '.js')):
                    path = os.path.join(root, file)
                    rel_path = os.path.relpath(path, PROJECT_DIR)
                    try:
                        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
                            for i, line in enumerate(f, 1):
                                if query.lower() in line.lower():
                                    results.append(f"{rel_path}:{i}: {line.strip()}")
                                    if len(results) > 50: break
                    except: pass
                if len(results) > 50: break
        return "\n".join(results) if results else "لم يتم العثور على نتائج."
    except Exception as e:
        return f"❌ خطأ في البحث: {e}"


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
