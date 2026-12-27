# Kombi-Wächter (Papier) – Ahmed + Claude, seit 27.12.2026
# Rechnet die BTC-5m-Kombis wie im Backtest (kombi_tp.py) und meldet sie per Telegram.
# Alarm:  BUY  Hammer + Sweep        15–22 Uhr Berlin
#         SELL rot + Decke + VWAP    22–24 Uhr Berlin (Nacht-Test bis 24.01.2027)
# Extra: Gold-Filter 09:05 (Asien < -0,5 %) und 15:05 (London > +0,5 %), Wochen-Bilanz So ab 18 Uhr.
# Journal: alle Kombi-Signale 07–24 Uhr werden notiert und automatisch ausgewertet (TP 2R / SL 1,5 ATR / 4h Zeit-Stop).
import json, os, sys, time, datetime as dt, urllib.request, urllib.parse, bisect

SYMBOL = "BTCUSDT"
API = "https://data-api.binance.vision/api/v3/klines"
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "state.json")
SL_ATR, TP_R, MAX_BARS = 1.5, 2.0, 48
RISIKO_USD, MAX_POS_USD = 100, 50000
TEST = os.environ.get("TEST_MODUS") == "1"           # manueller Lauf: Testnachricht
BACKTEST_TAGE = int(os.environ.get("BACKTEST_TAGE", "0"))  # lokal: alte Tage nachrechnen, nichts senden

# ---------- Zeit (Europe/Berlin ohne tzdata) ----------
def _letzter_sonntag(j, m):
    d = dt.date(j, m, 31 if m in (3, 10) else 30)
    return d - dt.timedelta(days=(d.weekday() + 1) % 7)
def berlin(ms):
    u = dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc).replace(tzinfo=None)
    a = dt.datetime.combine(_letzter_sonntag(u.year, 3), dt.time(1))
    b = dt.datetime.combine(_letzter_sonntag(u.year, 10), dt.time(1))
    return u + dt.timedelta(hours=2 if a <= u < b else 1)

# ---------- Daten ----------
def hole(iv, limit=1000, end=None):
    q = {"symbol": SYMBOL, "interval": iv, "limit": limit}
    if end: q["endTime"] = end
    url = API + "?" + urllib.parse.urlencode(q)
    for v in range(3):
        try:
            return json.loads(urllib.request.urlopen(url, timeout=20).read())
        except Exception as e:
            err = e; time.sleep(3)
    raise err
def hole_lang(iv, n):
    out = hole(iv, 1000)
    while len(out) < n:
        alt = hole(iv, 1000, out[0][0] - 1)
        if not alt: break
        out = alt + out
    return out

# ---------- Indikatoren (identisch zum Backtest) ----------
def ema(a, L):
    r = []; al = 2 / (L + 1); m = None
    for x in a: m = x if m is None else m + al * (x - m); r.append(m)
    return r
def rma(a, L):
    r = []; m = None
    for i, x in enumerate(a):
        if i < L - 1: r.append(None); continue
        m = sum(a[i - L + 1:i + 1]) / L if m is None else (m * (L - 1) + x) / L
        r.append(m)
    return r
def sma(a, L):
    n = len(a); r = [None] * n; s = 0
    for i in range(n):
        s += a[i]
        if i >= L: s -= a[i - L]
        if i >= L - 1: r[i] = s / L
    return r

