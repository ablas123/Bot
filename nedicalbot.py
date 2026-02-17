import json
import logging
import sqlite3
from datetime import datetime
from uuid import uuid4
from typing import Optional, List, Dict, Any
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    filters,
    ContextTypes,
)

# ========================
# الإعدادات الأساسية
# ========================
TELEGRAM_TOKEN = "8212889235:AAEl20_n0SjtFmZPwUGxJkfw5S2GG3Cpwt8"
OWNER_ID = 248613544  # <--- تم تحديثه إلى معرفك

DATABASE = "hospital.db"
logging.basicConfig(level=logging.INFO)

# ========================
# قاعدة البيانات (نفس الكود السابق)
# ========================
def init_db():
    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()
    # جدول المرضى
    c.execute("""CREATE TABLE IF NOT EXISTS patients (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        patient_id TEXT UNIQUE,
        medical_record_number TEXT UNIQUE,
        name TEXT,
        dob TEXT,
        gender TEXT,
        phone TEXT,
        address TEXT,
        assigned_doctor INTEGER,
        created_at TEXT,
        created_by INTEGER,
        FOREIGN KEY(assigned_doctor) REFERENCES staff(user_id)
    )""")
    # جدول الزيارات
    c.execute("""CREATE TABLE IF NOT EXISTS visits (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        patient_id TEXT,
        visit_date TEXT,
        department TEXT,
        diagnosis TEXT,
        doctor_id INTEGER,
        notes TEXT,
        FOREIGN KEY(patient_id) REFERENCES patients(patient_id)
    )""")
    # جدول الملفات
    c.execute("""CREATE TABLE IF NOT EXISTS files (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        file_uuid TEXT UNIQUE,
        file_name TEXT,
        file_id TEXT,
        file_size INTEGER,
        mime_type TEXT,
        patient_id TEXT,
        visit_id INTEGER,
        uploaded_by INTEGER,
        upload_date TEXT,
        category TEXT,
        description TEXT,
        visibility TEXT DEFAULT 'private',
        FOREIGN KEY(patient_id) REFERENCES patients(patient_id),
        FOREIGN KEY(visit_id) REFERENCES visits(id)
    )""")
    # جدول الموظفين
    c.execute("""CREATE TABLE IF NOT EXISTS staff (
        user_id INTEGER PRIMARY KEY,
        role TEXT NOT NULL,
        department TEXT,
        full_name TEXT,
        phone TEXT,
        added_by INTEGER,
        added_at TEXT
    )""")
    conn.commit()
    conn.close()

def ensure_owner():
    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()
    c.execute("SELECT * FROM staff WHERE user_id = ?", (OWNER_ID,))
    if not c.fetchone():
        c.execute("""INSERT INTO staff (user_id, role, full_name, added_at)
                     VALUES (?, 'admin', 'Owner', ?)""",
                  (OWNER_ID, datetime.now().isoformat()))
        conn.commit()
    conn.close()

init_db()
ensure_owner()

# ========================
# دوال المساعدة (نفس الكود السابق)
# ========================
def get_staff(user_id: int) -> Optional[Dict[str, Any]]:
    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()
    c.execute("SELECT user_id, role, department, full_name FROM staff WHERE user_id = ?", (user_id,))
    row = c.fetchone()
    conn.close()
    if row:
        return {"user_id": row[0], "role": row[1], "department": row[2], "full_name": row[3]}
    return None

def is_admin(user_id: int) -> bool:
    staff = get_staff(user_id)
    return staff and staff["role"] == "admin"

def has_role(user_id: int, allowed_roles: List[str]) -> bool:
    staff = get_staff(user_id)
    if not staff:
        return False
    if staff["role"] == "admin":
        return True
    return staff["role"] in allowed_roles

def can_view_patient(user_id: int, patient_id: str) -> bool:
    staff = get_staff(user_id)
    if not staff:
        return False
    if staff["role"] == "admin":
        return True
    if staff["role"] == "doctor":
        conn = sqlite3.connect(DATABASE)
        c = conn.cursor()
        c.execute("SELECT assigned_doctor FROM patients WHERE patient_id = ?", (patient_id,))
        row = c.fetchone()
        conn.close()
        return row and row[0] == user_id
    return True

