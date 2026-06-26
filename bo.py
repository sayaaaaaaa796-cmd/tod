import os
import requests
import logging
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    filters,
    ConversationHandler,
    ContextTypes
)

# --- CONFIGURATION & LOGGING ---
logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)

# Token & API Key Konfigurasi
SIMURU_API_KEY = os.getenv("SIMURU_API_KEY", "UOBiDKc3YbGbterRLslZeKYkcpaCJLktTzQUf4jA")
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "8534324727:AAGGapB60cgFANDqGW7XEX4AjvKH11_dDb8")

# --- STATES DEFINITION ---
(
    MAIN_MENU,
    OTP_SELECT_SERVICE,
    OTP_SELECT_COUNTRY,
    SMM_SELECT_SERVICE,
    SMM_TARGET,
    SMM_QTY,
    DEP_SELECT_METHOD,
    DEP_AMOUNT,
    CANCEL_ORDER_ID,
    EMAIL_MENU,
    EMAIL_LIST,
    EMAIL_QTY
) = range(12)

# --- SIMURU API IMPLEMENTATION ---
class SimuruAPI:
    def __init__(self, api_key):
        self.base_url = "https://simuru.com/api"
        self.api_key = api_key

    def _request(self, endpoint, params=None):
        if params is None: params = {}
        params["apikey"] = self.api_key
        try:
            url = f"{self.base_url.rstrip('/')}/{endpoint.lstrip('/')}"
            res = requests.get(url, params=params, timeout=15)
            if not res.text.strip():
                return {"success": False, "message": "Respon kosong dari server.", "data": None}
            return res.json()
        except ValueError:
            return {"success": False, "message": "Server sedang overload/maintenance.", "data": None}
        except Exception as e:
            return {"success": False, "message": f"Koneksi Gagal: {str(e)}", "data": None}

    def get_balance(self): return self._request("balance")
    def get_services(self): return self._request("services")
    def get_countries(self, service_id=None): 
        return self._request("countries", {"service_id": service_id} if service_id else {})
    def get_smm_services(self): return self._request("smm/services")
    def get_deposit_methods(self): return self._request("deposit/methods")
    def get_history(self): return self._request("orders-history", {"limit": 10})
    
    def get_email_buy_services(self): return self._request("email/services")
    def get_email_rent_services(self): return self._request("email/rentals")
    def buy_email(self, service_id, qty): return self._request("email/buy", {"service_id": service_id, "quantity": qty})

    def buy_otp(self, service_id, country_id): return self._request("order/create", {"service_id": service_id, "country_id": country_id})
    def check_order(self, order_id): return self._request("orders/active/detail", {"order_id": order_id})
    def finish_order(self, order_id): return self._request("order/finish", {"order_id": order_id})
    def cancel_order(self, order_id): return self._request("order/cancel", {"order_id": order_id})
    def order_smm(self, service_id, target, qty): return self._request("smm/order/create", {"service_id": service_id, "target": target, "quantity": qty})
    def create_deposit(self, amount, method): return self._request("deposit/create", {"amount": amount, "method": method})

api = SimuruAPI(SIMURU_API_KEY)

# --- HELPER: PEMBUAT TOMBOL DINAMIS (SMART PARSING) ---
def build_dynamic_keyboard(data, prefix, back_callback='go_home'):
    kb = []
    row = []
    
    if isinstance(data, dict):
        parsed_data = []
        for k, v in data.items():
            if isinstance(v, dict):
                v['id'] = v.get('id', k)
                parsed_data.append(v)
            else:
                parsed_data.append({"id": k, "name": v})
        data = parsed_data
    elif not isinstance(data, list):
        data = []

    for item in data[:80]: 
        item_id = str(item.get('id', item.get('service', item.get('code', ''))))[:30]
        item_name = item.get('name') or item.get('service_name') or item.get('service') or item.get('app') or item.get('title') or str(item_id)
        item_name = str(item_name)
        
        if 'price' in item: 
            item_name = f"{item_name} (Rp {item['price']})"
        elif 'rate' in item:
            item_name = f"{item_name} (Rp {item['rate']})"
            
        row.append(InlineKeyboardButton(item_name, callback_data=f"{prefix}_{item_id}"))
        if len(row) == 2:
            kb.append(row)
            row = []
            
    if row: kb.append(row)
    kb.append([InlineKeyboardButton("« Kembali Utama", callback_data=back_callback)])
    return InlineKeyboardMarkup(kb)

