#!/usr/bin/env python3
"""抓取二手機收購價 -> docs/data.json。單一來源失敗時保留舊資料並標記 stale。"""
import csv, io, json, re, sys, datetime, pathlib
import requests
from bs4 import BeautifulSoup

OUT = pathlib.Path(__file__).resolve().parent.parent / "docs" / "data.json"
UA = {"User-Agent": "Mozilla/5.0 (compatible; price-compare-bot)"}
SHEET = "https://docs.google.com/spreadsheets/d/"

SOURCES = [
    dict(key="bwz_phone", store="bwz", cat="phone", kind="bwz_phone",
         url="https://www.guardstation.com.tw/pages/used-iphone-price"),
    dict(key="qg_phone", store="qg", cat="phone", kind="sheet",
         url=SHEET + "1pxXnWQTNDkcuy7hATFWixBQDAxdL1amd-Rqm6QQQbps/export?format=csv&gid=0",
         page=SHEET + "1pxXnWQTNDkcuy7hATFWixBQDAxdL1amd-Rqm6QQQbps/edit?gid=0"),
    dict(key="gphone_phone", store="gphone", cat="phone", kind="gphone",
         url="https://g-phone.com.tw/service/secondhand-price/"),
    dict(key="bwz_pad", store="bwz", cat="pad", kind="bwz_pad",
         url="https://www.guardstation.com.tw/pages/used-ipad-price"),
    dict(key="qg_pad", store="qg", cat="pad", kind="sheet",
         url=SHEET + "1vlB--KdYQFLXIKpf6hVQiPrLE4GjhlqDe2gwqFBtcX0/export?format=csv&gid=0",
         page="https://sites.google.com/qekpro.com/iphonerepairprice/q%E5%93%A5%E6%94%B6%E6%A9%9F%E5%A0%B1%E5%83%B9/ipad%E8%88%8A%E6%A9%9F%E5%9B%9E%E6%94%B6%E5%A0%B1%E5%83%B9"),
]

def clean(t):
    return re.sub(r"\s+", " ", t or "").strip()

def parse_price(t):
    """只收「純數字」現金價；『舊換新300』、『A+1000』這類折抵／加價文字不算。"""
    m = re.match(r"\d[\d,，.\s]*", clean(t))
    if not m:
        return None
    v = int(re.sub(r"\D", "", m.group()))
    return v if 100 <= v <= 200000 else None

def norm_model(s):
    """iPhone 機型正規化；不是 iPhone 機型（例如機型代碼 A3526）回傳 None。"""
    s = clean(s)
    s = re.sub(r"(?i)^iphone\s*", "", s)
    s = re.sub(r"SE\s*第三代", "SE3", s)
    s = re.sub(r"SE\s*第二代", "SE2", s)
    s = re.sub(r"(?i)^xs", "XS", s)
    s = re.sub(r"(?i)(\d)\s*mini", r"\1 mini", s)
    s = re.sub(r"(?i)^(\d+)\s*e$", r"\1e", s)
    s = re.sub(r"(?i)^(17\s*)?air$", "Air", s)
    s = re.sub(r"(?i)^duo$", "Duo", s)
    s = re.sub(r"(?i)pro\s*max", "Pro Max", s)
    s = re.sub(r"(?i)\bpro\b", "Pro", s)
    s = re.sub(r"(?i)\bplus\b", "Plus", s)
    s = re.sub(r"\s+", " ", s).strip()
    if not re.match(r"^(\d|SE\d|XS|XR|X$|X |Air|Duo)", s):
        return None
    return "iPhone " + s

CAP = re.compile(r"^(\d+)\s*(GB|G|TB|T)?$", re.I)
def norm_cap(s, need_unit=False):
    m = CAP.match(clean(s).replace("**", ""))
    if not m or (need_unit and not m.group(2)):
        return None
    n, u = int(m.group(1)), (m.group(2) or "").upper()
    if u in ("TB", "T") or (not u and n <= 8):
        return f"{n}TB"
    return f"{n}GB"

def norm_grade(g):
    g = clean(g)
    m = re.match(r"^([A-F])\s*級?$", g)
    if m: return m.group(1)
    if re.search(r"(?i)wi-?fi", g): return "Wi-Fi"
    if re.search(r"(?i)lte|5g|行動|cellular", g): return "LTE"
    return g

def R(src, model, cap, grade, price):
    return dict(cat=src["cat"], store=src["store"], model=model, cap=cap, grade=grade, price=price)

def rows_of(table):
    rows = [[c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])] for tr in table.find_all("tr")]
    return [r for r in rows if r]

# ---------- 保衛站：手機（有合併儲存格，所以不用欄位位置，改用「容量」那格當錨點） ----------
def parse_bwz_phone(src, soup):
    recs = []
    for table in soup.find_all("table"):
        rows = rows_of(table)
        grades = None
        model = None
        for cells in rows:
            gl = [c for c in cells if re.match(r"^[A-F]級$", clean(c))]
            if gl and not any(norm_cap(c, True) for c in cells):
                grades = [norm_grade(c) for c in gl]
                continue
            if not grades:
                continue
            idx = next((i for i, c in enumerate(cells) if norm_cap(c, True)), None)
            if idx is None:
                continue
            for c in cells[:idx]:
                m = norm_model(c) if clean(c) else None
                if m:
                    model = m
                    break
            if not model:
                continue
            cap = norm_cap(cells[idx], True)
            after = [c for c in cells[idx + 1:] if clean(c)]   # 合併儲存格會造成空白格，先濾掉
            for g, cell in zip(grades, after):
                p = parse_price(cell)
                if p:
                    recs.append(R(src, model, cap, g, p))
    return recs

