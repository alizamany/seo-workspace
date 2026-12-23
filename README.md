# SEO Workspace

داشبورد لوکال پروژه‌های سئو با دادهٔ سرچ کنسول از MarketMetrik. به سرور ابری، API پولی یا نصب پکیج نیاز ندارد؛ فقط Python 3.9 یا بالاتر.

## اجرا

```bash
python app/server.py
```

مرورگر روی `http://127.0.0.1:8765` باز می‌شود. در مک و لینوکس شاید لازم باشد `python3` بنویسید.

## گرفتن داده

**مستقیم:** فایل `.env.example` را با نام `.env` کپی کنید و آدرس MCP را در `MARKETMETRIK_MCP_URL` بگذارید. این همان URL کانکتور MarketMetrik در تنظیمات Connectors در Claude است. سپس در بخش «داده‌ها» دکمهٔ «گرفتن داده» را بزنید.

**دستی:** در بخش «داده‌ها» درخواست آماده را کپی کنید، در Claude اجرا کنید و پاسخ را برگردانید. فایل JSON خام MCP را مستقیم در پوشهٔ `snapshots` هم می‌توانید بگذارید.

هر واکشی با زمان ثبت می‌شود. درخواست یکسان تا ۲۴ ساعت از کش خوانده می‌شود (`CACHE_TTL_HOURS`).

## خط فرمان

```bash
python scripts/fetch.py --project my-client --days 28
```

```bash
python scripts/pack_context.py --project my-client --playbook content-refresh --limit-pages 25 --limit-cannibal 20
```

Playbookها: `cannibalization`، `content-refresh`، `brief`، `monthly-report`، `query-drop` و `title-meta`. خروجی در `exports/<project>-<playbook>-<timestamp>.md` و یک نسخهٔ HTML راست‌به‌چپ کنار آن ذخیره می‌شود.

## سفارشی‌سازی

- قوانین همهٔ پروژه‌ها: `AGENTS.md`
- قوانین هر سایت: `projects/<slug>/rules.md`
- افزودن playbook: یک فایل Markdown تازه در `playbooks/`. متغیرها: `{{site}}`، `{{project}}`، `{{period}}`، `{{previous_period}}`، `{{query}}`، `{{url}}`، `{{language}}`. متن شرطی: `{{#query}}…{{/query}}` و `{{^query}}…{{/query}}`

## منطق عددی

| مورد | تعریف |
|---|---|
| افت صفحه | مرتب بر اساس بیشترین کلیک ازدست‌رفته |
| بیشترین نمایش بدون کلیک | صفحه‌های با کلیک صفر، از میان ۲۰۰ صفحهٔ پرنمایش |
| نزدیک صفحهٔ اول | جایگاه ۵ تا ۲۰ |
| هم‌خوری | یک عبارت با دو URL یا بیشتر؛ املاهای مختلف فارسی یکی حساب می‌شوند |
| شدت هم‌خوری | سهم نمایش صفحهٔ دوم: قوی از ۳۵٪، متوسط از ۲۰٪، ضعیف کمتر از آن |

این آستانه‌ها قاعدهٔ تجربی‌اند و در `scripts/normalize.py` تغییر می‌کنند.

## اجرا روی VPS

`deploy/docker-compose.yml` برای سروری است که Traefik دارد. متغیرها: `APP_COMMIT` (شناسهٔ کامل کامیت)، `APP_REPO` (به شکل `owner/repo`)، `PUBLIC_HOST` و در صورت نیاز `MARKETMETRIK_MCP_URL`. بار اول یک رمز تصادفی ساخته و در لاگ کانتینر چاپ می‌شود. داده‌ها در volume می‌مانند و با به‌روزرسانی پاک نمی‌شوند.

## ایمنی

- فقط چهار ابزار خواندنی MCP مجازند: `gsc_list_sites`، `gsc_query`، `gsc_compare_periods` و `gsc_opportunities`.
- سرور به‌طور پیش‌فرض فقط روی `127.0.0.1` است و درخواست سایت‌های دیگر را رد می‌کند. با `HOST=0.0.0.0` ورود با رمز اجباری است و باید پشت HTTPS باشد.
- برنامه هیچ داده‌ای حذف نمی‌کند. حذف پروژه یا اسنپ‌شات با پاک کردن پوشه‌اش انجام می‌شود.

## تست

```bash
python -m unittest discover tests
```