# --- ROUTER UTAMA (FULL PANEL GRID) ---
def get_main_menu_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("➡️ Buka Aplikasi", callback_data='menu_buka_app')],
        [InlineKeyboardButton("📱 Order Nokos", callback_data='menu_otp'), InlineKeyboardButton("🔑 Sewa Nomor", callback_data='menu_sewa')],
        [InlineKeyboardButton("🚀 SMM Booster", callback_data='menu_smm'), InlineKeyboardButton("📧 Beli/Sewa Email", callback_data='menu_email')],
        [InlineKeyboardButton("💸 Refund", callback_data='menu_refund'), InlineKeyboardButton("💰 Saldo", callback_data='menu_saldo')],
        [InlineKeyboardButton("💳 Deposit", callback_data='menu_dep'), InlineKeyboardButton("📦 Histori Order", callback_data='menu_riwayat')],
        [InlineKeyboardButton("🧾 Histori Deposit", callback_data='menu_hist_dep'), InlineKeyboardButton("👥 Referral", callback_data='menu_ref')],
        [InlineKeyboardButton("🏆 Leaderboard", callback_data='menu_lb'), InlineKeyboardButton("🎁 Bonus Channel", callback_data='menu_bonus')],
        [InlineKeyboardButton("📖 Tutorial", callback_data='menu_tut'), InlineKeyboardButton("🏪 Reseller", callback_data='menu_reseller')],
        [InlineKeyboardButton("📞 Bantuan", callback_data='menu_help')]
    ])

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if 'limit' not in context.user_data:
        context.user_data['limit'] = 5  # Otomatis memberikan bonus 5 limit penggunaan untuk pengguna baru
    
    b_res = api.get_balance()
    saldo = f"{b_res.get('data', {}).get('balance', 0):,}" if b_res.get("success") else "0"
    limit_user = context.user_data.get('limit', 0)
    
    text = f"🛡️ **FIX MERAH AUTOMATION**\n💳 Saldo Anda: `Rp {saldo}`\n🎁 Sisa Limit: `{limit_user}`\n\nSilakan pilih menu transaksi di bawah ini:"
    
    if update.callback_query:
        await update.callback_query.edit_message_text(text, reply_markup=get_main_menu_keyboard(), parse_mode='Markdown')
    else:
        await update.message.reply_text(text, reply_markup=get_main_menu_keyboard(), parse_mode='Markdown')
    return MAIN_MENU