def signale(k, h):
    t = [x[0] for x in k]; o = [float(x[1]) for x in k]; hi = [float(x[2]) for x in k]
    lo = [float(x[3]) for x in k]; c = [float(x[4]) for x in k]; v = [float(x[5]) for x in k]
    n = len(c)
    tr = [hi[0] - lo[0]] + [max(hi[i] - lo[i], abs(hi[i] - c[i - 1]), abs(lo[i] - c[i - 1])) for i in range(1, n)]
    atr = rma(tr, 14)
    vw = []; day = None
    for i in range(n):
        d = t[i] // 86400000
        if d != day: day = d; pv = 0; vv = 0
        pv += (hi[i] + lo[i] + c[i]) / 3 * v[i]; vv += v[i]; vw.append(pv / vv if vv else c[i])
    sp = [hi[i] - lo[i] for i in range(n)]; kb = [abs(c[i] - o[i]) for i in range(n)]
    ob = [hi[i] - max(o[i], c[i]) for i in range(n)]; ub = [min(o[i], c[i]) - lo[i] for i in range(n)]
    km = sma(kb, 14); km = [km[i] if km[i] is not None else kb[i] for i in range(n)]
    hc = [float(x[4]) for x in h]; he = ema(hc, 200); ht = [x[0] for x in h]
    def h1auf(ts):
        j = bisect.bisect_right(ht, ts) - 2
        return hc[j] > he[j]
    out = []
    for i in range(60, n):
        if atr[i] is None or sp[i] <= 0: continue
        gr = c[i] > o[i]; rt = c[i] < o[i]
        hamL = ub[i] >= 2 * max(kb[i], sp[i] * 0.05) and ub[i] >= 0.6 * sp[i] and ob[i] <= 0.25 * sp[i]
        hamS = ob[i] >= 2 * max(kb[i], sp[i] * 0.05) and ob[i] >= 0.6 * sp[i] and ub[i] <= 0.25 * sp[i]
        engL = gr and c[i-1] < o[i-1] and c[i] >= o[i-1] and o[i] <= c[i-1] and kb[i] > kb[i-1] and kb[i] >= 0.8 * km[i]
        stL = c[i-2] < o[i-2] and kb[i-2] >= km[i] and kb[i-1] <= 0.35 * kb[i-2] and gr and c[i] > (o[i-2] + c[i-2]) / 2
        engS = rt and c[i-1] > o[i-1] and c[i] <= o[i-1] and o[i] >= c[i-1] and kb[i] > kb[i-1] and kb[i] >= 0.8 * km[i]
        stS = c[i-2] > o[i-2] and kb[i-2] >= km[i] and kb[i-1] <= 0.35 * kb[i-2] and rt and c[i] < (o[i-2] + c[i-2]) / 2
        duS = c[i-1] > o[i-1] and kb[i-1] >= km[i] and rt and c[i] < (o[i-1] + c[i-1]) / 2 and c[i] > o[i-1] and o[i] >= c[i-1]
        S = "Engulfing" if engS else "Morgenstern" if stS else "Hammer" if hamS else "Durchbruch" if duS else None
        a = atr[i]; E = c[i]; R = SL_ATR * a
        sw_lo = min(lo[i-48:i]); sw_hi = max(hi[i-48:i])
        std = berlin(t[i]).hour
        if not (7 <= std < 24): continue
        if hamL and not engL and not stL and min(lo[i], lo[i-1]) < sw_lo and c[i] > sw_lo:
            out.append(dict(t=t[i], seite="BUY", muster="Hammer + Sweep", E=E, sl=E - R, tp=E + TP_R * R,
                            alarm=15 <= std < 22, trend=h1auf(t[i])))
        if S and hi[i] >= sw_hi - 0.5 * a and c[i] < vw[i]:
            out.append(dict(t=t[i], seite="SELL", muster=S + " an der Decke, unter VWAP", E=E, sl=E + R, tp=E - TP_R * R,
                            alarm=std >= 22, trend=not h1auf(t[i])))
    return out, dict(t=t, hi=hi, lo=lo, c=c)

def auswerten(s, K):
    i0 = bisect.bisect_right(K["t"], s["t"])
    for j in range(i0, min(i0 + MAX_BARS, len(K["t"]))):
        if s["seite"] == "BUY":
            if K["lo"][j] <= s["sl"]: return "SL", -1.0
            if K["hi"][j] >= s["tp"]: return "TP", TP_R
        else:
            if K["hi"][j] >= s["sl"]: return "SL", -1.0
            if K["lo"][j] <= s["tp"]: return "TP", TP_R
    if i0 + MAX_BARS <= len(K["t"]):
        e = K["c"][i0 + MAX_BARS - 1]; R = abs(s["E"] - s["sl"])
        return "Zeit", round((e - s["E"]) / R * (1 if s["seite"] == "BUY" else -1), 2)
    return None, None

# ---------- Telegram ----------
def zahl(x): return f"{x:,.0f}".replace(",", ".")
def sende(text):
    tok = (os.environ.get("TELEGRAM_TOKEN") or "").strip(); cid = (os.environ.get("CHAT_ID") or "").strip()
    if not tok or not cid or BACKTEST_TAGE:
        print("[nicht gesendet]\n" + text); return
    data = urllib.parse.urlencode({"chat_id": cid, "text": text, "parse_mode": "HTML"}).encode()
    try:
        urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/sendMessage", data, timeout=20)
    except Exception as e:
        print("Telegram-Fehler:", type(e).__name__); sys.exit(1)

