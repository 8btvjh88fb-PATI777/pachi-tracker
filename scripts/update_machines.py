#!/usr/bin/env python3
"""P-WORLDの新台スケジュールから当月〜2か月先の機種を取得・調査する。"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "new-machines.json"
CALENDAR_URL = "https://www.p-world.co.jp/database/machine/introduce_calendar.cgi"
JST = timezone(timedelta(hours=9))
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
    "Referer": "https://www.p-world.co.jp/",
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


def extract_navigation_hints(html: str, base_url: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    hints: list[str] = []

    for opt in soup.find_all("option"):
        val = (opt.get("value") or "").strip()
        txt = clean(opt.get_text(" "))
        if val or txt:
            hints.append(f"option: value={val!r}, text={txt!r}")

    for form in soup.find_all("form"):
        action = urljoin(base_url, (form.get("action") or "").strip())
        method = (form.get("method") or "GET").upper()
        inputs = [
            f"{inp.get('name')}={inp.get('value')}"
            for inp in form.find_all(["input", "select"])
            if inp.get("name")
        ]
        hints.append(f"form: {method} {action} [{', '.join(inputs)}]")

    for a in soup.find_all("a", href=True):
        href = urljoin(base_url, a["href"].strip())
        txt = clean(a.get_text(" "))
        if any(k in href.lower() or k in txt for k in ("calendar", "introduce", "month", "2026", "2027", "月", "新台")):
            hints.append(f"link: text={txt!r} -> {href}")

    # 重複を除いて先頭25件まで
    uniq: list[str] = []
    for h in hints:
        if h not in uniq:
            uniq.append(h)
    return uniq[:25]


def inspect_lines(html: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    lines = [clean(x) for x in soup.get_text("\n").splitlines() if clean(x)]
    out: list[str] = [f"総行数: {len(lines)}"]

    hit_indices: list[int] = []
    for idx, line in enumerate(lines):
        if re.search(r"(20\d{2}年\s*\d{1,2}月\s*\d{1,2}日|\d{1,2}/\d{1,2}|導入予定|導入日)", line):
            hit_indices.append(idx)

    out.append(f"日付・導入系ヒット数: {len(hit_indices)}")
    for idx in hit_indices[:6]:
        start = max(0, idx - 3)
        end = min(len(lines), idx + 6)
        out.append(f"--- ヒット付近 (line {idx}) ---")
        for j in range(start, end):
            mark = ">>" if j == idx else "  "
            out.append(f"{mark} [{j}] {lines[j]}")
    return out


def main() -> None:
    now = datetime.now(JST)
    months = [month_add(now.year, now.month, n) for n in range(3)]
    target_yms = {f"{y:04d}-{m:02d}" for y, m in months}

    print("対象年月:", sorted(target_yms))
    with requests.Session() as session:
        try:
            html = fetch_html(session, CALENDAR_URL)
        except Exception as exc:
            print(f"基本URL取得エラー: {exc}")
            raise SystemExit(0)

    for line in inspect_lines(html):
        print(line)

    print("--- ナビゲーション・月切替ヒント ---")
    for hint in extract_navigation_hints(html, CALENDAR_URL):
        print(" ", hint)

    print("調査ログ出力のため、既存JSONは変更せず終了します。")
    raise SystemExit(0)


if __name__ == "__main__":
    main()
    
