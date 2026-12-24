import os, math, datetime as dt
import pandas as pd, yfinance as yf

SERMAYE = 100000
RISK = 0.005   # %0,5

def veri(h):
    g = yf.Ticker(h + ".IS").history(period="1y", auto_adjust=False).dropna(subset=["High", "Low", "Close"])
    c = g.Close.shift()
    tr = pd.concat([g.High - g.Low, (g.High - c).abs(), (g.Low - c).abs()], axis=1).max(axis=1)
    g["N"] = tr.ewm(alpha=1/20, adjust=False).mean().shift()   # dünkü ATR
    for k in (10, 20, 55):
        g[f"T{k}"] = g.High.rolling(k).max().shift()
        g[f"D{k}"] = g.Low.rolling(k).min().shift()
    return g

def onceki(g):
    """Önceki 20 günlük kırılım: 'acik', 'karli', 'zararli' veya None"""
    sonuc, poz = None, None
    for r in g.iloc[21:-1].itertuples():
        if poz:
            giris, stop = poz
            seviye = max(stop, r.D10)
            if r.Low <= stop or r.Low < r.D10:
                sonuc, poz = ("karli" if seviye > giris else "zararli"), None
        elif r.High > r.T20:
            poz = (r.T20, r.T20 - 2 * r.N)
    return "acik" if poz else sonuc

def sinyal(h, g, k):
    r = g.iloc[-1]
    seviye, N, p = r[f"T{k}"], r.N, r.Close
    if len(g) < 60 or not N > 0 or p <= seviye:
        return None
    neden = []
    if (p - seviye) / N > 0.5:
        neden.append("geç kalınmış")
    if k == 20:
        o = onceki(g)
        if o == "acik": neden.append("önceki kırılım açık")
        if o == "karli": neden.append("önceki kırılım kârlı")
    return [h, f"{k} gün", f"{p:.2f}", f"{seviye:.2f}", f"{N:.2f}",
            math.floor(min(SERMAYE * RISK / N, SERMAYE / p)), f"{p - 2 * N:.2f}",
            "OLUMSUZ: " + ", ".join(neden) if neden else "OLUMLU"]

def islem(x, g):
    f, N, sistem = float(x.fiyat), float(x.atr), int(x.sistem)
    k = 10 if sistem == 20 else 20
    alimlar, cikis, neden = [f], None, ""
    for tarih, r in g[g.index.date > pd.to_datetime(x.tarih, dayfirst=True).date()].iterrows():
        stop = alimlar[-1] - 2 * N
        if r.Low <= stop or r.Low < r[f"D{k}"]:
            cikis = min(max(stop, r[f"D{k}"]), r.Open)
            neden = f"{k} günlük dip" if r[f"D{k}"] > stop else "stop"
            break
        while len(alimlar) < 4 and r.High >= f + len(alimlar) * N / 2:
            alimlar.append(max(f + len(alimlar) * N / 2, r.Open))
    birim = math.floor(min(SERMAYE * RISK / N, SERMAYE / f))
    lot = birim * len(alimlar)
    ort = sum(alimlar) / len(alimlar)
    son = cikis if cikis is not None else g.Close.iloc[-1]
    seviye = max(alimlar[-1] - 2 * N, g.Low.iloc[-k:].min())
    durum = f"KAPANDI ({neden}) {cikis:.2f}" if cikis is not None else f"AÇIK, çıkış {seviye:.2f}"
    sonraki = f"{f + len(alimlar) * N / 2:.2f}" if cikis is None and len(alimlar) < 4 else "-"
    return [x.hisse, f"{len(alimlar)}/4", lot, f"{ort:.2f}", f"{son:.2f}", f"{(son - ort) * lot:,.0f}", sonraki, durum]

def tablo(baslik, kolonlar, satirlar):
    if not satirlar:
        return f"<h2>{baslik}</h2><p>Kayıt yok.</p>"
    t = pd.DataFrame(satirlar, columns=kolonlar).to_html(index=False, border=0)
    return f"<h2>{baslik}</h2><div>{t}</div>"

def main():
    hisseler = [s.strip().upper() for s in open("hisseler.txt") if s.strip()]
    islemler = pd.read_csv("islemler.csv", dtype=str).dropna()
    islemler["hisse"] = islemler.hisse.str.strip().str.upper()
    veriler, hata = {}, []
    for h in dict.fromkeys(hisseler + list(islemler.hisse)):
        try:
            g = veri(h)
            if g.empty: raise ValueError
            veriler[h] = g
        except Exception:
            hata.append(h)
    sinyaller = [s for h in hisseler if h in veriler for k in (20, 55) if (s := sinyal(h, veriler[h], k))]
    sinyaller.sort(key=lambda s: s[-1] != "OLUMLU")
    pozlar = [islem(x, veriler[x.hisse]) for x in islemler.itertuples() if x.hisse in veriler]
    saat = dt.datetime.utcnow() + dt.timedelta(hours=3)
    html = ('<!doctype html><html lang="tr"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Kaplumbağa Takip</title><style>body{font-family:sans-serif;margin:12px;background:#f6f5f1}h1,h2{color:#12355b}'
            'div{overflow-x:auto}table{border-collapse:collapse;background:#fff;width:100%}td,th{padding:8px;border-bottom:1px solid #ddd;text-align:left;white-space:nowrap}th{background:#12355b;color:#fff}</style>'
            f'<h1>Kaplumbağa Takip</h1><p>Güncelleme: {saat:%d.%m.%Y %H:%M}</p>'
            + tablo("İşlemlerim", ["Hisse", "Birim", "Lot", "Ortalama", "Son/satış", "K/Z TL", "Sonraki alım", "Durum"], pozlar)
            + tablo("Kırılımlar", ["Hisse", "Sistem", "Fiyat", "Seviye", "ATR", "Lot", "Stop", "Sonuç"], sinyaller)
            + (f"<p>Veri alınamadı: {', '.join(hata)}</p>" if hata else "")
            + "<p>Veriler gecikmeli veya hatalı olabilir. Yatırım tavsiyesi değildir.</p></html>")
    os.makedirs("site", exist_ok=True)
    open("site/index.html", "w", encoding="utf-8").write(html)

main()
