#!/usr/bin/env python3
"""每日抓取市场行情与要闻，写入 data/market.json 与 data/news.json。仅使用标准库。"""
import json, os, re, sys, urllib.parse, urllib.request, xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
BJ = timezone(timedelta(hours=8))
UA = {"User-Agent": "Mozilla/5.0 (compatible; finance-dashboard/1.0)"}

MARKETS = {
    "A股": [("上证指数", "000001.SS", None), ("深证成指", "399001.SZ", None), ("创业板指", "399006.SZ", "0.399006"),
            ("沪深300", "000300.SS", "1.000300"), ("科创50", "000688.SS", "1.000688")],
    "港股": [("恒生指数", "^HSI", None), ("恒生科技", "^HSTECH", "124.HSTECH")],
    "美股": [("道琼斯", "^DJI", None), ("纳斯达克", "^IXIC", None), ("标普500", "^GSPC", None), ("费城半导体", "^SOX", None)],
    "其他": [("美元/人民币", "CNY=X", None), ("美元指数", "DX-Y.NYB", None), ("黄金(盎司)", "GC=F", None),
            ("WTI原油", "CL=F", None), ("10Y美债(%)", "^TNX", None), ("比特币", "BTC-USD", None)],
}

NEWS_QUERIES = [
    ("央行与宏观", "美联储 OR 央行 OR 降息 OR 加息 OR 通胀"),
    ("地缘与政策", "战争 OR 冲突 OR 制裁 OR 关税 OR 大国博弈 OR 选举"),
    ("关键人物", "特朗普 OR 黄仁勋 OR 马斯克 OR 鲍威尔 表态 OR 讲话"),
    ("中国市场", "A股 OR 国务院 OR 证监会 OR 人民银行 OR 人民币"),
    ("科技产业", "英伟达 OR 半导体 OR 人工智能 芯片"),
]


def get(url, timeout=25):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def quote(symbol):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?range=1mo&interval=1d"
    res = json.loads(get(url))["chart"]["result"][0]
    ts = res["timestamp"]
    closes = res["indicators"]["quote"][0]["close"]
    pts = [(t, c) for t, c in zip(ts, closes) if c is not None]
    if len(pts) < 2:
        raise ValueError("not enough data")
    off = res["meta"].get("gmtoffset", 0)
    last_t, last = pts[-1]
    prev = pts[-2][1]
    day = datetime.fromtimestamp(last_t + off, timezone.utc).strftime("%Y-%m-%d")
    return {
        "price": round(last, 4),
        "chg": round((last / prev - 1) * 100, 2),
        "date": day,
        "spark": [round(c, 4) for _, c in pts[-22:]],
    }


def quote_em(secid):
    """东方财富日 K 备用接口，返回与 quote() 相同的结构。"""
    url = ("https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=" + secid
           + "&ut=fa5fd1943c7b386f172d6893dbfba10b&fields1=f1,f2,f3&fields2=f51,f53"
           + "&klt=101&fqt=0&end=20500101&lmt=22")
    kl = json.loads(get(url))["data"]["klines"]
    pts = [(k.split(",")[0], float(k.split(",")[1])) for k in kl]
    if len(pts) < 2:
        raise ValueError("not enough data")
    return {"price": round(pts[-1][1], 4), "chg": round((pts[-1][1] / pts[-2][1] - 1) * 100, 2),
            "date": pts[-1][0], "spark": [round(c, 4) for _, c in pts]}


def build_market():
    groups, ok = {}, 0
    for group, items in MARKETS.items():
        rows = []
        for name, sym, em in items:
            row = None
            for label, fn in (("yahoo", lambda: quote(sym)), ("eastmoney", lambda: quote_em(em) if em else None)):
                try:
                    row = fn()
                    if row:
                        break
                except Exception as e:
                    print(f"[market] {name} via {label} failed: {e}", file=sys.stderr)
            if row:
                ok += 1
                rows.append({"name": name, **row})
            else:
                rows.append({"name": name, "price": None, "chg": None, "date": None, "spark": []})
        groups[group] = rows
    if ok == 0:
        return None
    dates = [r["date"] for g in groups.values() for r in g if r["date"]]
    return {"updated": datetime.now(BJ).strftime("%Y-%m-%d %H:%M"),
            "asof": max(dates) if dates else None, "groups": groups}


def norm(t):
    return re.sub(r"\W+", "", t)[:18]


def build_news():
    picked, seen, pool = [], set(), []
    for cat, q in NEWS_QUERIES:
        url = ("https://news.google.com/rss/search?q=" + urllib.parse.quote(q + " when:1d")
               + "&hl=zh-CN&gl=CN&ceid=CN:zh-Hans")
        try:
            root = ET.fromstring(get(url))
        except Exception as e:
            print(f"[news] {cat} failed: {e}", file=sys.stderr)
            continue
        items = []
        for it in root.iter("item"):
            title = (it.findtext("title") or "").strip()
            link = (it.findtext("link") or "").strip()
            src = (it.findtext("source") or "").strip()
            if src and title.endswith(" - " + src):
                title = title[: -len(src) - 3]
            try:
                dt = parsedate_to_datetime(it.findtext("pubDate")).astimezone(BJ)
            except Exception:
                continue
            if title and link.startswith("http"):
                items.append({"title": title, "url": link, "source": src or "新闻", "cat": cat,
                              "dt": dt, "time": dt.strftime("%m-%d %H:%M")})
        items.sort(key=lambda x: x["dt"], reverse=True)
        pool.append(items)
    # 每个类别先取最新一条，再按时间补足到 5 条
    for items in pool:
        for x in items:
            k = norm(x["title"])
            if k not in seen:
                seen.add(k); picked.append(x); break
    rest = sorted((x for items in pool for x in items), key=lambda x: x["dt"], reverse=True)
    for x in rest:
        if len(picked) >= 5:
            break
        k = norm(x["title"])
        if k not in seen:
            seen.add(k); picked.append(x)
    picked.sort(key=lambda x: x["dt"], reverse=True)
    if not picked:
        return None
    total = sum(len(i) for i in pool)
    for x in picked:
        x.pop("dt")
    return {"updated": datetime.now(BJ).strftime("%Y-%m-%d %H:%M"), "total": total, "items": picked[:5]}


def save(name, obj):
    if obj is None:
        print(f"[{name}] no data, keeping previous file", file=sys.stderr)
        return
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    print(f"[{name}] written")


if __name__ == "__main__":
    save("market.json", build_market())
    save("news.json", build_news())
