import os
import math
import threading
import telebot
from flask import Flask, request
from pykml import parser
from telebot.types import InlineKeyboardButton, InlineKeyboardMarkup
import json

# ====================================================================
#  ⚙️ إعدادات Webhook - (سيتم تعيين الرابط يدوياً بعد النشر الأول على Render)
# ====================================================================
# اتركه فارغاً. ستقوم بتعيين الويب هوك يدوياً بعد الحصول على الرابط العام من Render.
WEBHOOK_URL_BASE = "" 
WEBHOOK_URL_PATH = "/{}".format("8092728497:AAGw58Y6IPmmhL74iA0NMes2tkCFIvuSPAA")
PORT = int(os.environ.get('PORT', 5000))

TOKEN = "8092728497:AAGw58Y6IPmmhL74iA0NMes2tkCFIvuSPAA"
KML_DIR = "my.kml" # يجب التأكد أن هذا المجلد/الملف موجود في مشروعك
bot = telebot.TeleBot(TOKEN, parse_mode="Markdown")
app = Flask(__name__) # إنشاء تطبيق Flask
# ====================================================================

user_state = {}
user_messages = {}

start_keywords = ["ابدأ", "ابدا", "تشغيل"]

# ====== دوال مساعدة ======
def numeric_key(text: str) -> int:
    digits = "".join(ch for ch in text if ch.isdigit())
    return int(digits) if digits else 0

def read_kml(path):
    with open(path, "r", encoding="utf-8") as f:
        return parser.parse(f).getroot()

def haversine(lat1, lon1, lat2, lon2):
    R = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi, dlambda = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return R * (2 * math.atan2(math.sqrt(a), math.sqrt(1 - a)))

def reset_user(chat_id):
    user_state.pop(chat_id, None)
    try:
        kb = InlineKeyboardMarkup(row_width=1)
        kb.add(InlineKeyboardButton("⬆️ ابدأ البوت", callback_data="start_bot"))
        sent = bot.send_message(chat_id, "⏱️ تمت إعادة البوت للبداية تلقائيًا. اضغط على الزر للبدء:", reply_markup=kb)
        user_messages[chat_id] = [sent.message_id]
    except:
        pass

def schedule_reset(chat_id, seconds=120):
    timer = threading.Timer(seconds, reset_user, args=[chat_id])
    timer.start()

# ====== مسار Webhook لاستقبال التحديثات ======
@app.route(WEBHOOK_URL_PATH, methods=['POST'])
def webhook():
    if request.headers.get('content-type') == 'application/json':
        json_string = request.get_data().decode('utf-8')
        update = telebot.types.Update.de_json(json_string)
        bot.process_new_updates([update])
        return 'ok', 200
    else:
        # نقطة نهاية للتحقق من أن الخادم يعمل (Health Check)
        return 'ok', 200 

# ====== مسار إعداد Webhook ونقطة المراقبة (تم تعطيل set_webhook) ======
@app.route('/')
def setup_webhook_and_health_check():
    # لا نقوم بإعداد الـ Webhook هنا الآن، نتركه لـ Render.
    return 'Server is alive.', 200 
# ==========================================================


# ====== زر بدء تلقائي بالكلمات المفتاحية ======
@bot.message_handler(func=lambda m: any(word in m.text for word in start_keywords))
def show_start_button(msg):
    chat_id = msg.chat.id
    user_state[chat_id] = {}
    kb = InlineKeyboardMarkup(row_width=1)
    kb.add(InlineKeyboardButton("⬆️ ابدأ البوت", callback_data="start_bot"))
    sent = bot.send_message(chat_id, "👋 أهلاً! اضغط على الزر أدناه للبدء:", reply_markup=kb)
    user_messages[chat_id] = [sent.message_id]

@bot.callback_query_handler(func=lambda c: c.data == "start_bot")
def start_bot(call):
    chat_id = call.message.chat.id
    kb = InlineKeyboardMarkup(row_width=1)
    kb.add(InlineKeyboardButton("🔍 البحث عن FAT", callback_data="service_search_fat"))
    kb.add(InlineKeyboardButton("📍 إرسال الموقع لأقرب 3 FATs", callback_data="service_nearby"))
    bot.send_message(chat_id, "اختر الخدمة التي تريدها:", reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data.startswith("service_"))
def service_selected(call):
    chat_id = call.message.chat.id
    if call.data == "service_search_fat":
        user_state[chat_id] = {"service": "search_fat"}
        bot.send_message(chat_id, "📂 ارسل رقم الزون للبحث عنه:")
    elif call.data == "service_nearby":
        user_state[chat_id] = {"service": "nearby"}
        bot.send_message(chat_id, "📍 الرجاء إرسال موقعك لتحديد أقرب 3 FATs:")