# ---------- 機刻救援：每款手機一張表，第一列是機型，第二列是「容量, A, B, ...」 ----------
def parse_gphone(src, soup):
    recs = []
    for table in soup.find_all("table"):
        model, labels = None, None
        for cells in rows_of(table):
            first = clean(cells[0])
            if first == "容量":
                labels = [norm_grade(c) for c in cells[1:]]
            elif first and not any(clean(c) for c in cells[1:]):
                model, labels = norm_model(first), None
            elif model and labels and norm_cap(first, True):
                for g, cell in zip(labels, cells[1:]):
                    p = parse_price(cell)
                    if p:
                        recs.append(R(src, model, norm_cap(first, True), g, p))
    return recs

# ---------- 保衛站：平板（機型在標題，列是 Wi-Fi / LTE × 容量） ----------
def parse_bwz_pad(src, soup):
    recs = []
    for table in soup.find_all("table"):
        rows = rows_of(table)
        if not rows or not any("收購價" in c for c in rows[0]):
            continue
        h = table.find_previous("h2")
        model = clean(h.get_text(" ", strip=True)).replace("門市諮詢", "").strip() if h else None
        if not model:
            continue
        conn = None
        for cells in rows[1:]:
            idx = next((i for i, c in enumerate(cells) if norm_cap(c, True)), None)
            if idx is None:
                continue
            for c in cells[:idx]:
                if re.search(r"(?i)wi-?fi", c): conn = "Wi-Fi"
                elif re.search(r"(?i)lte|5g", c): conn = "LTE"
                elif "不分" in c: conn = "不分"
            for cell in cells[idx + 1:]:
                p = parse_price(cell)
                if p and conn:
                    recs.append(R(src, model, norm_cap(cells[idx], True), conn, p))
                    break
    return recs

# ---------- Q哥：Google 試算表（CSV）。通用：找到有「容量」的表頭列，後面的欄位就是等級／版本 ----------
def parse_sheet(src, text):
    recs, cap_idx, labels, model = [], None, None, None
    pad = src["cat"] == "pad"
    for r in csv.reader(io.StringIO(text)):
        cells = [clean(c) for c in r]
        if "容量" in cells:
            cap_idx = cells.index("容量")
            labels = {j: norm_grade(c) for j, c in enumerate(cells)
                      if j > cap_idx and c and c != "全新"}
            continue
        if cap_idx is None or cap_idx >= len(cells):
            continue
        cap = norm_cap(cells[cap_idx])
        if not cap:
            continue
        for c in cells[:cap_idx]:
            if not c or re.match(r"^A\d{4}$", c):
                continue
            m = (c if pad else norm_model(c))
            if m:
                model = m
                break
        if not model:
            continue
        for j, g in labels.items():
            if j < len(cells):
                p = parse_price(cells[j])
                if p:
                    recs.append(R(src, model, cap, g, p))
    return recs

def site_updated(kind, soup):
    if kind.startswith("bwz"):
        m = re.search(r"價格更新日期[:：]\s*(\d{2,3})/(\d{1,2})/(\d{1,2})", soup.get_text(" "))
        if m:
            return f"{int(m.group(1)) + 1911}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    if kind == "gphone":
        t = soup.find("meta", attrs={"property": "article:modified_time"})
        if t and t.get("content"):
            return t["content"][:10]
    return None

def fetch(src):
    r = requests.get(src["url"], headers=UA, timeout=40)
    r.raise_for_status()
    if src["kind"] == "sheet":
        return parse_sheet(src, r.content.decode("utf-8-sig")), None
    soup = BeautifulSoup(r.content, "html.parser")
    fn = dict(bwz_phone=parse_bwz_phone, gphone=parse_gphone, bwz_pad=parse_bwz_pad)[src["kind"]]
    return fn(src, soup), site_updated(src["kind"], soup)

def dedupe(recs):
    d = {}
    for r in recs:
        d[(r["store"], r["cat"], r["model"], r["cap"], r["grade"])] = r
    return list(d.values())

def main():
    old = {}
    if OUT.exists():
        try: old = json.loads(OUT.read_text("utf-8"))
        except Exception: pass
    tz = datetime.timezone(datetime.timedelta(hours=8))
    now = datetime.datetime.now(tz).isoformat(timespec="minutes")
    records, status = [], {}
    for src in SOURCES:
        info = dict(store=src["store"], cat=src["cat"], url=src.get("page", src["url"]))
        try:
            recs, upd = fetch(src)
            recs = dedupe(recs)
            if not recs:
                raise ValueError("找不到價格（網站改版、或不是預期的表格格式）")
            info.update(status="ok", count=len(recs), fetched=now, site_updated=upd)
        except Exception as e:
            recs = [r for r in old.get("records", [])
                    if r["store"] == src["store"] and r["cat"] == src["cat"]]
            prev = old.get("sources", {}).get(src["key"], {})
            info.update(status="stale" if recs else "failed", error=str(e)[:200], count=len(recs),
                        fetched=prev.get("fetched"), site_updated=prev.get("site_updated"))
            print(f"[WARN] {src['key']}: {e}", file=sys.stderr)
        records += recs
        status[src["key"]] = info
        print(f"{src['key']}: {info['status']} ({info['count']})")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(dict(generated=now, sources=status, records=records),
                              ensure_ascii=False, separators=(",", ":")), "utf-8")

if __name__ == "__main__":
    main()