def nachricht(s):
    R = abs(s["E"] - s["sl"]); menge = min(RISIKO_USD / R, MAX_POS_USD / s["E"])
    zeit = berlin(s["t"] + 300000).strftime("%H:%M")
    kopf = "🟢 <b>PAPIER BUY</b>" if s["seite"] == "BUY" else "🔴 <b>PAPIER SELL</b> 🌙 Nacht-Test"
    return (f"👀 {kopf} · BTC\n{s['muster']} (5m-Kerze bis {zeit})\n\n"
            f"Entry ~<code>{zahl(s['E'])}</code>\nSL <code>{zahl(s['sl'])}</code>\nTP <code>{zahl(s['tp'])}</code> (2R)\n"
            f"Menge: {menge:.2f} BTC ≈ {RISIKO_USD} $ Risiko\n"
            f"1h-Trend: {'mit ✅' if s['trend'] else 'dagegen ⚠️'}\n\n"
            f"SL + TP sofort setzen. Entry verpasst = loslassen.\nNur Papier! Keine Anlageberatung.")

# ---------- Wochen-Bilanz ----------
def bilanz(st, jetzt):
    def zeile(lst):
        if not lst: return "keine"
        tp = sum(1 for x in lst if x["ergebnis"] == "TP"); r = sum(x["R"] for x in lst)
        return f"{len(lst)} Signale · {tp} TP · {round(tp / len(lst) * 100)} % · <b>{r:+.1f}R</b>"
    f = st["fertig"]; woche = [x for x in f if x["t"] >= jetzt - 7 * 86400000]
    def teil(lst):
        buy = [x for x in lst if x["seite"] == "BUY" and x["alarm"]]
        sell = [x for x in lst if x["seite"] == "SELL" and x["alarm"]]
        rest = [x for x in lst if not x["alarm"]]
        return f"🟢 BUY 15–22: {zeile(buy)}\n🔴🌙 SELL 22–24: {zeile(sell)}\n📒 außerhalb Alarmzeit: {zeile(rest)}"
    return (f"📊 <b>Wochen-Bilanz Kombi-Wächter</b>\n\n<b>Letzte 7 Tage</b>\n{teil(woche)}\n\n<b>Seit Start 27.12.</b>\n{teil(f)}\n\n"
            f"Noch offen: {len(st['offen'])}\n(1R = 100 $ Risiko · nur Papier · Keine Anlageberatung)")

# ---------- Gold (Yahoo GC=F, Fallback PAXG) ----------
def gold_session(tag, s_h, e_h):
    bars = []
    try:
        req = urllib.request.Request("https://query1.finance.yahoo.com/v8/finance/chart/GC=F?interval=5m&range=5d",
                                     headers={"User-Agent": "Mozilla/5.0"})
        r = json.loads(urllib.request.urlopen(req, timeout=20).read())["chart"]["result"][0]
        q = r["indicators"]["quote"][0]
        bars = [(ts * 1000, o, c) for ts, o, c in zip(r["timestamp"], q["open"], q["close"]) if o and c]
    except Exception as e:
        print("Yahoo Fehler:", type(e).__name__)
    if not bars:
        url = "https://data-api.binance.vision/api/v3/klines?symbol=PAXGUSDT&interval=5m&limit=500"
        bars = [(x[0], float(x[1]), float(x[4])) for x in json.loads(urllib.request.urlopen(url, timeout=20).read())]
    sel = [b for b in bars if berlin(b[0]).date() == tag and s_h <= berlin(b[0]).hour < e_h]
    if len(sel) < 12: return None
    return (sel[-1][2] - sel[0][1]) / sel[0][1] * 100

