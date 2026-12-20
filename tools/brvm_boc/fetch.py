"""Télécharge les BOC de brvm.org jour par jour (délai de 10 s demandé par robots.txt)."""
import json, os, sys, time, urllib.request, urllib.error
from datetime import date, timedelta
sys.path.insert(0, os.path.dirname(__file__))
from boc_parse import parse_pdf, plausible_value

OUT = sys.argv[1]; START = date.fromisoformat(sys.argv[2]); END = date.fromisoformat(sys.argv[3])
TMP = os.path.join(os.path.dirname(OUT), "tmp.pdf")
done = set()
if os.path.exists(OUT):
    done = {json.loads(l)["date"] for l in open(OUT) if l.strip()}
last = 0.0

def get(url):
    global last
    wait = last + 10 - time.monotonic()
    if wait > 0: time.sleep(wait)
    req = urllib.request.Request(url, headers={"User-Agent": "ACPO/1.0 (analyse de portefeuille)"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read()
            ok = r.headers.get_content_type() == "application/pdf" or data[:4] == b"%PDF"
            return data if ok else None
    except urllib.error.HTTPError as e:
        if e.code == 404: return None
        raise
    finally:
        last = time.monotonic()

d = END
while d >= START:
    if d.weekday() < 5 and d.isoformat() not in done:
        ds = d.strftime("%Y%m%d"); rec = {"date": d.isoformat(), "file": None}
        for name in (f"boc_{ds}_2.pdf", f"boc_{ds}.pdf"):
            url = f"https://www.brvm.org/sites/default/files/{name}"
            try:
                data = get(url)
            except Exception as exc:
                print(d, "erreur", exc, flush=True); data = None
            if data:
                open(TMP, "wb").write(data)
                try:
                    rows, idx, rej = parse_pdf(TMP)
                except Exception as exc:
                    print(d, "illisible", exc, flush=True); break
                rec.update(file=url, index=idx, rejected=rej, rows=[
                    {"s": r.symbol, "prev": r.prev, "open": r.open, "close": r.close, "chg": r.change_pct,
                     "vol": r.volume, "val": plausible_value(r), "susp": r.suspended} for r in rows])
                break
        with open(OUT, "a") as f: f.write(json.dumps(rec) + "\n")
        print(d, rec["file"] and os.path.basename(rec["file"]), len(rec.get("rows", [])), flush=True)
    d -= timedelta(days=1)
if os.path.exists(TMP): os.remove(TMP)
print("FIN", flush=True)
