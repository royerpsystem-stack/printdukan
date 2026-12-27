"""Dukaan ke Windows PC par chalne wala print program."""
import os, sys, json, time, subprocess, tempfile
import requests
TEST = "test" in sys.argv[1:]   # bina printer ke jaanch
if not TEST:
    import win32print

HERE = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
CFG = os.path.join(HERE, "config.json")
SUMATRA = os.path.join(getattr(sys, "_MEIPASS", HERE), "SumatraPDF.exe")  # exe ke andar juda hua
# Windows paper codes
PAPERS = {1: "Letter", 5: "Legal", 8: "A3", 9: "A4", 11: "A5"}
DC_PAPERS, DC_COLORDEVICE = 2, 32

def printers():
    flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
    skip = ("pdf", "xps", "onenote", "fax")
    return [p[2] for p in win32print.EnumPrinters(flags) if not any(s in p[2].lower() for s in skip)]

def setup():
    found = printers()
    if not found:
        sys.exit("Koi printer nahi mila. Pehle printer ka driver install karein.")
    for i, name in enumerate(found, 1):
        print(i, name)
    n = int(input("Printer number chunein: ")) if len(found) > 1 else 1
    server, _, token = input("Dashboard wala SETUP CODE paste karein: ").strip().partition("|")
    cfg = {"server": server.rstrip("/"), "token": token, "printer": found[n - 1]}
    if not cfg["server"].startswith("https://") and "localhost" not in cfg["server"]:
        sys.exit("Address https:// se shuru hona chahiye.")
    with open(CFG, "w") as f:
        json.dump(cfg, f)
    autostart()
    return cfg

def autostart():
    """PC chalu hote hi program khud shuru ho."""
    if getattr(sys, "frozen", False):
        folder = os.path.join(os.environ["APPDATA"], r"Microsoft\Windows\Start Menu\Programs\Startup")
        with open(os.path.join(folder, "PrintDukaan.bat"), "w") as f:
            f.write(f'@start "" "{sys.executable}"\n')

def capabilities(name):
    if TEST:
        return {"printer": "TEST (nakli printer)", "color": True, "papers": ["A4", "A3"]}
    h = win32print.OpenPrinter(name)
    try:
        port = win32print.GetPrinter(h, 2)["pPortName"]
    finally:
        win32print.ClosePrinter(h)
    codes = win32print.DeviceCapabilities(name, port, DC_PAPERS) or []
    color = win32print.DeviceCapabilities(name, port, DC_COLORDEVICE) == 1
    return {"printer": name, "color": color, "papers": [PAPERS[c] for c in codes if c in PAPERS]}

def print_job(cfg, headers, job):
    r = requests.get(f"{cfg['server']}/api/agent/file/{job['id']}", headers=headers, timeout=60)
    r.raise_for_status()
    fd, path = tempfile.mkstemp(suffix=".pdf")
    with os.fdopen(fd, "wb") as f:
        f.write(r.content)
    if TEST:
        out = os.path.join(HERE, "test-prints")
        os.makedirs(out, exist_ok=True)
        name = f"{job['paper']}_{job['mode']}_{int(job['copies'])}copy_{int(time.time())}.pdf"
        os.replace(path, os.path.join(out, name))
        print("Nakli print ban gaya:", name)
        return
    try:
        color = "color" if job["mode"] == "color" else "monochrome"
        settings = f"{int(job['copies'])}x,{color},paper={job['paper']},fit"
        subprocess.run([SUMATRA, "-print-to", cfg["printer"], "-print-settings", settings, "-silent", path],
                       check=True, timeout=300)
    finally:
        os.remove(path)

def main():
    if TEST:
        cfg = {"server": "http://localhost:5000", "printer": "TEST",
               "token": input("Dashboard wala token paste karein: ").strip()}
    else:
        if not os.path.exists(SUMATRA):
            sys.exit("SumatraPDF.exe isi folder me rakhein.")
        cfg = json.load(open(CFG)) if os.path.exists(CFG) else setup()
    headers = {"Authorization": "Bearer " + cfg["token"]}
    print("Chalu hai. Printer:", cfg["printer"], "- is window ko band na karein.")
    while True:
        try:
            r = requests.post(cfg["server"] + "/api/agent/poll", headers=headers,
                              json=capabilities(cfg["printer"]), timeout=30)
            r.raise_for_status()
            job = r.json()["job"]
            if job:
                result = {"ok": True}
                try:
                    print_job(cfg, headers, job)
                except Exception as e:
                    result = {"ok": False, "error": str(e)}
                requests.post(f"{cfg['server']}/api/agent/done/{job['id']}", headers=headers,
                              json=result, timeout=30).raise_for_status()
                print("Job:", result)
        except Exception as e:
            print("Dikkat:", e)
        time.sleep(5)

if __name__ == "__main__":
    main()