def can_view_file(user_id: int, file_info: Dict) -> bool:
    staff = get_staff(user_id)
    if not staff:
        return False
    if staff["role"] == "admin":
        return True
    if file_info.get("visibility") == "private":
        if staff["role"] == "doctor":
            return True
        return False
    category = file_info.get("category")
    if staff["role"] == "lab" and category == "lab":
        return True
    if staff["role"] == "pharmacy" and category == "prescription":
        return True
    if staff["role"] == "doctor" and category in ["xray", "clinical_photo", "other"]:
        return True
    if staff["role"] == "nurse" and category in ["clinical_photo", "other"]:
        return True
    return False

def add_patient(patient_id: str, medical_record: str, name: str, dob: str, gender: str,
                phone: str, address: str, assigned_doctor: int, created_by: int):
    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()
    c.execute("""INSERT INTO patients 
        (patient_id, medical_record_number, name, dob, gender, phone, address, assigned_doctor, created_at, created_by)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (patient_id, medical_record, name, dob, gender, phone, address, assigned_doctor,
         datetime.now().isoformat(), created_by))
    conn.commit()
    conn.close()

def search_patients(query: str, user_id: int = None) -> List[Dict]:
    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()
    staff = get_staff(user_id) if user_id else None
    if staff and staff["role"] == "doctor":
        c.execute("""SELECT patient_id, name, dob, phone FROM patients
                     WHERE assigned_doctor = ? AND (patient_id LIKE ? OR name LIKE ? OR phone LIKE ?)
                     ORDER BY name LIMIT 20""",
                  (user_id, f"%{query}%", f"%{query}%", f"%{query}%"))
    else:
        c.execute("""SELECT patient_id, name, dob, phone FROM patients
                     WHERE patient_id LIKE ? OR name LIKE ? OR phone LIKE ?
                     ORDER BY name LIMIT 20""",
                  (f"%{query}%", f"%{query}%", f"%{query}%"))
    rows = c.fetchall()
    conn.close()
    return [{"patient_id": r[0], "name": r[1], "dob": r[2], "phone": r[3]} for r in rows]

def get_patient(patient_id: str) -> Optional[Dict]:
    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()
    c.execute("SELECT * FROM patients WHERE patient_id = ?", (patient_id,))
    row = c.fetchone()
    conn.close()
    if row:
        return {
            "patient_id": row[1],
            "medical_record": row[2],
            "name": row[3],
            "dob": row[4],
            "gender": row[5],
            "phone": row[6],
            "address": row[7],
            "assigned_doctor": row[8],
            "created_at": row[9],
            "created_by": row[10]
        }
    return None

def get_doctors() -> List[Dict]:
    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()
    c.execute("SELECT user_id, full_name FROM staff WHERE role = 'doctor'")
    rows = c.fetchall()
    conn.close()
    return [{"user_id": r[0], "name": r[1]} for r in rows]

def get_patient_files(patient_id: str, user_id: int) -> List[Dict]:
    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()
    c.execute("""SELECT file_uuid, file_name, category, upload_date, description, visibility
                 FROM files WHERE patient_id = ? ORDER BY upload_date DESC""", (patient_id,))
    all_files = c.fetchall()
    conn.close()
    staff = get_staff(user_id)
    if not staff:
        return []
    if staff["role"] == "admin":
        return [{"uuid": r[0], "name": r[1], "cat": r[2], "date": r[3], "desc": r[4]} for r in all_files]
    result = []
    for r in all_files:
        file_info = {"uuid": r[0], "name": r[1], "category": r[2], "date": r[3], "desc": r[4], "visibility": r[5]}
        if can_view_file(user_id, file_info):
            if file_info["visibility"] == "private" and staff["role"] == "doctor":
                patient = get_patient(patient_id)
                if patient and patient["assigned_doctor"] == user_id:
                    result.append({"uuid": r[0], "name": r[1], "cat": r[2], "date": r[3], "desc": r[4]})
            elif file_info["visibility"] != "private":
                result.append({"uuid": r[0], "name": r[1], "cat": r[2], "date": r[3], "desc": r[4]})
    return result

def get_file_by_uuid(uuid: str) -> Optional[Dict]:
    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()
    c.execute("""SELECT file_uuid, file_name, file_id, category, description, patient_id, visibility
                 FROM files WHERE file_uuid = ?""", (uuid,))
    row = c.fetchone()
    conn.close()
    if row:
        return {
            "uuid": row[0],
            "name": row[1],
            "file_id": row[2],
            "category": row[3],
            "description": row[4],
            "patient_id": row[5],
            "visibility": row[6]
        }
    return None

def add_file(file_name: str, file_id: str, file_size: int, mime_type: str,
             patient_id: str, visit_id: Optional[int], uploaded_by: int,
             category: str, description: str, visibility: str = "private") -> str:
    file_uuid = str(uuid4())[:8]
    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()
    c.execute("""INSERT INTO files 
        (file_uuid, file_name, file_id, file_size, mime_type, patient_id, visit_id,
         uploaded_by, upload_date, category, description, visibility)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (file_uuid, file_name, file_id, file_size, mime_type, patient_id, visit_id,
         uploaded_by, datetime.now().isoformat(), category, description, visibility))
    conn.commit()
    conn.close()
    return file_uuid

