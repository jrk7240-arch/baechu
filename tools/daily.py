# -*- coding: utf-8 -*-
# 배추사업 길잡이: 대아청과 경매 기록을 읽어 날마다 값을 data/daily.json 에 적는다.
# 깃허브 액션(.github/workflows/daily.yml)이 매일 아침 돌린다. 파이썬 기본 기능만 쓴다.
# 셈 규칙(길잡이 본문과 같음): 10kg 망, 봄·여름·고냉지·가을·월동·저장배추만,
#   0원 줄과 그날 가운데값의 5배 초과·15분의 1 미만 줄은 빼고, 평균은 물량 가중.
#   값을 미리 정해 둔 묶음 거래(900망 이상이면서 50원 단위로 떨어지지 않는 값, 예: 1,000망씩 8,055원)는
#   경매 값이 아니라서 평균·물량·좋은/나쁜 값에서 빼고 fq(망)·fp(값)로 따로 적는다.
# 전날보다 BIG% 넘게 움직인 날에는 까닭을 자료로 가려 why 에 적는다(화면은 그대로 보여 주기만 한다).
import json, os, re, sys, time, datetime, urllib.request

URL = "https://www.dagreen.co.kr/market_price_new/today_market_price.asp?goodtype=1001&sdate={d}&edate={d}&page={p}"
KINDS = ("봄배추", "여름배추", "고냉지배추", "가을배추", "월동배추", "저장배추")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "daily.json")
KEEP = 12          # 남겨 둘 경매일 수
BACK = 12          # 처음 돌릴 때 거슬러 볼 날 수(달력 날)
BIG = 20           # 이만큼(%) 넘게 움직이면 까닭을 적는다
VER = 2            # 셈 규칙이 바뀌면 올린다(옛 규칙으로 적힌 날을 버리고 다시 받음)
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
    fixed = [x for x in use if x[1] >= 900 and x[0] % 50]
    use = [x for x in use if not (x[1] >= 900 and x[0] % 50)]
    if not use:
        return None
    ps = sorted(x[0] for x in use)
    med = ps[len(ps) // 2] if len(ps) % 2 else (ps[len(ps) // 2 - 1] + ps[len(ps) // 2]) / 2
    use = [x for x in use if med / 15 <= x[0] <= med * 5]
    tot = sum(x[1] for x in use)
    if len(use) < 10 or tot <= 0:
        return None
    desc = sorted(((x[0], x[1]) for x in use), key=lambda t: -t[0])
    out = {
        "d": d,
        "avg": round(sum(x[0] * x[1] for x in use) / tot),
        "qty": tot,
        "haenam": round(sum(x[1] for x in use if "해남" in x[2]) / tot * 100),
        "hi": at(desc, tot, 0.10),
        "lo": at(desc, tot, 0.90),
        "n": len(use),
    }
    if fixed:
        fq = sum(x[1] for x in fixed)
        out["fq"] = fq
        out["fp"] = round(sum(x[0] * x[1] for x in fixed) / fq)
    return out


def pct(a, b):
    return round((b - a) / a * 100)


def won(n):
    return format(n, ",") + "원"


def with_fixed(x):
    q = x.get("fq", 0)
    return (x["avg"] * x["qty"] + x.get("fp", 0) * q) / (x["qty"] + q)


def why(p, c):
    """전날 p 와 그날 c 를 견줘 크게 움직인 까닭을 쉬운 말로. 자료로 말할 수 있는 것만 적는다."""
    pc = pct(p["avg"], c["avg"])
    if abs(pc) < BIG:
        return None
    down = pc < 0
    s = -1 if down else 1
    word, verb = ("내림", "내렸습니다") if down else ("오름", "올랐습니다")
    hi, lo, q = pct(p["hi"], c["hi"]), pct(p["lo"], c["lo"]), pct(p["qty"], c["qty"])
    his = "좋은 물건(" + won(p["hi"]) + " → " + won(c["hi"]) + ")"
    los = "나쁜 물건(" + won(p["lo"]) + " → " + won(c["lo"]) + ")"
    t = []
    both = hi * s >= 12 and lo * s >= 12
    if both:
        t.append(his + "과 " + los + "이 함께 " + verb + ". 그날 물건의 좋고 나쁨보다 시장 값이 통째로 움직인 것입니다.")
    elif lo * s >= 12:
        t.append(los + " 쪽이 더 크게 " + verb + ". " + ("질이 떨어지는 물건이 많이 섞인 날로 보입니다." if down else "질이 떨어지는 물건이 적었던 날로 보입니다."))
    elif hi * s >= 12:
        t.append(his + " 쪽이 더 크게 " + verb + ".")
    else:
        t.append("좋은 물건과 나쁜 물건 값은 크게 다르지 않고, 중간 물건의 값과 양이 달라졌습니다.")
    amt = "나온 양이 " + str(abs(q)) + "% " + ("늘었습니다" if q > 0 else "줄었습니다")
    if q * s <= -20:
        t.append(amt + ". " + ("물건이 몰려 값이 눌렸습니다." if down else "물건이 모자라 값이 올랐습니다."))
    elif q * s >= 20:
        t.append(amt + ". " + ("물건이 줄었는데도 내렸으니 사려는 쪽이 약했던 것으로 보입니다." if down else "물건이 늘었는데도 올랐으니 사려는 쪽이 강했던 것으로 보입니다."))
    else:
        near = "나온 양은 거의 같았습니다" if abs(q) < 3 else "나온 양은 " + str(abs(q)) + "%만 " + ("늘었습니다" if q > 0 else "줄었습니다")
        t.append(near + ". 물량보다는 사려는 쪽이 " + ("약해진" if down else "강해진") + " 탓이 커 보입니다.")
    # 처음 화면에 펼쳐 보일 한 줄
    if q * s <= -20:
        head = "물건이 " + str(abs(q)) + "% " + ("더 나와 값이 눌렸습니다." if down else "덜 나와 값이 올랐습니다.")
    elif both:
        head = "사려는 쪽이 " + ("약해진" if down else "강해진") + " 탓이 커 보입니다. 좋은 물건도 나쁜 물건도 함께 " + verb + "."
    elif lo * s >= 12 and hi * s < 12:
        head = "질이 떨어지는 물건이 " + ("많이 섞여" if down else "적어서") + " 평균이 " + verb + "."
    else:
        head = "사려는 쪽이 " + ("약해진" if down else "강해진") + " 것으로 보입니다."
    dh = c["haenam"] - p["haenam"]
    if abs(dh) >= 15:
        t.append("해남 물건 비중이 " + str(p["haenam"]) + "%에서 " + str(c["haenam"]) + "%로 바뀐 것도 값에 섞여 있습니다.")
    raw = pct(with_fixed(p), with_fixed(c))
    if abs(raw - pc) >= 5:
        x, day = (p, "전날") if p.get("fq", 0) >= c.get("fq", 0) else (c, "그날")
        t.append(day + "에는 경매가 아니라 값을 미리 정해 둔 것으로 보이는 거래(" + format(x["fq"], ",") + "망, 한 망 " + won(x["fp"]) + ")가 있어 빼고 셈했습니다. 넣으면 " + str(abs(raw)) + "% " + ("내림" if raw < 0 else "오름") + "으로 보입니다.")
    return {"pc": pc, "s": head, "t": t}


def main():
    now = datetime.datetime.now(KST)
    today = now.date()
    try:
        old = json.load(open(OUT, encoding="utf-8"))
        days = {x["d"]: x for x in old.get("days", [])} if old.get("v") == VER else {}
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
    for a, b in zip(keep, keep[1:]):
        w = why(a, b)
        b.pop("why", None)
        if w:
            b["why"] = w
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump({"v": VER, "updated": now.strftime("%Y-%m-%dT%H:%M:%S+09:00"), "days": keep}, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print("적음", len(keep), "일")


if __name__ == "__main__":
    main()
