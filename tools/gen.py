#!/usr/bin/env python3
"""Build data.json for the dashboard from dated public sources.

Every section records the date its own numbers belong to (asOf), never the
time the job ran, so the page can label stale data instead of relabelling it.

Sources
  matches : filgoal.com/matches?date=YYYY-MM-DD  (JSON-LD SportsEvent list, stable URL)
            + filgoal.com daily "مواعيد مباريات اليوم" article for broadcasters (optional)
  goods   : eg-pricey.com/food  (national averages from IDSC government data)
  gold    : eg-pricey.com/prices/gold-21 and /gold-24 (iSagha + Egyptian banks, retail basis)
  news    : news.google.com RSS search (CPA, Menoufia)
"""
import json, re, sys, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

CAIRO = timezone(timedelta(hours=2))
UA = {"User-Agent": "Mozilla/5.0 (Linux; Android 13) Chrome/131 Mobile", "Accept-Language": "ar,en;q=0.8"}
AR_MONTHS = {"يناير": 1, "فبراير": 2, "مارس": 3, "أبريل": 4, "مايو": 5, "يونيو": 6,
             "يوليو": 7, "أغسطس": 8, "سبتمبر": 9, "أكتوبر": 10, "نوفمبر": 11, "ديسمبر": 12}


def fetch(url, timeout=35):
    parts = urllib.parse.urlsplit(url)
    safe = "/%:?=&+.,~-"
    u = urllib.parse.urlunsplit((parts.scheme, parts.netloc,
                                 urllib.parse.quote(parts.path, safe=safe),
                                 urllib.parse.quote(parts.query, safe=safe), ""))
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=timeout) as r:
        raw = r.read()
    for enc in ("utf-8", "cp1256"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def flat(html):
    t = re.sub(r"<script.*?</script>", "", html, flags=re.S)
    t = re.sub(r"<[^>]+>", "|", t)
    return re.sub(r"\|+", "|", t)


def ar_date(text, default_year=None):
    """First Arabic day+month in the text; the year when printed, else default_year/now."""
    m = re.search(r"(\d{1,2})\s+(%s)(?:\s+(\d{4}))?" % "|".join(AR_MONTHS), text)
    if not m:
        return None
    year = int(m.group(3)) if m.group(3) else (default_year or datetime.now(CAIRO).year)
    return "%04d-%02d-%02d" % (year, AR_MONTHS[m.group(2)], int(m.group(1)))


# ---------------- matches ----------------
PREFERRED = ("الدوري المصري", "الدوري السعودي", "كأس ملك إسبانيا", "كأس الرابطة الإنجليزية",
             "الدوري الإنجليزي", "الدوري الإسباني", "الدوري الإيطالي", "الدوري الألماني",
             "الدوري الفرنسي", "الدوري البرتغالي", "دوري أبطال أوروبا", "كأس إيطاليا",
             "الدوري الأوروبي", "كأس مصر")


def filgoal_matches(day):
    html = fetch("https://www.filgoal.com/matches?date=" + day)
    events = []
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        try:
            data = json.loads(block)
        except Exception:
            continue
        stack = [data]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                if node.get("@type") == "SportsEvent":
                    events.append(node)
                stack.extend(node.values())
            elif isinstance(node, list):
                stack.extend(node)
    out, seen = [], set()
    for e in events:
        home = ((e.get("homeTeam") or {}).get("name") or "").strip()
        away = ((e.get("awayTeam") or {}).get("name") or "").strip()
        desc = e.get("description") or ""
        if not home or not away or "|" in home or "|" in away:
            continue
        if any(k in desc for k in ("كرة الطائرة", "كرة يد", "كرة اليد", "كرة السلة", "سلة")):
            continue
        start = e.get("startDate") or ""
        if not start.startswith(day):
            continue
        comp = ""
        m = re.search(r"في بطولة (.+?)(?:\s+-\s+|$)", desc)
        if m:
            comp = re.sub(r"\s+", " ", m.group(1)).strip()
        key = (home, away, start)
        if key in seen:
            continue
        seen.add(key)
        out.append({"t": start[11:16], "home": home, "away": away, "comp": comp})
    out.sort(key=lambda x: x["t"])
    picked = [m for m in out if any(p in m["comp"] for p in PREFERRED)] or out
    return picked[:10]


def filgoal_channels(day):
    """Broadcasters, only where the day's article states them explicitly."""
    try:
        home = fetch("https://www.filgoal.com/")
        links = re.findall(r'href="(/articles/\d+/[^"]+)"[^>]*>([^<]{0,160})', home)
        cands = [h for h, t in links if "مواعيد مباريات اليوم" in t]
        if not cands:
            return {}
        art = fetch("https://www.filgoal.com" + cands[0])
        txt = re.sub(r"<[^>]+>", "\n", art)
        pat = re.compile(r"^(.+?)\s*×\s*(.+?)\s*\.*\s*الساعة\s*([\d:]+)\s*(?:مساءً|صباحاً|مساء|صباح)?\s*\.?\s*عبر\s*(?:قناة\s*|منصة\s*)?(.+)$")
        out = {}
        for line in (l.strip() for l in txt.split("\n")):
            m = pat.match(line)
            if not m:
                continue
            ch = re.sub(r"\s*(HD|hd)\s*$", "", m.group(4)).strip(" .")
            if not ch:
                continue
            out[(m.group(1).strip(), m.group(2).strip())] = ch
        return out
    except Exception:
        return {}


# ---------------- goods ----------------
def goods():
    html = fetch("https://eg-pricey.com/food/")
    t = flat(html)
    i = t.find("الأصل|السعر|مقارنة بالأمس|الوحدة")
    block = t[i:i + 4000] if i >= 0 else t
    rows = re.findall(r"\|([\u0600-\u06FF][^|]{1,24})\|([\d.,]+)\|(▲|▼)\|([\d.]+)%\|(?:ارتفاع|انخفاض) [\d.]+% عن الأمس\|([^|]{1,12})", block)
    items = []
    for name, price, arrow, pct, unit in rows:
        chg = float(pct) * (1 if arrow == "▲" else -1)
        items.append({"name": name.strip(), "price": float(price.replace(",", "")),
                      "chg": chg, "unit": unit.replace("ج.م/", "").strip()})
    if not items:  # the short list without units
        rows2 = re.findall(r"\|([\u0600-\u06FF][^|]{1,24})\|(?:▲|▼)\|([\d.]+)%\|(?:ارتفاع|انخفاض) [\d.]+% عن الأمس\|([\d.,]+)", block)
        items = [{"name": n.strip(), "price": float(p.replace(",", "")), "chg": float(c), "unit": ""} for n, c, p in rows2]
    # the government data day is printed on the item pages, not on the list
    data_day = None
    try:
        data_day = ar_date(flat(fetch("https://eg-pricey.com/prices/rice/")).split("بيانات يوم")[-1][:60])
    except Exception:
        pass
    return {"asOf": data_day, "source": "بيانات حكومية (IDSC) عبر إيجي برايسي",
            "scope": "متوسط وطني — مش سعر شبين الكوم", "items": items[:12]}


# ---------------- gold (Egypt retail basis) ----------------
def gold():
    items, updated, source, as_of = [], None, "iSagha والبنوك المصرية", None
    html_raw = ""
    for karat, slug in (("٢٤", "gold-24"), ("٢١", "gold-21"), ("١٨", "gold-18")):
        try:
            html_raw = fetch("https://eg-pricey.com/prices/%s/" % slug)
            t = flat(html_raw)
        except Exception:
            continue
        m = re.search(r"آخر تحديث \|([\d:]+ [صم])", t)
        if m and not updated:
            updated = m.group(1)
        if not as_of:
            # the page's own "today": end of the chart range "من X إلى Y"
            end = re.search(r"إلى\s+(\d{1,2})\s+(%s)\s+(\d{4})" % "|".join(AR_MONTHS), t)
            if end:
                as_of = "%04d-%02d-%02d" % (int(end.group(3)), AR_MONTHS[end.group(2)], int(end.group(1)))
            else:
                meta = re.search(r'property="article:modified_time" content="(\d{4}-\d{2}-\d{2})', html_raw or "")
                as_of = meta.group(1) if meta else None
        sell = re.search(r"\|(\d[\d,]*)\|ج\.م/جرام\|تشتري بـ", t)
        buy = re.search(r"تبيع بـ\|\s*\|(\d[\d,]*)\|", t)
        if sell:
            items.append({"k": "عيار " + karat,
                          "ask": float(sell.group(1).replace(",", "")),
                          "bid": float(buy.group(1).replace(",", "")) if buy else None})
    return {"asOf": as_of, "updated": updated, "source": source, "items": items}


# ---------------- news ----------------
def feed(q, n=6):
    url = "https://news.google.com/rss/search?q=" + urllib.parse.quote(q) + "&hl=ar&gl=EG&ceid=EG:ar"
    root = ET.fromstring(fetch(url))
    out = []
    for it in list(root.iter("item"))[:n]:
        title = it.findtext("title") or ""
        src = it.findtext("source") or ""
        for sep in (" - ", " | "):
            if src and title.endswith(sep + src):
                title = title[: -len(sep + src)]
        out.append({"title": title.strip(), "src": src, "url": it.findtext("link") or "",
                    "date": it.findtext("pubDate") or ""})
    return out


def main():
    today = datetime.now(CAIRO).strftime("%Y-%m-%d")
    data = {"generatedAt": datetime.now(CAIRO).isoformat(timespec="seconds")}

    ms = filgoal_matches(today)
    chans = filgoal_channels(today)
    for m in ms:
        ch = chans.get((m["home"], m["away"]))
        if ch:
            m["ch"] = ch
    data["matches"] = {"asOf": today, "source": "FilGoal", "items": ms}

    for key, fn in (("goods", goods), ("gold", gold)):
        try:
            data[key] = fn()
        except Exception as e:
            data[key] = {"asOf": None, "error": "%s: %s" % (type(e).__name__, e), "items": []}

    data["news"] = {}
    for key, q in (("cpa", '"حماية المستهلك"'), ("mn", '"المنوفية"')):
        try:
            data["news"][key] = feed(q)
        except Exception as e:
            data["news"][key] = []
            data["news"].setdefault("errors", {})[key] = str(e)[:120]

    out = sys.argv[1] if len(sys.argv) > 1 else "data.json"
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(json.dumps({k: (len(v.get("items", [])) if isinstance(v, dict) and "items" in v else
                          (sum(len(x) for x in v.values()) if isinstance(v, dict) else v))
                      for k, v in data.items() if k != "generatedAt"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