def get_my_patients(doctor_id: int) -> List[Dict]:
    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()
    c.execute("""SELECT patient_id, name, dob, phone FROM patients
                 WHERE assigned_doctor = ? ORDER BY name""", (doctor_id,))
    rows = c.fetchall()
    conn.close()
    return [{"patient_id": r[0], "name": r[1], "dob": r[2], "phone": r[3]} for r in rows]

def get_stats() -> Dict:
    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM patients")
    patients = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM visits")
    visits = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM files")
    files = c.fetchone()[0]
    c.execute("SELECT role, COUNT(*) FROM staff GROUP BY role")
    staff_counts = dict(c.fetchall())
    conn.close()
    return {"patients": patients, "visits": visits, "files": files, "staff": staff_counts}

# ========================
# أوامر البوت (نفس الكود السابق)
# ========================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    staff = get_staff(user.id)
    if not staff:
        await update.message.reply_text("⛔ غير مصرح لك باستخدام هذا البوت. تواصل مع المدير.")
        return
    text = f"👋 مرحباً {staff['full_name']}!\nدورك: {staff['role']}\n\n"
    text += "الأوامر:\n"
    text += "/search [اسم/رقم] - بحث عن مريض\n"
    text += "/addpatient - إضافة مريض جديد\n"
    if staff["role"] == "doctor":
        text += "/mypatients - عرض مرضاي\n"
    if staff["role"] == "admin":
        text += "/stats - إحصائيات\n"
        text += "/staff - إدارة الموظفين\n"
    await update.message.reply_text(text)

async def search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    staff = get_staff(user.id)
    if not staff:
        return
    if not context.args:
        await update.message.reply_text("⚠️ استخدم: /search [اسم أو رقم المريض]")
        return
    query = " ".join(context.args)
    results = search_patients(query, user.id if staff["role"] == "doctor" else None)
    if not results:
        await update.message.reply_text("❌ لا توجد نتائج.")
        return
    keyboard = []
    for p in results:
        btn = InlineKeyboardButton(
            text=f"{p['name']} ({p['patient_id']})",
            callback_data=f"view_patient_{p['patient_id']}"
        )
        keyboard.append([btn])
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text("🔍 اختر مريضاً:", reply_markup=reply_markup)

async def my_patients(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    staff = get_staff(user.id)
    if not staff or staff["role"] != "doctor":
        await update.message.reply_text("⛔ هذا الأمر خاص بالأطباء.")
        return
    patients = get_my_patients(user.id)
    if not patients:
        await update.message.reply_text("📭 لا يوجد مرضى مسجلون لديك.")
        return
    text = "👨‍⚕️ **مرضاي:**\n"
    keyboard = []
    for p in patients:
        text += f"• {p['name']} ({p['patient_id']})\n"
        btn = InlineKeyboardButton(
            text=f"{p['name']}",
            callback_data=f"view_patient_{p['patient_id']}"
        )
        keyboard.append([btn])
    await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard))

