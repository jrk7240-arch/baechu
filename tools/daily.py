# -*- coding: utf-8 -*-
# 배추사업 길잡이: 대아청과 경매 기록을 읽어 날마다 값을 data/daily.json 에 적는다.
# 깃허브 액션(.github/workflows/daily.yml)이 매일 아침 돌린다. 파이썬 기본 기능만 쓴다.
# 셈 규칙(길잡이 본문과 같음): 10kg 망, 봄·여름·고냉지·가을·월동·저장배추만,
#   0원 줄과 그날 가운데값의 5배 초과·15분의 1 미만 줄은 빼고, 평균은 물량 가중.
import json, os, re, sys, time, datetime, urllib.request

URL = "https://www.dagreen.co.kr/market_price_new/today_market_price.asp?goodtype=1001&sdate={d}&edate={d}&page={p}"
KINDS = ("봄배추", "여름배추", "고냉지배추", "가을배추", "월동배추", "저장배추")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "daily.json")
KEEP = 12          # 남겨 둘 경매일 수
BACK = 12          # 처음 돌릴 때 거슬러 볼 날 수(달력 날)
KST = datetime.timezone(datetime.timedelta(hours=9))


def get(url):
    last = None
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (baechu-daily)"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:  # 잠깐 쉬고 다시
            last = e
            time.sleep(2 + i * 3)
    raise last


def rows_of(html):
    out = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S):
        c = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", x)).strip() for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if len(c) >= 6 and re.match(r"\d{4}-\d{2}-\d{2}$", c[0]):
            out.append(c[:6])
    return out


def day_rows(d):
    rows, seen, p = [], set(), 1
    while p <= 80:
        got = [r for r in rows_of(get(URL.format(d=d, p=p))) if r[0] == d]
        key = "|".join("/".join(r) for r in got)
        if not got or key in seen:
            break
        seen.add(key)
        rows += got
        p += 1
        time.sleep(0.3)
    return rows


def num(s):
    s = re.sub(r"[^0-9]", "", s)
    return int(s) if s else 0


def at(items, total, frac):
    # 값이 높은 순으로 세워 물량의 frac 자리에 있는 값
    acc = 0
    for price, q in items:
        acc += q
        if acc >= total * frac:
            return price
    return items[-1][0]


def summarize(d, rows):
    use = []
    for r in rows:
        kind, q, w, price, origin = r[1], num(r[2]), r[3].replace(" ", ""), num(r[4]), r[5]
        if kind in KINDS and w == "10kg" and price > 0 and q > 0:
            use.append((price, q, origin))
    if not use:
        return None
    ps = sorted(x[0] for x in use)
    med = ps[len(ps) // 2] if len(ps) % 2 else (ps[len(ps) // 2 - 1] + ps[len(ps) // 2]) / 2
    use = [x for x in use if med / 15 <= x[0] <= med * 5]
    tot = sum(x[1] for x in use)
    if len(use) < 10 or tot <= 0:
        return None
    desc = sorted(((x[0], x[1]) for x in use), key=lambda t: -t[0])
    return {
        "d": d,
        "avg": round(sum(x[0] * x[1] for x in use) / tot),
        "qty": tot,
        "haenam": round(sum(x[1] for x in use if "해남" in x[2]) / tot * 100),
        "hi": at(desc, tot, 0.10),
        "lo": at(desc, tot, 0.90),
        "n": len(use),
    }


def main():
    now = datetime.datetime.now(KST)
    today = now.date()
    try:
        old = json.load(open(OUT, encoding="utf-8"))
        days = {x["d"]: x for x in old.get("days", [])}
    except Exception:
        days = {}
    if days:
        start = datetime.date.fromisoformat(max(days)) - datetime.timedelta(days=1)
        start = max(start, today - datetime.timedelta(days=BACK))
    else:
        start = today - datetime.timedelta(days=BACK)
    d = start
    while d <= today:
        ds = d.isoformat()
        try:
            s = summarize(ds, day_rows(ds))
        except Exception as e:
            print("읽지 못함", ds, e)
            s = None
        if s:
            days[ds] = s
            print(ds, s)
        d += datetime.timedelta(days=1)
    if not days:
        print("받은 값이 없습니다")
        sys.exit(1)
    keep = [days[k] for k in sorted(days)][-KEEP:]
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump({"updated": now.strftime("%Y-%m-%dT%H:%M:%S+09:00"), "days": keep}, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print("적음", len(keep), "일")


if __name__ == "__main__":
    main()