# ====== قراءة FATs من KML مع دعم Point وPolygon ======
def read_fats_from_file(filename):
    # يُفترض أن my.kml هو مجلد، إذا كان ملف واحد يجب تعديل os.path.join
    path = os.path.join(KML_DIR, filename) 
    try:
        root = read_kml(path)
    except:
        return {}
    ns = {'kml': 'http://www.opengis.net/kml/2.2'}
    fats = {}
    for placemark in root.findall('.//kml:Placemark', ns):
        fat_id = "بدون اسم"
        for sd in placemark.findall('.//kml:SimpleData', ns):
            if sd.text and sd.attrib.get('name') == "FAT_ID":
                fat_id = sd.text.strip()

        # حاول قراءة Point
        coord_elem = placemark.find('.//kml:Point/kml:coordinates', ns)
        coord = None
        if coord_elem is not None and coord_elem.text:
            coord = coord_elem.text.strip()
        else:
            # إذا Point غير موجود، جرب Polygon وأحسب مركزه
            poly_elem = placemark.find('.//kml:Polygon/kml:outerBoundaryIs/kml:LinearRing/kml:coordinates', ns)
            if poly_elem is not None and poly_elem.text:
                coords_list = []
                for c in poly_elem.text.strip().split():
                    lon, lat, *_ = [x.strip() for x in c.split(',')]
                    coords_list.append((float(lat), float(lon)))
                if coords_list:
                    avg_lat = sum(p[0] for p in coords_list)/len(coords_list)
                    avg_lon = sum(p[1] for p in coords_list)/len(coords_list)
                    coord = f"{avg_lon},{avg_lat}"

        if coord:
            fats[fat_id] = coord
    return fats

# ====== إرسال الإحداثية مع زر المشاركة والدعاء ======
def send_coord(chat_id, fat_id, coord):
    lon, lat, *_ = [c.strip() for c in coord.split(',')]
    
    # رسالة الإحداثية مع Google Maps
    msg_text = f"📍 FAT {fat_id}:\nخط الطول: `{lon}`\nخط العرض: `{lat}`\n🗺️ [Google Maps](https://www.google.com/maps?q={lat},{lon})"
    
    # زر المشاركة
    kb = InlineKeyboardMarkup(row_width=1)
    kb.add(InlineKeyboardButton("📤 مشاركة الإحداثية", url=f"https://www.google.com/maps?q={lat},{lon}"))
    
    bot.send_message(chat_id, msg_text, parse_mode="Markdown", reply_markup=kb)
    
    # رسالة الدعاء
    bot.send_message(chat_id, "🕊️ ادعوا لأبي بالرحمة والمغفرة")
    
    schedule_reset(chat_id)

# ====== التعامل مع كتابة الزون والفات ======
@bot.message_handler(func=lambda m: True)
def handle_text(msg):
    chat_id = msg.chat.id
    text = msg.text.strip()
    state = user_state.get(chat_id, {})

    if state.get("service") != "search_fat":
        return

    if not state.get("zone_selected"):
        files = [f for f in os.listdir(KML_DIR) if f.lower().endswith(".kml")]
        matches = [f for f in files if str(numeric_key(text)) in str(numeric_key(f))]
        if not matches:
            bot.send_message(chat_id, "❌ لم يتم العثور على أي زون مطابق.")
            return
        if len(matches) == 1:
            filename = matches[0]
            fats = read_fats_from_file(filename)
            user_state[chat_id].update({"zone_selected": filename, "fats": fats})
            bot.send_message(chat_id, f"✅ تم اختيار الزون: {filename}\nالآن ارسل رقم FAT للبحث عنه:")
            return
        kb = InlineKeyboardMarkup(row_width=1)
        for f in matches:
            kb.add(InlineKeyboardButton(f, callback_data=f"select_zone::{f}"))
        bot.send_message(chat_id, "📂 اختر الزون الصحيح:", reply_markup=kb)
        return

    if state.get("zone_selected") and not state.get("fat_selected"):
        fats = state.get("fats", {})
        matches = [f for f in fats.keys() if str(numeric_key(text)) in str(numeric_key(f))]
        if not matches:
            bot.send_message(chat_id, "❌ لم يتم العثور على أي FAT مطابق.")
            return
        if len(matches) == 1:
            fat_id = matches[0]
            coord = fats[fat_id]
            send_coord(chat_id, fat_id, coord)
            return
        kb = InlineKeyboardMarkup(row_width=1)
        for f in matches:
            kb.add(InlineKeyboardButton(f, callback_data=f"select_fat::{f}"))
        bot.send_message(chat_id, "📍 اختر FAT الصحيح:", reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data.startswith("select_zone::"))
