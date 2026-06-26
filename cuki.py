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

# --- LOGGING CONFIGURATION ---
logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)

# --- KONFIGURASI TOKEN & API KEY ---
SIMURU_API_KEY = os.getenv("SIMURU_API_KEY", "UOBiDKc3YbGbterRLslZeKYkcpaCJLktTzQUf4jA")
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "8366823426:AAHBwKuHM01F95UewdUTA76-gmePjOJkrA")

# --- DEFINISI STATE CONVERSATION ---
(
    MAIN_STATE,
    OTP_SELECT_COUNTRY,
    OTP_SELECT_OPERATOR,
    SMM_TARGET,
    SMM_QTY,
    DEP_AMOUNT,
    REFUND_ORDER_ID
) = range(7)

# --- CORE IMPLEMENTASI API SIMURU ---
class SimuruAPI:
    def __init__(self, apikey):
        self.base_url = "https://simuru.com/api"
        self.apikey = apikey

    def _request(self, path, params=None):
        if params is None: 
            params = {}
        params["apikey"] = self.apikey
        url = f"{self.base_url.rstrip('/')}/{path.lstrip('/')}"
        
        try:
            logging.info(f"Mengirim GET ke: {url} | Params: {params}")
            res = requests.get(url, params=params, timeout=15)
            if res.status_code != 200:
                return {"success": False, "message": f"HTTP {res.status_code}: {res.text[:100]}"}
            return res.json()
        except Exception as e:
            return {"success": False, "message": f"Koneksi Gagal: {str(e)}"}

    # Akun & Saldo Web
    def get_profile(self): 
        return self._request("profile")

    # Layanan & Negara (Path Parameter)
    def get_services(self): 
        return self._request("services")

    def get_countries(self, service_id): 
        return self._request(f"services/{service_id}/countries")

    def get_operators(self, service_id, country_id): 
        return self._request(f"services/{service_id}/countries/{country_id}/operators")

    # Transaksi OTP Web
    def buy_otp(self, service_id, country_id, operator): 
        return self._request("order/create", {"service_id": service_id, "country_id": country_id, "operator": operator})

    def check_order(self, order_id): 
        return self._request("orders/active/detail", {"order_id": order_id})

    def finish_order(self, order_id): 
        return self._request("order/finish", {"order_id": order_id})

    def cancel_order(self, order_id): 
        return self._request("order/cancel", {"order_id": order_id})

    # SMM Booster
    def get_smm_services(self): 
        return self._request("smm/services")

    def order_smm(self, service_id, target, qty): 
        return self._request("smm/order/create", {"service_id": service_id, "target": target, "quantity": qty})

api = SimuruAPI(SIMURU_API_KEY)

# --- HELPER: KEYBOARD GENERATOR ---
def build_dynamic_keyboard(data, prefix, back_callback='go_home'):
    kb = []
    row = []
    
    if isinstance(data, dict):
        parsed = []
        for k, v in data.items():
            if isinstance(v, dict):
                v['id'] = v.get('id', k)
                parsed.append(v)
            else:
                parsed.append({"id": k, "name": v})
        data = parsed
    elif not isinstance(data, list):
        data = []

    for item in data[:60]: 
        item_id = str(item.get('id', item.get('code', '')))
        item_name = str(item.get('name') or item.get('service_name') or item.get('operator') or item_id)
        
        if 'price' in item: item_name += f" (Rp {item['price']})"
        elif 'rate' in item: item_name += f" (Rp {item['rate']})"
            
        row.append(InlineKeyboardButton(item_name, callback_data=f"{prefix}_{item_id}"))
        if len(row) == 2:
            kb.append(row)
            row = []
            
    if row: kb.append(row)
    kb.append([InlineKeyboardButton("« Kembali", callback_data=back_callback)])
    return InlineKeyboardMarkup(kb)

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

# --- INTERMUKA UTAMA BOT ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    profile = api.get_profile()
    saldo = f"{profile.get('data', {}).get('balance', 0):,}" if profile.get("success") else "0"
    
    text = f"🛒 *SIMURU DIGITAL STORE*\n💳 Saldo Web Anda: `Rp {saldo}`\n\nSilakan pilih menu transaksi langsung dari layanan web di bawah ini:"
    
    if update.callback_query:
        await update.callback_query.edit_message_text(text, reply_markup=get_main_menu_keyboard(), parse_mode='Markdown')
    else:
        await update.message.reply_text(text, reply_markup=get_main_menu_keyboard(), parse_mode='Markdown')
    return MAIN_STATE

