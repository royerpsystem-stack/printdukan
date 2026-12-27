# Print Dukaan – setup

## 1. Website (ek hi baar, sab dukaano ke liye)
Python hosting par `server` folder daalein jisme HTTPS ho aur disk data save rakhe (VPS ya persistent disk).

    pip install -r requirements.txt
    ADMIN_CODE=apna-lamba-code waitress-serve --port=5000 --url-scheme=https app:app

Reverse proxy asli domain (Host header) aage bheje, warna QR me galat address banega.

Testing ke liye `DEMO=1` lagayein (bina paise ke order pass hota hai). Asli dukaan me kabhi na lagayein.

## 2. Har dukaan
1. `https://aapka-domain/register` par admin code se dukaan banayein.
2. Windows PC par printer ka driver install karein aur ek test page nikaalein.
3. Python (python.org) install karein.
4. SumatraPDF ka portable version (sumatrapdfreader.org) `agent` folder me `SumatraPDF.exe` naam se rakhein.
5. `start.bat` chalayein, printer chunein, website aur token daalein.
6. Dashboard me rate aur Razorpay keys bharein, QR print karke counter par lagayein.

## Dhyan dein
- Har dukandar ka apna Razorpay account hoga, paisa seedha usi ko jayega.
- Pehle Razorpay ki test keys (rzp_test_...) se jaanchein.
- "done" ka matlab print Windows ko bhej diya gaya. Kagaz atakne/khatam hone par dukandar dekhe; refund Razorpay dashboard se karein.
- PC band ya sleep hoga to grahak ko "Printer band hai" dikhega.
- `data` folder ka backup rakhein, usme Razorpay secret bhi save hota hai.

## Bina printer ke apne PC par test
1. Python install karein ("Add to PATH" tick karein).
2. `1-test-website.bat` chalayein, browser me http://localhost:5000/register kholein, admin code `test123`.
3. `2-test-printer.bat` chalayein, dashboard wala token paste karein.
4. Dashboard refresh karke rate bharein, phir QR ke neeche wala link kholkar order karein.
5. "Print" `agent/test-prints` folder me PDF ban kar aayega (ye asli colour/copies nahi dikhata, sirf file ke naam me likhta hai).

Ye test mode sirf apne ghar/dukaan ke network par chalayein, internet par nahi.

## Aasaan tarika: GitHub + Render
1. github.com par private repository banayein, is folder ke andar ki saari cheezein upload karein (`.github` folder bhi).
2. render.com par GitHub se login karein: New > Blueprint > repository chunein, ADMIN_CODE likhein, Apply.
3. Mile hue link ke aage `/register` lagakar dukaan banayein.
4. GitHub > Actions > Build PrintDukaan.exe > Run workflow. Poora hone par Artifacts se download karein.
5. Dukaan ke PC par zip nikaal kar PrintDukaan.exe chalayein, printer chunein, dashboard ka SETUP CODE paste karein. Ye PC chalu hone par khud shuru hoga.

Asli dukaan se pehle: Render par paid plan lein, Disk jodein (mount path `/var/data`), env me `DATA_DIR=/var/data` dein aur `DEMO` hatayein.

SumatraPDF GPLv3 software hai (sumatrapdfreader.org), exe ke saath juda hai.
