"""Interface languages. Persian text in the code is the key; EN holds the English."""

LANGUAGES = {"fa": "🇮🇷 فارسی", "en": "🇬🇧 English"}
lang = "fa"


def use(code: str | None):
    global lang
    if code in LANGUAGES:
        lang = code


def tr(text: str, *args) -> str:
    if lang == "en":
        text = EN.get(text, text)
    return text.format(*args) if args else text


def variants(text: str) -> set[str]:
    """The text in every language, to recognise taps on an older keyboard."""
    return {text, EN.get(text, text)}


EN = {
    "🎙 فقط وقتی ویس می‌فرستم": "🎙 Only when I send a voice message",
    "🔊 همیشه": "🔊 Always",
    "🔇 خاموش": "🔇 Off",
    "🛡 پرسش برای هر کار حساس": "🛡 Ask before anything sensitive",
    "✏️ ویرایش فایل بدون پرسش": "✏️ Edit files without asking",
    "📋 فقط برنامه‌ریزی": "📋 Plan only",
    "پیش‌فرض": "Default",
    "خروجی کلاد": "Claude's output",
    "📄 متن کامل، راست‌چین": "📄 Full text",
    "⬆️ متن طولانی بود؛ کاملش در فایل بالاست.":
        "⬆️ That was long; the full text is in the file above.",
    "⏰ کلاد {0} است که منتظر جواب توست · {1}":
        "⏰ Claude has been waiting for your answer for {0} · {1}",
    "کلاد منتظر جواب توست. لطفاً ربات را ببین.":
        "Claude is waiting for your answer. Please check the bot.",
    " ادامهٔ جواب را در متن بخوان.": " Read the rest of the answer in the text.",
    "\n(همهٔ موارد)": "\n(all occurrences)",
    "\n\nیا جوابت را تایپ کن.": "\n\nOr type your own answer.",
    "✅ ثبت": "✅ Submit",
    "کاربر کار را متوقف کرد.": "The user stopped the work.",
    "📋 تأیید برنامه": "📋 Approve the plan",
    "🔐 اجازهٔ {0}": "🔐 Allow {0}?",
    "درخواست کامل؛ قبل از تأیید ببین": "Full request; read it before approving",
    "✅ اجازه": "✅ Allow",
    "❌ رد": "❌ Deny",
    "«همیشه» این قانون را برای این پروژه ذخیره می‌کند:":
        "\"Always\" saves this rule for this project:",
    "♾ همیشه در این پروژه": "♾ Always in this project",
    "کاربر این کار را رد کرد.": "The user denied this action.",
    "⏹ توقف": "⏹ Stop",
    "⏳ <b>در حال کار</b> · {0}": "⏳ <b>Working</b> · {0}",
    "🧾 <b>کارهای انجام‌شده</b> ({0})": "🧾 <b>What was done</b> ({0})",
    "و {0} مورد قبل‌تر": "and {0} earlier",
    "↪️ رفتن به این چت": "↪️ Go to this chat",
    "🔁 تلاش دوباره": "🔁 Try again",
    "▶️ ادامه بده": "▶️ Continue",
    "📜 تاریخچه": "📜 History",
    "🆕 چت جدید": "🆕 New chat",
    "🏠 منو": "🏠 Menu",
    "⏹ متوقف شد": "⏹ Stopped",
    "⚠️ با خطا تمام شد": "⚠️ Finished with an error",
    "✅ تمام شد": "✅ Done",
    "کار با خطا تمام شد. جزئیات را در متن ببین.":
        "The work ended with an error. See the text for details.",
    "⚠️ اجرای کلاد خطا داد · {0}": "⚠️ Running Claude failed · {0}",
    "⚠️ این پوشه دیگر وجود ندارد. با /cd یکی دیگر انتخاب کن.":
        "⚠️ This folder no longer exists. Pick another one with /cd.",
    "🕓 در صف قرار گرفت (شمارهٔ {0}).": "🕓 Queued (number {0}).",
    "⏹ کار به‌اجبار متوقف شد.": "⏹ The work was stopped by force.",
    "بدون عنوان": "Untitled",
    "چت جدید (با اولین پیام شروع می‌شود)": "New chat (starts with your first message)",
    "👤 تو": "👤 You",
    "🤖 کلاد": "🤖 Claude",
    "این چت هنوز تاریخچه‌ای ندارد. /sessions چت‌های قبلی را نشان می‌دهد.":
        "This chat has no history yet. /sessions shows earlier chats.",
    "پیام دیگری نیست.": "No more messages.",
    "⬆️ قدیمی‌تر": "⬆️ Older",
    "📄 کل چت در یک فایل": "📄 Whole chat as a file",
    "تاریخچه‌ای پیدا نشد.": "No history found.",
    "📄 تاریخچهٔ کامل چت": "📄 Full chat history",
    "🌐 همهٔ پروژه‌ها": "🌐 All projects",
    "پوشه: `{0}`": "Folder: `{0}`",
    "همهٔ پروژه‌ها": "All projects",
    "جدیدترین اول؛ 🟢 یعنی چت فعال.": "Newest first; 🟢 marks the active chat.",
    "هنوز چتی اینجا نیست. پیام بفرست تا اولین چت شروع شود.":
        "No chats here yet. Send a message to start the first one.",
    "💬 **چت‌ها**\n{0}\n{1}": "💬 **Chats**\n{0}\n{1}",
    "▶️ قبلی": "◀️ Previous",
    "بعدی ◀️": "Next ▶️",
    "⬆️ پوشهٔ بالاتر": "⬆️ Parent folder",
    "🚀 اجرای کلاد در همین پوشه": "🚀 Run Claude in this folder",
    "📂 <b>انتخاب پوشه</b>": "📂 <b>Choose a folder</b>",
    "🚀 **پوشه عوض شد.** پیام بعدی یک چت جدید شروع می‌کند.":
        "🚀 **Folder changed.** Your next message starts a new chat.",
    "💬 چت‌ها": "💬 Chats",
    "📂 پوشه‌ها": "📂 Folders",
    "پرامپتت را بنویس...": "Write your prompt...",
    "⏳ در حال کار": "⏳ Working",
    "🟢 آماده": "🟢 Ready",
    "🔔 منتظر پاسخ تو": "🔔 Waiting for your answer",
    "، {0} پیام در صف": ", {0} queued",
    "💬 **چت فعال:** {0}": "💬 **Active chat:** {0}",
    "وضعیت: {0}": "Status: {0}",
    "**کارهای دیگر در حال اجرا:**": "**Other work in progress:**",
    "⏹ توقف کار": "⏹ Stop work",
    "📄 فایل کل چت": "📄 Chat as a file",
    "🗂 پروژه‌ها": "🗂 Projects",
    "🖥 سیستم‌ها": "🖥 Machines",
    "👤 اکانت‌ها": "👤 Accounts",
    "🧠 مدل": "🧠 Model",
    "🔐 دسترسی": "🔐 Permissions",
    "🔊 صدا و یادآوری": "🔊 Voice & reminders",
    "⚡ دستورهای کلاد": "⚡ Claude commands",
    "📚 راهنما": "📚 Help",
    "🔄 به‌روزرسانی": "🔄 Refresh",
    "🗂 **پروژه‌های اخیر**": "🗂 **Recent projects**",
    "پروژه‌ای پیدا نشد. از «پوشه‌ها» یکی انتخاب کن.":
        "No projects found. Pick a folder under \"Folders\".",
    "📂 همهٔ پوشه‌ها": "📂 All folders",
    "🖥 **سیستم را انتخاب کن**\n✅ فعال، 🟢 آنلاین، 🔴 آفلاین\nافزودن سیستم: /add":
        "🖥 **Choose a machine**\n✅ active, 🟢 online, 🔴 offline\nAdd a machine: /add",
    "👤 **اکانت‌های کلاد روی {0}**\n": "👤 **Claude accounts on {0}**\n",
    "\nتاریخچهٔ هر اکانت جداست. افزودن: /add":
        "\nEach account has its own history. Add one: /add",
    "🧠 **مدل** (از پیام بعدی)": "🧠 **Model** (from your next message)",
    "🔐 **حالت دسترسی** (از پیام بعدی)": "🔐 **Permission mode** (from your next message)",
    "🔊 **جواب صوتی و یادآوری**\nکلاد خلاصهٔ جواب را با ویس هم می‌گوید؛ متن کامل همیشه می‌آید.":
        "🔊 **Spoken answers and reminders**\n"
        "Claude also speaks a summary of its answer; the full text always arrives.",
    "\n⚠️ موتور گفتار روی این سیستم نصب نیست. `./install.sh` را دوباره بزن.":
        "\n⚠️ The speech engine is not installed on this machine. Run `./install.sh` again.",
    "✅ روشن": "✅ on",
    "❌ خاموش": "❌ off",
    "⏰ یادآوری تأیید: {0}": "⏰ Approval reminders: {0}",
    "\nفهرست کامل بعد از اولین پرامپت پر می‌شود.":
        "\nThe full list appears after your first prompt.",
    "⚡ **دستورها و skillهای کلاد**\n"
        "یکی را انتخاب کن، یا همراه توضیح تایپ کن؛ مثل `/compact فقط تصمیم‌ها را نگه دار`{0}":
        "⚡ **Claude commands and skills**\n"
        "Pick one, or type it with extra text, such as `/compact keep only the decisions`{0}",
    "🆕 **چت جدید آماده است.** اولین پیامت را بفرست.":
        "🆕 **New chat ready.** Send your first message.",
    "این چت هنوز تاریخچه‌ای ندارد.": "This chat has no history yet.",
    "کاری در این چت در حال اجرا نیست.": "Nothing is running in this chat.",
    "⏹ در حال توقف...": "⏹ Stopping...",
    "⌨️ دکمه‌های سریع پایین صفحه فعال شد.":
        "⌨️ Quick buttons are now at the bottom of the screen.",
    "📚 **راهنما**\n"
        "\n"
        "هر متنی بفرستی، پرامپت حساب می‌شود و در **چت فعال** اجرا می‌شود. ویس، عکس و فایل هم می‌توانی بفرستی. ویس اول به متن تبدیل می‌شود و بعد از تأیید تو اجرا می‌شود.\n"
        "\n"
        "**کار با چت**\n"
        "- /menu: چت فعال، وضعیت و همهٔ دکمه‌ها\n"
        "- /new: چت جدید در همین پوشه\n"
        "- /sessions: چت‌های این پوشه\n"
        "- /history: تاریخچهٔ چت فعال\n"
        "- /export: کل چت در یک فایل راست‌چین\n"
        "- /stop: توقف کار فعلی\n"
        "\n"
        "**پوشه و پروژه**\n"
        "- /cd: رفتن بین پوشه‌ها\n"
        "- /projects: پروژه‌های اخیر\n"
        "- /file: گرفتن فایل، مثل `/file src/main.py`\n"
        "\n"
        "**سیستم و اکانت**\n"
        "- /machines: سوییچ بین سیستم‌ها\n"
        "- /account: سوییچ بین اکانت‌های کلاد\n"
        "- /add: افزودن سیستم یا اکانت\n"
        "\n"
        "**تنظیمات**\n"
        "- /model: مدل\n"
        "- /mode: حالت دسترسی\n"
        "- /voice: جواب صوتی و یادآوری تأیید\n"
        "- /claude: دستورها و skillهای خود کلاد\n"
        "- /status: وضعیت و اتصال\n"
        "- /channel: کانال اطلاع‌رسانی\n"
        "- /language: زبان بات":
        "📚 **Help**\n"
        "\n"
        "Anything you send is a prompt and runs in the **active chat**. Voice messages, photos and files work too. A voice message is turned into text first and runs once you approve it.\n"
        "\n"
        "**Chats**\n"
        "- /menu: active chat, status and all buttons\n"
        "- /new: new chat in the same folder\n"
        "- /sessions: chats in this folder\n"
        "- /history: history of the active chat\n"
        "- /export: the whole chat as a file\n"
        "- /stop: stop the current work\n"
        "\n"
        "**Folders and projects**\n"
        "- /cd: browse folders\n"
        "- /projects: recent projects\n"
        "- /file: get a file, for example `/file src/main.py`\n"
        "\n"
        "**Machines and accounts**\n"
        "- /machines: switch machine\n"
        "- /account: switch Claude account\n"
        "- /add: add a machine or account\n"
        "\n"
        "**Settings**\n"
        "- /model: model\n"
        "- /mode: permission mode\n"
        "- /voice: spoken answers and approval reminders\n"
        "- /claude: Claude's own commands and skills\n"
        "- /status: status and connection\n"
        "- /channel: alert channel\n"
        "- /language: language",
    "منوی اصلی و چت فعال": "Main menu and active chat",
    "رفتن به پوشهٔ دیگر": "Go to another folder",
    "پروژه‌های اخیر": "Recent projects",
    "چت جدید": "New chat",
    "چت‌های قبلی": "Earlier chats",
    "تاریخچهٔ چت فعال": "History of the active chat",
    "خروجی کامل چت": "Export the whole chat",
    "سوییچ بین سیستم‌ها": "Switch machine",
    "سوییچ بین اکانت‌ها": "Switch Claude account",
    "افزودن سیستم یا اکانت": "Add a machine or account",
    "توقف کار فعلی": "Stop the current work",
    "وضعیت": "Status",
    "انتخاب مدل": "Choose the model",
    "حالت دسترسی": "Permission mode",
    "جواب صوتی و یادآوری": "Spoken answers and reminders",
    "دستورهای کلاد": "Claude commands",
    "دریافت فایل": "Get a file",
    "کانال اطلاع‌رسانی": "Alert channel",
    "راهنما": "Help",
    "👋 **سلام!** پیام بفرست تا کلاد شروع کند.":
        "👋 **Hello!** Send a message and Claude gets to work.",
    "⚠️ این پوشه پیدا نشد یا خارج از مسیر مجاز است.":
        "⚠️ This folder was not found or is outside the allowed path.",
    "**اضافه کردن سیستم جدید**\n"
        "پروژه را روی آن سیستم کپی کن و `./install.sh` را بزن. گزینهٔ «بات روی سیستم دیگری فعال است» را انتخاب کن و همین توکن را وارد کن.\n"
        "شناسهٔ مالک: `{0}`\n"
        "\n"
        "**اضافه کردن اکانت کلاد به یک سیستم**\n"
        "در ترمینال همان سیستم، داخل پوشهٔ پروژه:\n"
        "```bash\n"
        ".venv/bin/python accounts.py add work\n"
        "```":
        "**Add a machine**\n"
        "Copy the project to it and run `./install.sh`. Answer `y` when asked whether the bot already runs on another machine, and enter the same token.\n"
        "Owner ID: `{0}`\n"
        "\n"
        "**Add a Claude account to a machine**\n"
        "In a terminal on that machine, inside the project folder:\n"
        "```bash\n"
        ".venv/bin/python accounts.py add work\n"
        "```",
    "📊 **وضعیت**": "📊 **Status**",
    "- سیستم: `{0}`": "- Machine: `{0}`",
    "- اکانت: `{0}`": "- Account: `{0}`",
    "- پوشه: `{0}`": "- Folder: `{0}`",
    "- چت: {0}": "- Chat: {0}",
    "- شناسه: `{0}`": "- ID: `{0}`",
    "- این چت: {0}": "- This chat: {0}",
    "- مدل: {0}": "- Model: {0}",
    "- دسترسی: {0}": "- Permissions: {0}",
    "❌ در دسترس نیست": "❌ unreachable",
    "- اتصال کلاد: {0}": "- Claude connection: {0}",
    "- کارهای دیگر در حال اجرا: {0}": "- Other work in progress: {0}",
    "مدل: `{0}`": "Model: `{0}`",
    "مسیر فایل را بنویس، مثلاً: `/file src/main.py`":
        "Add the file's path, for example: `/file src/main.py`",
    "⚠️ فایل بزرگ‌تر از ۵۰ مگابایت است.": "⚠️ The file is larger than 50 MB.",
    "اطلاع‌رسانی‌ها به همین چت می‌آید.": "Alerts now come to this chat.",
    "۱. بات را در کانالت ادمین کن (با اجازهٔ ارسال پیام).\n"
        "۲. یک پست از همان کانال را اینجا فوروارد کن.\n"
        "\n"
        "برای لغو: `/channel off`":
        "1. Make the bot an admin of your channel (allowed to post).\n"
        "2. Forward a post from that channel here.\n"
        "\n"
        "To cancel: `/channel off`",
    "✅ اطلاع‌رسانی سیستم به این کانال وصل شد.":
        "✅ Machine alerts are now connected to this channel.",
    "⚠️ بات نمی‌تواند در این کانال بنویسد: {0}": "⚠️ The bot cannot post in this channel: {0}",
    "✅ هشدارها به کانال «{0}» می‌رود. خروجی کلاد همین‌جا می‌ماند.":
        "✅ Alerts now go to the channel \"{0}\". Claude's output stays here.",
    "⚠️ بات‌ها فقط فایل تا ۲۰ مگابایت را می‌توانند دریافت کنند.":
        "⚠️ Bots can only receive files up to 20 MB.",
    "این فایل را بررسی کن.": "Review this file.",
    "{0}\n\nفایل پیوست: {1}": "{0}\n\nAttached file: {1}",
    "⚠️ ویس باید کمتر از {0} دقیقه و ۲۰ مگابایت باشد.":
        "⚠️ Voice messages must be under {0} minutes and 20 MB.",
    "⚠️ تبدیل ویس روی این سیستم نصب نیست. `./install.sh` را دوباره بزن.":
        "⚠️ Voice recognition is not installed on this machine. Run `./install.sh` again.",
    "🎙 در حال تبدیل ویس به متن...": "🎙 Turning your voice message into text...",
    "🎙 اولین ویس است؛ مدل تشخیص گفتار دانلود می‌شود (حدود ۱.۶ گیگابایت)...":
        "🎙 First voice message: downloading the speech model (about 1.6 GB)...",
    "⚠️ تبدیل ویس انجام نشد: {0}\nدوباره بفرست یا متنش را تایپ کن.":
        "⚠️ The voice message could not be converted: {0}\nSend it again or type it.",
    "🎙 حرفی در این ویس تشخیص داده نشد.": "🎙 No speech was recognised in this voice message.",
    "▶️ اجرا": "▶️ Run",
    "❌ لغو": "❌ Cancel",
    "📋 کپی برای اصلاح": "📋 Copy to correct",
    "🎙 **متن ویس**\n{0}\n\n💬 {1}\nاگر اشتباهی دارد، متن درست را تایپ کن.":
        "🎙 **What I heard**\n{0}\n\n💬 {1}\nIf something is wrong, type the correct text.",
    "🕰 این پیام وقتی سیستم در دسترس نبود یا سیستم دیگری فعال بود رسیده:\n"
        "\n"
        "{0}\n"
        "\n"
        "در `{1}` روی {2} اجرا شود؟":
        "🕰 This message arrived while the machine was unavailable or another one was active:\n"
        "\n"
        "{0}\n"
        "\n"
        "Run it in `{1}` on {2}?",
    "این نوع پیام پشتیبانی نمی‌شود. متن، ویس، عکس یا فایل بفرست.":
        "This kind of message is not supported. Send text, voice, a photo or a file.",
    "ثبت شد": "Saved",
    "این درخواست دیگر فعال نیست.": "This request is no longer active.",
    "این کار دیگر در حال اجرا نیست.": "This work is no longer running.",
    "این چت همین حالا در حال کار است.": "This chat is already working.",
    "این دکمه منقضی شده. دستور را دوباره بفرست.":
        "This button has expired. Send the command again.",
    "↪️ **چت فعال عوض شد.**": "↪️ **Active chat changed.**",
    "⚠️ این چت پیدا نشد.": "⚠️ This chat was not found.",
    "ادامه بده": "Continue",
    "⚡ `/{0}`\nدر چت فعال اجرا شود؟\n💬 {1}": "⚡ `/{0}`\nRun it in the active chat?\n💬 {1}",
    "⬅️ برگشت": "⬅️ Back",
    "❌ ویس لغو شد.": "❌ Voice message cancelled.",
    "⚠️ این پوشه دیگر وجود ندارد.": "⚠️ This folder no longer exists.",
    "↩️ **چت انتخاب شد.** پیام بعدی همین را ادامه می‌دهد.":
        "↩️ **Chat selected.** Your next message continues it.",
    "👤 **اکانت فعال: {0}**": "👤 **Active account: {0}**",
    "کمتر از یک دقیقه": "less than a minute",
    "{0} ساعت و {1} دقیقه": "{0} h {1} min",
    "{0} دقیقه": "{0} min",
    "🔌 اتصال سیستم به تلگرام حدود {0} قطع بود و دوباره وصل شد.":
        "🔌 This machine lost Telegram for about {0} and is connected again.",
    "😴 سیستم حدود {0} در خواب یا بی‌پاسخ بود و دوباره فعال شد.":
        "😴 This machine was asleep or unresponsive for about {0} and is back.",
    "✅ اتصال به کلاد دوباره برقرار شد.": "✅ The connection to Claude is back.",
    "⚠️ سیستم به سرور کلاد دسترسی ندارد. VPN را بررسی کن.":
        "⚠️ This machine cannot reach Claude. Check the VPN.",
    "🔌 سیستم به برق وصل شد.": "🔌 Plugged in.",
    "🔋 سیستم از برق جدا شد. شارژ: {0}٪": "🔋 Unplugged. Battery: {0}%",
    "🪫 شارژ سیستم کم است: {0}٪": "🪫 Battery low: {0}%",
    "تنظیمات کامل نیست. اول اجرا کن: uv run setup.py":
        "Setup is incomplete. First run: uv run setup.py",
    "دستور claude پیدا نشد. Claude Code را نصب کن یا CLAUDE_CLI را در .env بگذار.":
        "The claude command was not found. Install Claude Code or set CLAUDE_CLI in .env.",
    "🔴 بات روی این سیستم خاموش شد.": "🔴 The bot on this machine was shut down.",
    "🎛 **کنترل روی {0} است**": "🎛 **{0} now has control**",
    "\nآخرین فعالیت قبلی: {0} پیش": "\nLast active: {0} ago",
    "🟢 {0} آنلاین شد و بات آماده است.{1}": "🟢 {0} is online and the bot is ready.{1}",
    "🖥 <b>سیستم‌ها</b>": "🖥 <b>Machines</b>",
    " (فعال)": " (active)",
    " (آفلاین)": " (offline)",
    "{0} همین حالا فعال است.": "{0} is already active.",
    "{0} آفلاین است.": "{0} is offline.",
    "سیستمی که این دکمه را ساخته آفلاین است.": "The machine that made this button is offline.",
    "انتقال به {0}...": "Switching to {0}...",
    "🔴 از سیستم {0} بیش از {1} دقیقه خبری نیست (خاموشی، خواب، یا قطع اینترنت و VPN).":
        "🔴 No sign of {0} for more than {1} minutes (powered off, asleep, or no internet/VPN).",
    "🔁 {0} در دسترس نیست؛ کنترل خودکار به {1} منتقل شد.":
        "🔁 {0} is unavailable; {1} took over automatically.",
    "⚠️ برنامهٔ دیگری با همین توکن پیام می‌گیرد. نام سیستم‌ها باید متفاوت باشد.":
        "⚠️ Another program is receiving messages with this token. Machine names must differ.",
    "نامشخص": "unknown",
    "❌ وارد نشده": "❌ not signed in",
    "✅ واردشده": "✅ signed in",
    "تغییر زبان": "Change language",
    "🌐 **زبان بات را انتخاب کن**": "🌐 **Choose the bot's language**",
    "\nاز گوشی خودت این کد را به @{0} بفرست:  {1}\nمنتظرم...":
        "\nFrom your own phone, send this code to @{0}:  {1}\nWaiting...",
    "شناسهٔ مالک (در بات /add را بزن): ":
        "Owner ID (send /add to the bot to see it): ",
    "سیستمی با نام {0} همین حالا آنلاین است. دوباره اجرا کن و نام دیگری بگذار.":
        "A machine named {0} is online right now. Run this again with another name.",
    "فایل .env وجود دارد. بازنویسی شود؟ [y/N] ":
        ".env already exists. Overwrite it? [y/N] ",
    "نام این سیستم، مثل laptop یا server [{0}]: ":
        "Name of this machine, such as laptop or server [{0}]: ",
    "نام فقط حروف انگلیسی، عدد، - و _ باشد (حداکثر ۲۰ نویسه).":
        "Use only letters, digits, - and _ (at most 20 characters).",
    "بات روی سیستم دیگری فعال است؟ [y/N] ":
        "Is the bot already running on another machine? [y/N] ",
    "توکن BotFather (هنگام تایپ دیده نمی‌شود): ":
        "BotFather token (hidden while typing): ",
    "پروکسی تلگرام، مثل socks5://127.0.0.1:1080 (معمولاً خالی): ":
        "Telegram proxy, such as socks5://127.0.0.1:1080 (usually empty): ",
    "پروکسی HTTP کلاد، مثل http://127.0.0.1:8080 (معمولاً خالی): ":
        "HTTP proxy for Claude, such as http://127.0.0.1:8080 (usually empty): ",
    "لینک healthchecks.io (اختیاری): ":
        "healthchecks.io ping URL (optional): ",
    "✅ اتصال تأیید شد. نصب {0} ادامه دارد.":
        "✅ Paired. Setting up {0}...",
    "✅ تنظیمات در .env ذخیره شد.":
        "✅ Settings saved to .env.",
    "نام فقط حروف انگلیسی، عدد، - و _ (حداکثر ۲۰ نویسه) و غیر از default باشد.":
        "Use only letters, digits, - and _ (at most 20 characters), and not \"default\".",
    "دستور claude پیدا نشد.":
        "The claude command was not found.",
}