async def main_menu_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    choice = query.data

    if choice == 'menu_otp':
        await query.edit_message_text("🔄 *Mengambil daftar layanan OTP...*", parse_mode='Markdown')
        res = api.get_services()
        if res.get("success") and res.get("data"):
            await query.edit_message_text("📱 **PILIH APLIKASI OTP**", reply_markup=build_dynamic_keyboard(res['data'], "osrv"))
            return OTP_SELECT_SERVICE
        await query.edit_message_text(f"⚠️ Gagal memuat OTP: {res.get('message')}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Kembali", callback_data='go_home')]]))
        return MAIN_MENU

    elif choice == 'menu_smm':
        await query.edit_message_text("🔄 *Mengambil daftar layanan Booster...*", parse_mode='Markdown')
        res = api.get_smm_services()
        if res.get("success") and res.get("data"):
            await query.edit_message_text("⚡ **PILIH LAYANAN BOOSTER SMM**", reply_markup=build_dynamic_keyboard(res['data'], "ssrv"))
            return SMM_SELECT_SERVICE
        await query.edit_message_text(f"⚠️ Gagal memuat SMM: {res.get('message')}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Kembali", callback_data='go_home')]]))
        return MAIN_MENU

    elif choice == 'menu_email':
        kb = [
            [InlineKeyboardButton("📧 Beli Email Baru", callback_data='em_buy')],
            [InlineKeyboardButton("⏳ Sewa Akses Email", callback_data='em_rent')],
            [InlineKeyboardButton("« Kembali Utama", callback_data='go_home')]
        ]
        await query.edit_message_text("✉️ **MENU LAYANAN EMAIL**\nSilakan pilih tipe fungsionalitas email:", reply_markup=InlineKeyboardMarkup(kb))
        return EMAIL_MENU

    elif choice == 'menu_dep':
        await query.edit_message_text("🔄 *Mengambil metode pembayaran...*", parse_mode='Markdown')
        res = api.get_deposit_methods()
        if res.get("success") and res.get("data"):
            await query.edit_message_text("➕ **PILIH METODE DEPOSIT**", reply_markup=build_dynamic_keyboard(res['data'], "dsrv"))
            return DEP_SELECT_METHOD
        
        await query.edit_message_text("➕ **TOP UP SALDO**\nMetode: QRIS Otomatis\n\nKetik nominal top up (Misal: `20000`):")
        context.user_data['dep_method'] = 'qris'
        return DEP_AMOUNT

    elif choice == 'menu_refund':
        await query.edit_message_text("↩️ Masukkan nomor **ID Order OTP** yang ingin dibatalkan/refund:", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Batal", callback_data='go_home')]]))
        return CANCEL_ORDER_ID

    elif choice == 'menu_saldo':
        b_res = api.get_balance()
        saldo = f"{b_res.get('data', {}).get('balance', 0):,}" if b_res.get("success") else "0"
        limit_user = context.user_data.get('limit', 0)
        await query.edit_message_text(f"💰 **Informasi Akun**\n\nSaldo: `Rp {saldo}`\nLimit Tersisa: `{limit_user}`", reply_markup=get_main_menu_keyboard(), parse_mode='Markdown')
        return MAIN_MENU

    elif choice == 'menu_riwayat':
        res = api.get_history()
        text = "📦 **Histori Transaksi Terakhir**:\n\n"
        if res.get("success") and res.get("data"):
            for o in res.get("data", [])[:10]: 
                text += f"▪️ ID: `{o.get('id')}` | Status: *{o.get('status_label', o.get('status', 'Unknown'))}*\n"
        else:
            text += "Belum ada riwayat order aktif atau gagal terhubung ke API."
        await query.edit_message_text(text, reply_markup=get_main_menu_keyboard(), parse_mode='Markdown')
        return MAIN_MENU

    informative_texts = {
        'menu_buka_app': "➡️ **Aplikasi Utama**\nSilakan kunjungi situs resmi panel web untuk pengaturan lanjutan eksternal.",
        'menu_sewa': "🔑 **Sewa Nomor Long-Term**\nFitur sewa nomor bulanan/mingguan sedang dalam tahap sinkronisasi infrastruktur.",
        'menu_hist_dep': "🧾 **Histori Deposit**\nBelum ada data deposit instan yang tercatat pada sesi pembayaran digital Anda.",
        'menu_ref': "👥 **Sistem Referral**\nUndang rekan Anda menggunakan bot ini dan peroleh pembagian keuntungan komisi saldo pasif langsung ke akun Anda!",
        'menu_lb': "🏆 **Leaderboard Utama**\nPeringkat pengguna top volume transaksi merchant terbesar periode bulan aktif ini.",
        'menu_bonus': "🎁 **Bonus Channel**\nSilakan bergabung ke channel resmi kami untuk mendapatkan informasi kode voucher, kupon diskon, dan saldo cuma-cuma.",
        'menu_tut': "📖 **Tutorial Penggunaan Bot**\n1. Pilih menu *Deposit* untuk melakukan pengisian saldo via QRIS/E-Wallet.\n2. Masuk ke menu *Order Nokos*, *SMM Booster*, atau *Email*.\n3. Input target dan kuantitas sesuai instruksi otomatis di layar.",
        'menu_reseller': "🏪 **Menu Kemitraan Reseller**\nDapatkan potongan harga/potongan harga khusus API jauh lebih murah dengan mendaftarkan akun sebagai mitra prioritas.",
        'menu_help': "📞 **Pusat Bantuan Teknis**\nJika Anda menemui kendala transaksi, silakan hubungi tim Customer Service Admin melalui link resmi di deskripsi."
    }
    
    if choice in informative_texts:
        await query.edit_message_text(informative_texts[choice], reply_markup=get_main_menu_keyboard(), parse_mode='Markdown')
        return MAIN_MENU

# --- OTP TRANSACTION FLUID ---
async def otp_service_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    srv_id = update.callback_query.data.split('_', 1)[1]
    context.user_data['otp_srv'] = srv_id
    await update.callback_query.edit_message_text("🔄 *Mencari negara yang tersedia...*", parse_mode='Markdown')
    
    res = api.get_countries(service_id=srv_id)
    if res.get("success") and res.get("data"):
        await update.callback_query.edit_message_text(f"🌍 **PILIH NEGARA ASAL NOMOR**", reply_markup=build_dynamic_keyboard(res['data'], "octy", "menu_otp"), parse_mode='Markdown')
        return OTP_SELECT_COUNTRY
    
    await update.callback_query.edit_message_text("⚠️ Tidak ada stok negara yang tersedia untuk layanan ini saat ini.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Kembali", callback_data='menu_otp')]]))
    return OTP_SELECT_SERVICE