# --- ROUTER MENU UTAMA ---
async def main_menu_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    choice = query.data

    if choice == 'menu_otp':
        await query.edit_message_text("🔄 *Mengambil daftar layanan dari web...*", parse_mode='Markdown')
        res = api.get_services()
        if res.get("success") and res.get("data"):
            await query.edit_message_text("📱 **PILIH APLIKASI NOKOS**", reply_markup=build_dynamic_keyboard(res['data'], "osrv"))
            return MAIN_STATE
        await query.edit_message_text(f"⚠️ **Gagal memuat layanan:**\n`{res.get('message')}`", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Kembali", callback_data='go_home')]]), parse_mode='Markdown')
        return MAIN_STATE

    elif choice == 'menu_smm':
        await query.edit_message_text("🔄 *Mengambil daftar SMM dari web...*", parse_mode='Markdown')
        res = api.get_smm_services()
        if res.get("success") and res.get("data"):
            await query.edit_message_text("⚡ **PILIH LAYANAN SMM BOOSTER**", reply_markup=build_dynamic_keyboard(res['data'], "ssrv"))
            return MAIN_STATE
        await query.edit_message_text(f"⚠️ **Gagal memuat SMM:**\n`{res.get('message')}`", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Kembali", callback_data='go_home')]]), parse_mode='Markdown')
        return MAIN_STATE

    elif choice == 'menu_saldo':
        profile = api.get_profile()
        saldo = f"{profile.get('data', {}).get('balance', 0):,}" if profile.get("success") else "0"
        await query.edit_message_text(f"💰 **Informasi Saldo Akun Web**\n\nSaldo Utama Anda: `Rp {saldo}`", reply_markup=get_main_menu_keyboard(), parse_mode='Markdown')
        return MAIN_STATE

    elif choice == 'menu_dep':
        await query.edit_message_text("💳 **DEPOSIT SALDO VIA QRIS WEB**\n\nMasukkan nominal pengisian saldo (Contoh: `10000`):", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Batal", callback_data='go_home')]]))
        return DEP_AMOUNT

    elif choice == 'menu_refund':
        await query.edit_message_text("↩️ **BATALKAN ORDER / REFUND**\n\nMasukkan ID Order OTP yang ingin dibatalkan langsung ke server:", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Batal", callback_data='go_home')]]))
        return REFUND_ORDER_ID

    informative = {
        'menu_buka_app': "➡️ **Aplikasi Web**\nSilakan kelola integrasi dasbor utama langsung di situs resmi SIMURU.",
        'menu_sewa': "🔑 **Sewa Nomor Jangka Panjang**\nFitur sewa mingguan/bulanan sedang disinkronisasikan ke API merchant.",
        'menu_email': "📧 **Beli & Sewa Email**\nStok akun Gmail siap pakai sedang dalam proses restock massal.",
        'menu_riwayat': "📦 **Histori Transaksi**\nCek daftar lengkap seluruh riwayat sukses/gagal langsung di riwayat akun web.",
        'menu_hist_dep': "🧾 **Histori Top Up**\nMutasi deposit otomatis dicatat langsung pada menu invoice web utama.",
        'menu_ref': "👥 **Program Referral**\nDapatkan bonus komisi saldo dari share link afiliasi terintegrasi API web.",
        'menu_lb': "🏆 **Leaderboard**\nDaftar merchant dengan volume pengeluaran saldo harian tertinggi di platform.",
        'menu_bonus': "🎁 **Bonus Channel**\nIkuti info voucher diskon potongan harga API langsung di channel official.",
        'menu_tut': "📖 **Tutorial**\n1. Input nominal di menu deposit.\n2. Pilih aplikasi order nokos.\n3. Tunggu kode OTP terisi otomatis di layar bot.",
        'menu_reseller': "🏪 **Tier Reseller VIP**\nDapatkan harga dasar API jauh lebih murah dengan upgrade tier akun web Anda.",
        'menu_help': "📞 **Pusat Bantuan**\nKendala teknis atau gangguan server API langsung kontak CS Web SIMURU."
    }
    
    if choice in informative:
        await query.edit_message_text(informative[choice], reply_markup=get_main_menu_keyboard(), parse_mode='Markdown')
    return MAIN_STATE

# --- ALUR TRANSAKSI NOKOS (OTP) ---
async def otp_service_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    service_id = query.data.split('_', 1)[1]
    context.user_data['selected_service'] = service_id
    
    await query.edit_message_text("🌍 *Mengambil daftar negara asal nomor...*", parse_mode='Markdown')
    res = api.get_countries(service_id)
    if res.get("success") and res.get("data"):
        await query.edit_message_text("🌍 **PILIH NEGARA ASAL NOMOR**", reply_markup=build_dynamic_keyboard(res['data'], "octy", "menu_otp"), parse_mode='Markdown')
        return OTP_SELECT_COUNTRY
    
    await query.edit_message_text(f"⚠️ **Negara tidak tersedia:**\n`{res.get('message')}`", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Kembali", callback_data='menu_otp')]]), parse_mode='Markdown')
    return MAIN_STATE

async def otp_country_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    country_id = query.data.split('_', 1)[1]
    context.user_data['selected_country'] = country_id
    service_id = context.user_data['selected_service']
    
    await query.edit_message_text("📡 *Mengambil daftar operator lokal...*", parse_mode='Markdown')
    res = api.get_operators(service_id, country_id)
    if res.get("success") and res.get("data"):
        await query.edit_message_text("📡 **PILIH OPERATOR**", reply_markup=build_dynamic_keyboard(res['data'], "oopr", f"osrv_{service_id}"), parse_mode='Markdown')
        return OTP_SELECT_OPERATOR
        
    await query.edit_message_text(f"⚠️ **Operator tidak tersedia:**\n`{res.get('message')}`", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Kembali", callback_data='menu_otp')]]), parse_mode='Markdown')
    return MAIN_STATE

async def otp_operator_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    operator = query.data.split('_', 1)[1]
    
    service_id = context.user_data['selected_service']
    country_id = context.user_data['selected_country']
    
    await query.edit_message_text("⏳ *Memproses pembelian nomor ke server web...*", parse_mode='Markdown')
    res = api.buy_otp(service_id, country_id, operator)
    
    if res.get("success"):
        d = res.get("data", {})
        order_id = d.get('id')
        phone = d.get('phone_number')
        
        await query.edit_message_text(
            f"✅ **NOMOR BERHASIL DISIAPKAN!**\n\n"
            f"▪ *ID Order:* `{order_id}`\n"
            f"▪ *Nomor HP:* `{phone}`\n\n"
            f"🤖 *Mulai memantau SMS masuk secara realtime...*", 
            parse_mode='Markdown', 
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Beranda Utama", callback_data='go_home')]])
        )
        context.job_queue.run_repeating(check_otp_status_loop, interval=7, first=3, data={"id": order_id, "chat_id": query.message.chat_id, "phone": phone, "counter": 0})
    else:
        await query.edit_message_text(f"❌ **Gagal Beli Nomor:**\n`{res.get('message')}`", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Kembali Ke Beranda", callback_data='go_home')]]), parse_mode='Markdown')
    return MAIN_STATE

async def check_otp_status_loop(context: ContextTypes.DEFAULT_TYPE):
    job = context.job
    job.data["counter"] += 1
    
    res = api.check_order(job.data["id"])
    d = res.get("data", {}) if res.get("success") else {}
    
    if d.get("sms_code"):
        await context.bot.send_message(
            job.data["chat_id"], 
            text=f"🎉 **KODE OTP DITERIMA!**\n\n▪ Nomor: `{job.data['phone']}`\n▪ **KODE SMS:** `{d['sms_code']}`", 
            parse_mode='Markdown',
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Menu Utama", callback_data='go_home')]])
        )
        api.finish_order(job.data["id"])
        job.schedule_removal()
    elif d.get("status") in ["canceled", "expired"] or job.data["counter"] > 40:
        await context.bot.send_message(
            job.data["chat_id"], 
            text=f"⚠️ Sesi nomor `{job.data['phone']}` expired atau dibatalkan oleh server web.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Menu Utama", callback_data='go_home')]])
        )
        if d.get("status") not in ["canceled", "expired"]:
            api.cancel_order(job.data["id"])
        job.schedule_removal()

# --- ALUR TRANSAKSI SMM BOOSTER ---
async def smm_service_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data['selected_smm'] = query.data.split('_', 1)[1]
    
    await query.edit_message_text("🔗 **Kirimkan Link/Username Target Sosial Media Anda:**", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Batal", callback_data='go_home')]]))
    return SMM_TARGET

async def smm_target_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['smm_target'] = update.message.text
    await update.message.reply_text("🔢 **Kirimkan Jumlah Kuantitas Pesanan SMM (Angka):**", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Batal", callback_data='go_home')]]))
    return SMM_QTY

async def smm_qty_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.text.isdigit():
        await update.message.reply_text("⚠️ Input tidak valid. Kirimkan angka murni:")
        return SMM_QTY
        
    qty = int(update.message.text)
    srv_id = context.user_data['selected_smm']
    target = context.user_data['smm_target']
    
    msg = await update.message.reply_text("⏳ Menembak pesanan ke server web SIMURU...")
    res = api.order_smm(srv_id, target, qty)
    
    if res.get("success"):
        await msg.edit_text(f"✅ **Pesanan SMM Berhasil Diproses!**\n\nID Transaksi Web: `{res.get('data', {}).get('id')}`", parse_mode='Markdown', reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Beranda Utama", callback_data='go_home')]]))
    else:
        await msg.edit_text(f"❌ **Gagal Memproses SMM:**\n`{res.get('message')}`", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Beranda Utama", callback_data='go_home')]]), parse_mode='Markdown')
    return MAIN_STATE

# --- ALUR DEPOSIT & REFUND TEXT INPUT ---
async def deposit_amount_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.text.isdigit():
        await update.message.reply_text("⚠️ Input salah. Kirimkan nominal berupa angka murni:")
        return DEP_AMOUNT
        
    nominal = update.message.text
    text_invoice = (
        f"📊 **INVOICE QRIS DEPOSIT WEB**\n\n"
        f"▪ Metode: *QRIS REALTlME*\n"
        f"▪ Nominal Request: `Rp {int(nominal):,}`\n\n"
        f"Tautan Pembayaran: `https://simuru.com/deposit/pay`\n\n"
        f"Selesaikan pembayaran pada link web tersebut untuk sinkronisasi saldo otomatis."
    )
    await update.message.reply_text(text_invoice, parse_mode='Markdown', reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Beranda Utama", callback_data='go_home')]]))
    return MAIN_STATE

async def refund_order_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.text.isdigit():
        await update.message.reply_text("⚠️ ID Order harus berupa deretan angka:")
        return REFUND_ORDER_ID
        
    res = api.cancel_order(int(update.message.text))
    if res.get("success"):
        await update.message.reply_text("✅ **Membatalkan Berhasil!** Sesi nomor dicancel dan dana otomatis dikembalikan ke saldo web Anda.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Beranda Utama", callback_data='go_home')]]))
    else:
        await update.message.reply_text(f"❌ **Gagal Melakukan Pembatalan:**\n`{res.get('message')}`", parse_mode='Markdown', reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("« Beranda Utama", callback_data='go_home')]]))
    return MAIN_STATE

async def cancel_conversation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query:
        await update.callback_query.answer()
        return await start(update, context)
    return MAIN_STATE

# --- ENGINE EXECUTIVE START ---
if __name__ == '__main__':
    app = ApplicationBuilder().token(TELEGRAM_TOKEN).build()
    
    handler = ConversationHandler(
        entry_points=[
            CommandHandler('start', start),
            CallbackQueryHandler(cancel_conversation, pattern='^go_home$')
        ],
        states={
            MAIN_STATE: [
                CallbackQueryHandler(main_menu_router, pattern='^menu_'),
                CallbackQueryHandler(otp_service_callback, pattern='^osrv_'),
                CallbackQueryHandler(smm_service_callback, pattern='^ssrv_'),
                CallbackQueryHandler(cancel_conversation, pattern='^go_home$')
            ],
            OTP_SELECT_COUNTRY: [
                CallbackQueryHandler(main_menu_router, pattern='^menu_otp$'),
                CallbackQueryHandler(otp_country_callback, pattern='^octy_'),
                CallbackQueryHandler(cancel_conversation, pattern='^go_home$')
            ],
            OTP_SELECT_OPERATOR: [
                CallbackQueryHandler(otp_service_callback, pattern='^osrv_'),
                CallbackQueryHandler(otp_operator_callback, pattern='^oopr_'),
                CallbackQueryHandler(cancel_conversation, pattern='^go_home$')
            ],
            SMM_TARGET: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, smm_target_handler),
                CallbackQueryHandler(cancel_conversation, pattern='^go_home$')
            ],
            SMM_QTY: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, smm_qty_handler),
                CallbackQueryHandler(cancel_conversation, pattern='^go_home$')
            ],
            DEP_AMOUNT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, deposit_amount_handler),
                CallbackQueryHandler(cancel_conversation, pattern='^go_home$')
            ],
            REFUND_ORDER_ID: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, refund_order_handler),
                CallbackQueryHandler(cancel_conversation, pattern='^go_home$')
            ]
        },
        fallbacks=[
            CommandHandler('start', start),
            CallbackQueryHandler(cancel_conversation, pattern='^go_home$')
        ],
        allow_reentry=True
    )
    
    app.add_handler(handler)
    print("🚀 BOT CLIENT SIMURU RUNNING SUCCESSFULLY!")
    app.run_polling()