# ---------- Hauptlauf ----------
def main():
    k = hole_lang("5m", 1000 + BACKTEST_TAGE * 288)
    jetzt = int(time.time() * 1000)
    k = [x for x in k if x[6] < jetzt]          # nur geschlossene Kerzen
    h = hole("1h", 1000)
    sig, K = signale(k, h)
    st = json.load(open(STATE)) if os.path.exists(STATE) else {"letzte_kerze": 0, "offen": [], "fertig": []}
    if BACKTEST_TAGE:
        st = {"letzte_kerze": jetzt - BACKTEST_TAGE * 86400000, "offen": [], "fertig": []}
    if st["letzte_kerze"] == 0:                  # erster Lauf: nur ab jetzt
        st["letzte_kerze"] = K["t"][-2]
    neu = [s for s in sig if s["t"] > st["letzte_kerze"]]
    for s in neu:
        frisch = jetzt - (s["t"] + 300000) <= 20 * 60000   # max 20 Min alt -> Alarm, sonst nur Journal
        s["gemeldet"] = bool(s["alarm"] and frisch)
        if s["gemeldet"]: sende(nachricht(s))
        print("NEU", berlin(s["t"]).strftime("%d.%m %H:%M"), s["seite"], s["muster"], round(s["E"]), "Alarm" if s["alarm"] else "Journal",
              "" if frisch or not s["alarm"] else "(zu spät)")
        st["offen"].append(s)
    st["letzte_kerze"] = K["t"][-1]
    rest = []
    for s in st["offen"]:
        erg, r = auswerten(s, K)
        if erg is None: rest.append(s); continue
        s["ergebnis"], s["R"] = erg, r
        st["fertig"].append(s)
        print("FERTIG", berlin(s["t"]).strftime("%d.%m %H:%M"), s["seite"], erg, r)
        if s.get("gemeldet"):
            icon = "✅" if erg == "TP" else "❌" if erg == "SL" else "⏱️"
            sende(f"{icon} Papier {s['seite']} von {berlin(s['t'] + 300000).strftime('%d.%m %H:%M')} (Entry {zahl(s['E'])}): "
                  f"<b>{erg}</b> {r:+.1f}R")
    st["offen"] = rest
    jb = berlin(jetzt)
    # --- Wochen-Bilanz: Sonntag ab 18 Uhr, 1x ---
    if (jb.weekday() == 6 and jb.hour >= 18 and st.get("letzte_bilanz") != jb.strftime("%Y-%m-%d")) or os.environ.get("BILANZ_TEST") == "1":
        sende(bilanz(st, jetzt))
        if os.environ.get("BILANZ_TEST") != "1": st["letzte_bilanz"] = jb.strftime("%Y-%m-%d")
    # --- Gold-Filter (Ahmeds Regel seit 27.12.2026), Mo–Fr ---
    if jb.weekday() < 5 or os.environ.get("GOLD_TEST"):
        for name, s_h, e_h, ab, bis, grenze in (("Asien", 1, 9, (9, 5), (11, 0), -0.5), ("London", 9, 15, (15, 5), (17, 0), 0.5)):
            key = "gold_" + name + "_" + jb.strftime("%Y-%m-%d")
            zeit_ok = ab <= (jb.hour, jb.minute) < bis
            if os.environ.get("GOLD_TEST") == name: zeit_ok = True
            if not zeit_ok or st.get(key): continue
            try:
                p = gold_session(jb.date(), s_h, e_h)
            except Exception as e:
                print("Gold-Daten Fehler:", type(e).__name__); continue
            if p is None: continue
            print(f"Gold {name}: {p:+.2f} %")
            st[key] = round(p, 2)
            if name == "Asien" and p < grenze:
                sende(f"🥇⚠️ <b>Gold-Filter</b>\nAsien-Session (01–09): <b>{p:+.2f} %</b>\n→ heute in London (09–15) <b>keine Gold-Longs</b>.\n"
                      f"(Backtest: London fiel danach 59 % statt 53 %)\nKeine Anlageberatung.")
            if name == "London" and p > grenze:
                sende(f"🥇⚠️ <b>Gold-Filter</b>\nLondon-Session (09–15): <b>{p:+.2f} %</b>\n→ heute in New York (15–22) <b>keine Gold-Longs jagen</b>.\n"
                      f"(Backtest: NY fiel danach 59 % statt 53 %)\nKeine Anlageberatung.")
        for k_ in [k_ for k_ in st if k_.startswith("gold_") and k_[-10:] < (jb - dt.timedelta(days=7)).strftime("%Y-%m-%d")]:
            del st[k_]
    if TEST:
        f = st["fertig"]; tp = sum(1 for x in f if x["ergebnis"] == "TP")
        sende(f"🔧 Test: Kombi-Wächter läuft ✅\nBTC {zahl(K['c'][-1])}\nJournal: {len(f)} fertig ({tp} TP), {len(rest)} offen.")
    if not BACKTEST_TAGE:
        json.dump(st, open(STATE, "w"), indent=1)
    else:
        for s in st["fertig"]:
            print("  ", berlin(s["t"]).strftime("%d.%m %H:%M"), s["seite"], round(s["E"]), s["ergebnis"], s["R"], "ALARM" if s["alarm"] else "")

if __name__ == "__main__":
    main()