async def otp_country_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get('limit', 0) <= 0:
        await update.callback_query.edit_message_text("❌ Limit penggunaan akun pendaftar baru Anda telah habis.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Beranda", callback_data='go_home')]]))
        return MAIN_MENU

    cty_id = update.callback_query.data.split('_', 1)[1]
    msg = await update.callback_query.edit_message_text("⏳ Memproses pemesanan virtual number...")
    
    res = api.buy_otp(context.user_data['otp_srv'], int(cty_id))
    if res.get("success"):
        context.user_data['limit'] -= 1
        d = res.get("data", {})
        await msg.edit_text(f"✅ **Nomor Berhasil Didapatkan!**\n\n▪️ ID Order: `{d.get('id')}`\n▪️ Virtual Number: `{d.get('phone_number')}`\n\n🤖 *Sistem memantau masuknya kode SMS secara berkala...*", parse_mode='Markdown', reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Menu Utama", callback_data='go_home')]]))
        context.job_queue.run_repeating(check_otp_loop, interval=10, first=5, data={"id": d.get('id'), "chat_id": update.callback_query.message.chat_id, "phone": d.get('phone_number')})
    else:
        await msg.edit_text(f"❌ Transaksi Gagal: {res.get('message')}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Beranda Utama", callback_data='go_home')]]))
    return MAIN_MENU

async def check_otp_loop(context: ContextTypes.DEFAULT_TYPE):
    job = context.job
    res = api.check_order(job.data["id"])
    d = res.get("data", {}) if res.get("success") else {}
    
    if d.get("sms_code"):
        await context.bot.send_message(job.data["chat_id"], text=f"🎉 **KODE OTP MASUK!**\n\n▪️ Nomor: `{job.data['phone']}`\n▪️ **KODE SMS:** `{d['sms_code']}`", parse_mode='Markdown', reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Menu Utama", callback_data='go_home')]]))
        api.finish_order(job.data["id"])
        job.schedule_removal()
    elif d.get("status") in ["canceled", "expired"] or job.data.get("c", 0) > 40:
        await context.bot.send_message(job.data["chat_id"], text=f"⚠️ Durasi sewa nomor `{job.data['phone']}` telah berakhir atau dibatalkan otomatis oleh sistem.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Menu Utama", callback_data='go_home')]]))
        job.schedule_removal()
    else: 
        job.data["c"] = job.data.get("c", 0) + 1