def zone_selected(call):
    chat_id = call.message.chat.id
    filename = call.data.split("::")[1]
    fats = read_fats_from_file(filename)
    user_state[chat_id].update({"zone_selected": filename, "fats": fats})
    bot.send_message(chat_id, f"✅ تم اختيار الزون: {filename}\nالآن ارسل رقم FAT للبحث عنه:")

@bot.callback_query_handler(func=lambda c: c.data.startswith("select_fat::"))
def fat_selected(call):
    chat_id = call.message.chat.id
    fat_id = call.data.split("::")[1]
    st = user_state.get(chat_id)
    if not st or "fats" not in st:
        bot.send_message(chat_id, "❌ حدث خطأ، يرجى إعادة المحاولة.")
        return
    coord = st["fats"].get(fat_id)
    if not coord:
        bot.send_message(chat_id, "❌ لم يتم العثور على الإحداثيات.")
        return
    send_coord(chat_id, fat_id, coord)

# ====== التعامل مع الموقع لأقرب 3 FATs ======
@bot.message_handler(content_types=['location'])
def handle_location(msg):
    chat_id = msg.chat.id
    state = user_state.get(chat_id)
    if not state or state.get("service") != "nearby":
        bot.send_message(chat_id, "❌ لم يتم اختيار خدمة البحث عن أقرب FATs، استخدم زر ابدأ للمتابعة.")
        return

    user_lat, user_lon = msg.location.latitude, msg.location.longitude
    points = []
    ns = {'kml': 'http://www.opengis.net/kml/2.2'}
    
    for filename in os.listdir(KML_DIR):
        if not filename.lower().endswith(".kml"):
            continue
        path = os.path.join(KML_DIR, filename)
        try:
            root = read_kml(path)
        except:
            continue
            
        for placemark in root.findall('.//kml:Placemark', ns):
            name = "غير معروف"
            for sd in placemark.findall('.//kml:SimpleData', ns):
                if sd.attrib.get('name') == "FAT_ID" and sd.text:
                    name = sd.text.strip()
            
            coord_elem = placemark.find('.//kml:Point/kml:coordinates', ns)
            coord = None
            if coord_elem is not None and coord_elem.text:
                coord = coord_elem.text.strip()
            else:
                poly_elem = placemark.find('.//kml:Polygon/kml:outerBoundaryIs/kml:LinearRing/kml:coordinates', ns)
                if poly_elem is not None and poly_elem.text:
                    coords_list = []
                    for c in poly_elem.text.strip().split():
                        lon, lat, *_ = [x.strip() for x in c.split(',')]
                        coords_list.append((float(lat), float(lon)))
                    if coords_list:
                        avg_lat = sum(p[0] for p in coords_list)/len(coords_list)
                        avg_lon = sum(p[1] for p in coords_list)/len(coords_list)
                        coord = f"{avg_lon},{avg_lat}"
            
            if coord:
                lon, lat, *_ = [c.strip() for c in coord.split(',')]
                lat, lon = float(lat), float(lon)
                dist = haversine(user_lat, user_lon, lat, lon)
                points.append((filename, name, lat, lon, dist))

    if not points:
        bot.send_message(chat_id, "❌ لم يتم العثور على أي نقاط في ملفات KML.")
        return
        
    points.sort(key=lambda x: x[4])
    top3 = points[:3]
    text = "📍 أقرب 3 نقاط من موقعك:\n\n"
    for i, (zone, name, lat, lon, dist) in enumerate(top3, 1):
        text += f"{i}. *{name}* — {dist:.2f} كم\n"
        text += f"📦 Zone: `{zone}`\n"
        text += f"🗺️ [Google Maps](https://www.google.com/maps?q={lat},{lon})\n\n"
        
    bot.send_message(chat_id, text, parse_mode="Markdown")
    
    # زر مشاركة لكل نقطة مع الدعاء
    for i, (zone, name, lat, lon, dist) in enumerate(top3, 1):
        kb = InlineKeyboardMarkup(row_width=1)
        kb.add(InlineKeyboardButton(f"📤 مشاركة {name}", url=f"https://www.google.com/maps?q={lat},{lon}"))
        bot.send_message(chat_id, "🕊️ ادعوا لأبي بالرحمة والمغفرة", reply_markup=kb)
    
    schedule_reset(chat_id)

# ====================================================================
#  تشغيل الخادم: لا يوجد app.run() هنا لتمكين Gunicorn
# ====================================================================
# تم ترك هذا الجزء فارغاً. Render سيقوم بتشغيل الكائن "app" باستخدام Gunicorn
# ====================================================================
