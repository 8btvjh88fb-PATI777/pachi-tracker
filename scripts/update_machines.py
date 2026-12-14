#!/usr/bin/env python3
"""DMMぱちタウンの新台カレンダーから当月〜2か月先の機種を取得する。"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "new-machines.json"
BASE = "https://p-town.dmm.com/machines/new_calendar"
JST = timezone(timedelta(hours=9))
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
    "Referer": "https://p-town.dmm.com/",
    "Upgrade-Insecure-Requests": "1",
}


def month_add(year: int, month: int, offset: int) -> tuple[int, int]:
    n = year * 12 + (month - 1) + offset
    return n // 12, n % 12 + 1


def clean(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip(" ・|｜")


def fetch_html(session: requests.Session, url: str, retries: int = 2) -> str:
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            response = session.get(url, headers=HEADERS, timeout=30)
            response.raise_for_status()
            response.encoding = response.apparent_encoding or "utf-8"
            return response.text
        except requests.HTTPError as exc:
            last_exc = exc
            code = exc.response.status_code if exc.response is not None else 0
            if code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(2.0 * (attempt + 1))
                continue
            raise
        except requests.RequestException as exc:
            last_exc = exc
            if attempt < retries:
                time.sleep(2.0 * (attempt + 1))
                continue
            raise
    assert last_exc is not None
    raise last_exc


def get_lines(session: requests.Session, year: int, month: int) -> list[str]:
    url = f"{BASE}?month={month}&year={year}"
    html = fetch_html(session, url)
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    return [clean(x) for x in soup.get_text("\n").splitlines() if clean(x)]


def parse_month(session: requests.Session, year: int, month: int) -> list[dict]:
    lines = get_lines(session, year, month)
    found: list[dict] = []
    date_re = re.compile(r"導入開始日\s*[：:]\s*(20\d{2})年\s*(\d{1,2})月\s*(\d{1,2})日")
    category_re = re.compile(r"^(パチンコ|パチスロ)$")
    noise = ("導入開始日", "大当り確率", "機械割", "導入予定機種一覧", "新台カレンダー")
    for i, line in enumerate(lines):
        dm = date_re.search(line)
        if not dm:
            continue
        y, m, d = map(int, dm.groups())
        before = lines[max(0, i - 5):i]
        category = next((x for x in lines[i + 1:i + 4] if category_re.match(x)), "")
        if not category:
            category = next((x for x in reversed(before) if category_re.match(x)), "")
        if category not in ("パチンコ", "パチスロ"):
            continue
        candidates = [
            x for x in before
            if 3 <= len(x) <= 70
            and not any(n in x for n in noise)
            and not re.fullmatch(r"[\d０-９.,〜～%％/（）()\-]+", x)
            and not category_re.match(x)
        ]
        if not candidates:
            continue
        name = candidates[-1]
        if len(candidates) >= 2 and re.search(
            r"(SANKYO|サミー|三洋|京楽|ニューギン|平和|藤商事|大都|山佐|オーイズミ|北電子|アクロス|オリンピア|サンセイ|D-light|ビスティ)",
            candidates[-1],
        ):
            name = candidates[-2]
        maker = ""
        for candidate in candidates:
            if candidate != name and re.search(
                r"(SANKYO|サミー|三洋|京楽|ニューギン|平和|藤商事|大都|山佐|オーイズミ|北電子|アクロス|オリンピア|サンセイ|D-light|ビスティ|メーカー)",
                candidate,
            ):
                maker = candidate
                break
        spec = "導入予定"
        for candidate in candidates:
            if candidate != name and re.search(r"(1/|機械割|LT|AT|BT|大当り確率)", candidate):
                spec = candidate
                break
        found.append({
            "ym": f"{y:04d}-{m:02d}",
            "date": f"{m:02d}/{d:02d}",
            "type": "パチンコ" if category == "パチンコ" else "スロット",
            "name": name,
            "maker": maker or "メーカー確認中",
            "spec": spec,
        })
    unique = {}
    for item in found:
        unique[(item["ym"], item["date"], item["type"], item["name"])] = item
    return list(unique.values())


def main() -> None:
    now = datetime.now(JST)
    months = [month_add(now.year, now.month, n) for n in range(3)]
    machines: list[dict] = []
    errors: list[str] = []

    with requests.Session() as session:
        for idx, (year, month) in enumerate(months):
            if idx > 0:
                time.sleep(1.5)
            try:
                machines.extend(parse_month(session, year, month))
            except Exception as exc:
                errors.append(f"{year}-{month:02d}: {exc}")

    types = {m["type"] for m in machines}
    if len(machines) < 5 or types != {"パチンコ", "スロット"}:
        print("取得データが不十分なため、既存JSONは変更せず終了します。")
        for error in errors:
            print(f"  - {error}")
        raise SystemExit(0)

    machines.sort(key=lambda x: (x["ym"], x["date"], x["type"], x["name"]))
    payload = {
        "updated_at": now.isoformat(timespec="minutes"),
        "source": BASE,
        "range_months": 3,
        "machines": machines,
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(machines)}機種を更新しました。")
    print(f"パチンコ: {sum(m['type']=='パチンコ' for m in machines)} / パチスロ: {sum(m['type']=='スロット' for m in machines)}")
    if errors:
        print("一部月は取得できませんでした: " + "; ".join(errors))


if __name__ == "__main__":
    main()