# --- SMM BOOSTER TRANSACTION ---
async def smm_service_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['smm_srv'] = update.callback_query.data.split('_', 1)[1]
    await update.callback_query.edit_message_text("🔗 **Kirimkan Link/Username Target** pesanan optimasi media sosial Anda:", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Batal", callback_data='go_home')]]))
    return SMM_TARGET

async def smm_target_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['smm_target'] = update.message.text
    await update.message.reply_text("🔢 **Kirimkan Jumlah Kuantitas (Quantity)** pesanan data booster:", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Batal", callback_data='go_home')]]))
    return SMM_QTY

async def smm_qty_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.text.isdigit(): 
        await update.message.reply_text("⚠️ Input kuantitas tidak valid. Harap kirimkan ulang berupa angka bulat:")
        return SMM_QTY
        
    if context.user_data.get('limit', 0) <= 0:
        await update.message.reply_text("❌ Batas limit kuantitas operasional transaksi lokal Anda tidak mencukupi.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Beranda", callback_data='go_home')]]))
        return MAIN_MENU

    res = api.order_smm(context.user_data['smm_srv'], context.user_data['smm_target'], int(update.message.text))
    if res.get("success"):
        context.user_data['limit'] -= 1
        await update.message.reply_text(f"✅ **Pesanan SMM Berhasil Diproses!**\nID Transaksi: `{res.get('data',{}).get('id')}`", parse_mode='Markdown', reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Beranda Utama", callback_data='go_home')]]))
    else:
        await update.message.reply_text(f"❌ Gagal Memproses SMM: {res.get('message')}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Beranda Utama", callback_data='go_home')]]))
    return MAIN_MENU

# --- EMAIL TRANSACTION FLUID ---
async def email_menu_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    mode = query.data
    context.user_data['email_mode'] = mode
    await query.answer()

    await query.edit_message_text("🔄 *Mengambil katalog variasi komoditas email...*", parse_mode='Markdown')
    if mode == 'em_buy':
        res = api.get_email_buy_services()
    else:
        res = api.get_email_rent_services()

    if res.get("success") and res.get("data"):
        await query.edit_message_text("📋 **PILIH PRODUK LAYANAN EMAIL**", reply_markup=build_dynamic_keyboard(res['data'], "esrv", "menu_email"))
        return EMAIL_LIST
    await query.edit_message_text(f"⚠️ Gagal memuat daftar produk email: {res.get('message')}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Kembali", callback_data='menu_email')]]))
    return EMAIL_MENU

async def email_list_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['email_srv'] = update.callback_query.data.split('_', 1)[1]
    await update.callback_query.edit_message_text("🔢 **Masukkan Jumlah Pesanan (Quantity)** akun email yang ingin diproses:", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Batal", callback_data='menu_email')]]))
    return EMAIL_QTY

async def email_qty_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.text.isdigit():
        await update.message.reply_text("⚠️ Input tidak valid. Mohon kirimkan data angka numerik saja:")
        return EMAIL_QTY

    msg = await update.message.reply_text("⏳ Memproses otentikasi data pesanan email pada server API...")
    res = api.buy_email(context.user_data['email_srv'], int(update.message.text))
    
    if res.get("success"):
        d_credentials = res.get('data', {}).get('credentials', 'Detail akun otomatis dikirimkan ke dalam rekaman riwayat.')
        await msg.edit_text(f"✅ **Transaksi Email Sukses Selesai!**\n\n📋 **Data Kredensial Akun:**\n`{d_credentials}`", parse_mode='Markdown', reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Kembali Beranda", callback_data='go_home')]]))
    else:
        await msg.edit_text(f"❌ Pemrosesan Email Gagal: {res.get('message')}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Kembali", callback_data='menu_email')]]))
    return MAIN_MENU

# --- DEPOSIT PAYMENT SYSTEM ---
async def dep_method_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['dep_method'] = update.callback_query.data.split('_', 1)[1]
    await update.callback_query.edit_message_text("💰 **Kirimkan Nominal Dana Pengisian** (Contoh: `50000` tanpa titik/koma):", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Batal", callback_data='go_home')]]))
    return DEP_AMOUNT

async def dep_amount_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.text.isdigit(): 
        await update.message.reply_text("⚠️ Format nominal salah. Kirimkan ulang nominal transaksi berupa angka murni:")
        return DEP_AMOUNT
        
    res = api.create_deposit(int(update.message.text), context.user_data.get('dep_method', 'qris'))
    if res.get("success"):
        data = res.get('data', {})
        payment_info = data.get('qr_string') or data.get('payment_url') or 'Silakan konfirmasi penyelesaian pada struktur panel merchant.'
        await update.message.reply_text(f"📊 **INVOICE SETTLEMENT DEPOSIT**\n\nMetode Gerbang: {context.user_data.get('dep_method', 'qris').upper()}\n\n`{payment_info}`\n\nSilakan salin parameter data teks atau tautan di atas untuk menyelesaikan pembayaran invoice.", parse_mode='Markdown', reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Beranda Utama", callback_data='go_home')]]))
    else:
        await update.message.reply_text(f"❌ Kegagalan Sistem Transaksi Deposit: {res.get('message')}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Beranda Utama", callback_data='go_home')]]))
    return MAIN_MENU