async def add_patient_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not get_staff(user.id):
        return
    context.user_data["add_patient"] = {"step": "name"}
    await update.message.reply_text("أدخل اسم المريض الكامل:")

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    staff = get_staff(user.id)
    if not staff:
        return
    text = update.message.text

    if "add_patient" in context.user_data:
        data = context.user_data["add_patient"]
        step = data.get("step")
        if step == "name":
            data["name"] = text
            data["step"] = "medical_record"
            await update.message.reply_text("أدخل رقم الملف الطبي (معرف فريد):")
        elif step == "medical_record":
            data["medical_record"] = text
            data["step"] = "patient_id"
            await update.message.reply_text("أدخل رقم المريض (معرف فريد للبوت):")
        elif step == "patient_id":
            data["patient_id"] = text
            data["step"] = "dob"
            await update.message.reply_text("تاريخ الميلاد (YYYY-MM-DD):")
        elif step == "dob":
            data["dob"] = text
            data["step"] = "gender"
            await update.message.reply_text("الجنس (ذكر/أنثى):")
        elif step == "gender":
            data["gender"] = text
            data["step"] = "phone"
            await update.message.reply_text("رقم الهاتف:")
        elif step == "phone":
            data["phone"] = text
            data["step"] = "address"
            await update.message.reply_text("العنوان:")
        elif step == "address":
            data["address"] = text
            doctors = get_doctors()
            if not doctors:
                await update.message.reply_text("⚠️ لا يوجد أطباء بعد. أضف طبيباً أولاً باستخدام /addstaff.")
                del context.user_data["add_patient"]
                return
            keyboard = []
            for doc in doctors:
                btn = InlineKeyboardButton(
                    text=doc["name"],
                    callback_data=f"assign_doctor_{doc['user_id']}"
                )
                keyboard.append([btn])
            context.user_data["add_patient"] = data
            await update.message.reply_text(
                "اختر الطبيب المسؤول:",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
        return

    if "upload_file" in context.user_data:
        data = context.user_data["upload_file"]
        if data.get("step") == "description":
            data["description"] = text if text.lower() != "none" else ""
            data["step"] = "visibility"
            keyboard = [
                [InlineKeyboardButton("🔒 خاص (لطبيب فقط)", callback_data="set_visibility_private")],
                [InlineKeyboardButton("🔓 مشارك (حسب القسم)", callback_data="set_visibility_shared")]
            ]
            await update.message.reply_text(
                "اختر مستوى الرؤية للملف:",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
        return

    if "add_visit" in context.user_data:
        data = context.user_data["add_visit"]
        if data.get("step") == "dept":
            data["dept"] = text
            data["step"] = "diagnosis"
            await update.message.reply_text("أدخل التشخيص:")
        elif data.get("step") == "diagnosis":
            data["diagnosis"] = text
            data["step"] = "notes"
            await update.message.reply_text("أدخل ملاحظات (اختياري، أو اكتب 'none'):")
        elif data.get("step") == "notes":
            if text.lower() == "none":
                notes = ""
            else:
                notes = text
            patient_id = data["patient_id"]
            dept = data["dept"]
            diagnosis = data["diagnosis"]
            conn = sqlite3.connect(DATABASE)
            c = conn.cursor()
            c.execute("""INSERT INTO visits (patient_id, visit_date, department, diagnosis, doctor_id, notes)
                         VALUES (?, ?, ?, ?, ?, ?)""",
                      (patient_id, datetime.now().isoformat(), dept, diagnosis, user.id, notes))
            conn.commit()
            conn.close()
            del context.user_data["add_visit"]
            await update.message.reply_text("✅ تمت إضافة الزيارة بنجاح.")
        return

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    user = update.effective_user

    if data.startswith("view_patient_"):
        patient_id = data.replace("view_patient_", "")
        if not can_view_patient(user.id, patient_id):
            await query.edit_message_text("⛔ لا تملك صلاحية رؤية هذا المريض.")
            return
        patient = get_patient(patient_id)
        if not patient:
            await query.edit_message_text("❌ المريض غير موجود.")
            return
        text = f"👤 *{patient['name']}*\n"
        text += f"📁 ملف طبي: {patient['medical_record']}\n"
        text += f"🆔 {patient['patient_id']}\n"
        text += f"📅 {patient['dob']} | {patient['gender']}\n"
        text += f"📞 {patient['phone']}\n"
        text += f"🏠 {patient['address']}\n"
        keyboard = [
            [InlineKeyboardButton("📋 الزيارات", callback_data=f"visits_{patient_id}")],
            [InlineKeyboardButton("📁 الملفات", callback_data=f"files_{patient_id}")],
            [InlineKeyboardButton("➕ إضافة زيارة", callback_data=f"add_visit_{patient_id}")],
            [InlineKeyboardButton("📤 رفع ملف", callback_data=f"upload_file_{patient_id}")]
        ]
        await query.edit_message_text(
            text,
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="Markdown"
        )

    elif data.startswith("visits_"):
        patient_id = data.replace("visits_", "")
        if not can_view_patient(user.id, patient_id):
            await query.edit_message_text("⛔ لا تملك صلاحية رؤية هذا المريض.")
            return
        conn = sqlite3.connect(DATABASE)
        c = conn.cursor()
        c.execute("""SELECT visit_date, department, diagnosis, notes FROM visits
                     WHERE patient_id = ? ORDER BY visit_date DESC""", (patient_id,))
        rows = c.fetchall()
        conn.close()
        if not rows:
            await query.edit_message_text("لا توجد زيارات مسجلة.")
            return
        text = f"📋 زيارات المريض:\n"
        for r in rows:
            text += f"• {r[0]} - {r[1]}: {r[2][:50]}\n"
        await query.edit_message_text(text)

    elif data.startswith("files_"):
        patient_id = data.replace("files_", "")
        if not can_view_patient(user.id, patient_id):
            await query.edit_message_text("⛔ لا تملك صلاحية رؤية هذا المريض.")
            return
        files = get_patient_files(patient_id, user.id)
        if not files:
            await query.edit_message_text("لا توجد ملفات متاحة لك.")
            return
        keyboard = []
        for f in files:
            btn = InlineKeyboardButton(
                text=f"{f['name']} ({f['cat']})",
                callback_data=f"get_file_{f['uuid']}"
            )
            keyboard.append([btn])
        await query.edit_message_text(
            "📁 اختر ملفاً لتحميله:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif data.startswith("get_file_"):
        file_uuid = data.replace("get_file_", "")
        file_info = get_file_by_uuid(file_uuid)
        if not file_info:
            await query.edit_message_text("الملف غير موجود.")
            return
        if not can_view_file(user.id, file_info):
            await query.edit_message_text("⛔ لا تملك صلاحية تحميل هذا الملف.")
            return
        await query.message.reply_document(
            document=file_info["file_id"],
            filename=file_info["name"],
            caption=f"📄 {file_info['name']}\n{file_info['description']}"
        )
        await query.edit_message_text("تم إرسال الملف.")

    elif data.startswith("add_visit_"):
        patient_id = data.replace("add_visit_", "")
        if not can_view_patient(user.id, patient_id):
            await query.edit_message_text("⛔ لا تملك صلاحية إضافة زيارة لهذا المريض.")
            return
        context.user_data["add_visit"] = {"patient_id": patient_id, "step": "dept"}
        await query.edit_message_text("أدخل القسم (مثلاً: باطنة):")

    elif data.startswith("upload_file_"):
        patient_id = data.replace("upload_file_", "")
        if not can_view_patient(user.id, patient_id):
            await query.edit_message_text("⛔ لا تملك صلاحية رفع ملف لهذا المريض.")
            return
        context.user_data["upload_file"] = {"patient_id": patient_id, "step": "category"}
        keyboard = [
            [InlineKeyboardButton("أشعة", callback_data="set_category_xray")],
            [InlineKeyboardButton("تحليل", callback_data="set_category_lab")],
            [InlineKeyboardButton("وصفة", callback_data="set_category_prescription")],
            [InlineKeyboardButton("صورة سريرية", callback_data="set_category_clinical_photo")],
            [InlineKeyboardButton("أخرى", callback_data="set_category_other")]
        ]
        await query.edit_message_text(
            "اختر تصنيف الملف:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif data.startswith("set_category_"):
        category = data.replace("set_category_", "")
        if "upload_file" in context.user_data:
            context.user_data["upload_file"]["category"] = category
            context.user_data["upload_file"]["step"] = "description"
            await query.edit_message_text("أدخل وصفاً للملف (اختياري، أو اكتب 'none'):")

    elif data.startswith("set_visibility_"):
        visibility = data.replace("set_visibility_", "")
        if "upload_file" in context.user_data:
            context.user_data["upload_file"]["visibility"] = visibility
            context.user_data["upload_file"]["step"] = "waiting_file"
            await query.edit_message_text("الآن أرسل الملف (PDF، صورة، مستند...).")

    elif data.startswith("assign_doctor_"):
        doctor_id = int(data.replace("assign_doctor_", ""))
        if "add_patient" in context.user_data:
            data = context.user_data["add_patient"]
            add_patient(
                patient_id=data["patient_id"],
                medical_record=data["medical_record"],
                name=data["name"],
                dob=data["dob"],
                gender=data["gender"],
                phone=data["phone"],
                address=data["address"],
                assigned_doctor=doctor_id,
                created_by=user.id
            )
            del context.user_data["add_patient"]
            await query.edit_message_text(f"✅ تمت إضافة المريض {data['name']} بنجاح.")

async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not get_staff(user.id):
        return
    doc = update.message.document
    if "upload_file" not in context.user_data:
        await update.message.reply_text("⚠️ يرجى بدء عملية الرفع عبر اختيار مريض أولاً.")
        return
    data = context.user_data["upload_file"]
    if data.get("step") != "waiting_file":
        await update.message.reply_text("⚠️ يرجى إكمال الخطوات السابقة.")
        return
    patient_id = data["patient_id"]
    category = data["category"]
    description = data.get("description", "")
    visibility = data.get("visibility", "private")
    file_uuid = add_file(
        file_name=doc.file_name,
        file_id=doc.file_id,
        file_size=doc.file_size,
        mime_type=doc.mime_type,
        patient_id=patient_id,
        visit_id=None,
        uploaded_by=user.id,
        category=category,
        description=description,
        visibility=visibility
    )
    del context.user_data["upload_file"]
    await update.message.reply_text(f"✅ تم رفع الملف بنجاح. معرف الملف: `{file_uuid}`")

async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not get_staff(user.id):
        return
    photo = update.message.photo[-1]
    if "upload_file" not in context.user_data:
        await update.message.reply_text("⚠️ يرجى بدء عملية الرفع عبر اختيار مريض أولاً.")
        return
    data = context.user_data["upload_file"]
    if data.get("step") != "waiting_file":
        await update.message.reply_text("⚠️ يرجى إكمال الخطوات السابقة.")
        return
    patient_id = data["patient_id"]
    category = data.get("category", "clinical_photo")
    description = data.get("description", "")
    visibility = data.get("visibility", "private")
    file_name = f"photo_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"
    file_uuid = add_file(
        file_name=file_name,
        file_id=photo.file_id,
        file_size=photo.file_size,
        mime_type="image/jpeg",
        patient_id=patient_id,
        visit_id=None,
        uploaded_by=user.id,
        category=category,
        description=description,
        visibility=visibility
    )
    del context.user_data["upload_file"]
    await update.message.reply_text(f"✅ تم رفع الصورة بنجاح. معرف الملف: `{file_uuid}`")

async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_admin(user.id):
        await update.message.reply_text("⛔ هذا الأمر للمدير فقط.")
        return
    s = get_stats()
    text = f"📊 **إحصائيات النظام**\n"
    text += f"• المرضى: {s['patients']}\n"
    text += f"• الزيارات: {s['visits']}\n"
    text += f"• الملفات: {s['files']}\n"
    text += f"• الموظفين:\n"
    for role, count in s['staff'].items():
        text += f"  - {role}: {count}\n"
    await update.message.reply_text(text)

async def staff_management(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_admin(user.id):
        await update.message.reply_text("⛔ هذا الأمر للمدير فقط.")
        return
    await update.message.reply_text(
        "🔧 إدارة الموظفين:\n"
        "/addstaff [user_id] [role] [full_name] - إضافة موظف\n"
        "/removestaff [user_id] - حذف موظف\n"
        "/liststaff - عرض الموظفين\n"
        "الأدوار المتاحة: admin, doctor, lab, pharmacy, nurse, reception"
    )

async def add_staff(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_admin(user.id):
        return
    if len(context.args) < 3:
        await update.message.reply_text("⚠️ استخدم: /addstaff [user_id] [role] [full_name]")
        return
    try:
        target_id = int(context.args[0])
        role = context.args[1]
        full_name = " ".join(context.args[2:])
        allowed_roles = ["admin", "doctor", "lab", "pharmacy", "nurse", "reception"]
        if role not in allowed_roles:
            await update.message.reply_text(f"⚠️ الدور غير صالح. الأدوار: {', '.join(allowed_roles)}")
            return
        conn = sqlite3.connect(DATABASE)
        c = conn.cursor()
        c.execute("""INSERT OR REPLACE INTO staff (user_id, role, full_name, added_by, added_at)
                     VALUES (?, ?, ?, ?, ?)""",
                  (target_id, role, full_name, user.id, datetime.now().isoformat()))
        conn.commit()
        conn.close()
        await update.message.reply_text(f"✅ تمت إضافة {full_name} بدور {role}.")
    except ValueError:
        await update.message.reply_text("⚠️ user_id يجب أن يكون رقماً.")

async def list_staff(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_admin(user.id):
        return
    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()
    c.execute("SELECT user_id, role, full_name FROM staff ORDER BY role")
    rows = c.fetchall()
    conn.close()
    if not rows:
        await update.message.reply_text("لا يوجد موظفون بعد.")
        return
    text = "👥 **قائمة الموظفين**\n"
    for r in rows:
        text += f"• {r[2]} (ID: {r[0]}) - {r[1]}\n"
    await update.message.reply_text(text)

async def remove_staff(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_admin(user.id):
        return
    if not context.args:
        await update.message.reply_text("⚠️ استخدم: /removestaff [user_id]")
        return
    try:
        target_id = int(context.args[0])
        if target_id == OWNER_ID:
            await update.message.reply_text("⛔ لا يمكن حذف المالك.")
            return
        conn = sqlite3.connect(DATABASE)
        c = conn.cursor()
        c.execute("DELETE FROM staff WHERE user_id = ?", (target_id,))
        conn.commit()
        conn.close()
        await update.message.reply_text(f"✅ تم حذف المستخدم {target_id}.")
    except ValueError:
        await update.message.reply_text("⚠️ user_id يجب أن يكون رقماً.")

# ========================
# التشغيل الرئيسي
# ========================
def main():
    app = Application.builder().token(TELEGRAM_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("search", search))
    app.add_handler(CommandHandler("addpatient", add_patient_cmd))
    app.add_handler(CommandHandler("mypatients", my_patients))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CommandHandler("staff", staff_management))
    app.add_handler(CommandHandler("addstaff", add_staff))
    app.add_handler(CommandHandler("removestaff", remove_staff))
    app.add_handler(CommandHandler("liststaff", list_staff))

    app.add_handler(CallbackQueryHandler(button_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))

    print("✅ البوت الطبي المتطور يعمل...")
    app.run_polling()

if __name__ == "__main__":
    main()
