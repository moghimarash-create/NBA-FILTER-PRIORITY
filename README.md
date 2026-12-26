# NBA-FILTER-PRIORITY · بسکتبال NBA (Phase 1 Research Clone)

سامانه تحقیقاتی ۹۴ ستونی پیش‌بینی مسابقات بسکتبال **NBA** بر پایه مقایسه مستقیم دو حالت جمتریا (`FULL_NAME` در برابر `TRICODE`) با قیف اولویت تک‌بازی (`Single-Game Funnel`, `min_samples = 5`)، توافق مرجع ۳تایی (`ens_ref3_aligned`)، جدول مرجع قفل‌شده ۳۰ تیم و مختصات استادیوم‌ها، و رابط ۵تبه فارسی RTL (بدون هیچ‌گونه وابستگی به Kalshi یا yfinance).

## ویژگی‌های معماری فاز ۱
- **جداسازی مطلق از Kalshi و yfinance**: صفر تماس شبکه با Kalshi API، صفر نیاز به کلیدهای Kalshi، و دریافت مستقیم برنامه و نتایج رسمی بازی‌ها از `cdn.nba.com`.
- **فرمول قفل‌شده جمتریا (`backend/nba_gematria.py`)**: نگاشت ۲۶ حرفی `EnglishGem` بدون حساسیت به حروف بزرگ/کوچک و تبدیل `DEG1 = Home % 360`، `DEG2 = Away % 360` و `DEG3 = (Home + Away) % 360`.
- **سوییچ دوتایی مقایسه حالت جمتریا (`FULL_NAME` vs `TRICODE`)**:
  - دو جدول مستقل Parquet روی `/app/data/nba_fullname.parquet` و `/app/data/nba_tricode.parquet`
  - اسلات‌های اولویت مستقل در `/app/data/priority_chains.json` شامل پایه ۱..۵ قفل‌شده، کشف ۱، کشف ۲ و ۶ فرمول توافقی از جمله `ens_ref3_aligned` و `tricode_ens_ref3_aligned`.
- **جدول مرجع ۳۰ تیم و افق استادیوم میزبان (`backend/nba_arenas_config.py` + `backend/nba_astro_builder.py`)**: محاسبه ۱۰۰٪ منطبق با پایپ‌لاین ۹۴ ستونی مرجع با `pyswisseph` (`ASC`، `MC`، ساعات سیاره‌ای محلی، دکان‌ها، `GEO-FIG` چهاررقمی با حفظ صفر ابتدایی و زوایا نسبت به `DEG1/DEG2/DEG3`).
- **کلید یکتای چندبازی (`game_id`) و گارد صفر نشت داده**: در تمام بک‌تست‌ها و قیف اولویت، منحصراً بازی‌های پایان‌یافته (`Actual_Dir in ('UP', 'DOWN')`) با `Game_Date_ET < Target_Game_Date_ET` وارد محاسبه می‌شوند (`N = N_UP + N_DOWN`).
- **موتور رسمی نتایج (`backend/nba_results_updater.py`)**: تسویه جراحی‌شده فقط روی ۷ سلول نتیجه برای بازی‌های `gameStatus == 3` (`Final` با احتساب `OT`) و صفر تغییر روی ۸۷ ستون غیرقیمتی.

## اجرا و تست محلی
```bash
# اجرای تست‌های واحد و یکپارچه
pytest -q

# بیلد فرانت‌اند ۵تبه فارسی RTL
npm --prefix frontend run build

# اجرای سرور
DATA_DIR=./data PORT=8080 uvicorn backend.main:app --host 0.0.0.0 --port 8080
```