# --- REFUND & CANCELLATION ---
async def cancel_order_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.text.isdigit():
        await update.message.reply_text("⚠️ Input ID Order harus numerik angka. Kirimkan ulang ID target:")
        return CANCEL_ORDER_ID
        
    res = api.cancel_order(int(update.message.text))
    status_msg = "✅ **Sukses Dibatalkan!** Alokasi saldo transaksi dibatalkan telah dikembalikan secara utuh ke akun Anda." if res.get("success") else f"❌ **Gagal Diproses:** {res.get('message')}"
    await update.message.reply_text(status_msg, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Kembali Beranda", callback_data='go_home')]]), parse_mode='Markdown')
    return MAIN_MENU

# --- SYSTEM GLOBAL CALLBACK ---
async def global_home_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    return await start(update, context)

# --- ENGINE APPLICATIONS RUNNER ---
if __name__ == '__main__':
    app = ApplicationBuilder().token(TELEGRAM_TOKEN).build()
    
    main_conv = ConversationHandler(
        entry_points=[
            CommandHandler('start', start), 
            CallbackQueryHandler(global_home_callback, pattern='^go_home$')
        ],
        states={
            MAIN_MENU: [
                CallbackQueryHandler(main_menu_router)
            ],
            OTP_SELECT_SERVICE: [
                CallbackQueryHandler(main_menu_router, pattern='^menu_otp$'), 
                CallbackQueryHandler(global_home_callback, pattern='^go_home$'), 
                CallbackQueryHandler(otp_service_handler, pattern='^osrv_')
            ],
            OTP_SELECT_COUNTRY: [
                CallbackQueryHandler(main_menu_router, pattern='^menu_otp$'), 
                CallbackQueryHandler(global_home_callback, pattern='^go_home$'), 
                CallbackQueryHandler(otp_country_handler, pattern='^octy_')
            ],
            SMM_SELECT_SERVICE: [
                CallbackQueryHandler(global_home_callback, pattern='^go_home$'), 
                CallbackQueryHandler(smm_service_handler, pattern='^ssrv_')
            ],
            SMM_TARGET: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, smm_target_handler)
            ],
            SMM_QTY: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, smm_qty_handler)
            ],
            EMAIL_MENU: [
                CallbackQueryHandler(global_home_callback, pattern='^go_home$'),
                CallbackQueryHandler(email_menu_handler, pattern='^em_')
            ],
            EMAIL_LIST: [
                CallbackQueryHandler(email_menu_handler, pattern='^em_'),
                CallbackQueryHandler(global_home_callback, pattern='^go_home$'),
                CallbackQueryHandler(email_list_handler, pattern='^esrv_')
            ],
            EMAIL_QTY: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, email_qty_handler)
            ],
            DEP_SELECT_METHOD: [
                CallbackQueryHandler(global_home_callback, pattern='^go_home$'), 
                CallbackQueryHandler(dep_method_handler, pattern='^dsrv_')
            ],
            DEP_AMOUNT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, dep_amount_handler)
            ],
            CANCEL_ORDER_ID: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, cancel_order_handler)
            ]
        },
        fallbacks=[
            CommandHandler('start', start), 
            CallbackQueryHandler(global_home_callback, pattern='^go_home$')
        ],
        allow_reentry=True
    )
    
    app.add_handler(main_conv)
    print("🤖 System Fix Merah Automation Online & Running Flawlessly!")
    app.run_polling()
