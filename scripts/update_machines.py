#!/usr/bin/env python3
"""P-WORLDの新台スケジュールから当月〜2か月先の機種を取得する。"""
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


def infer_type(text: str, fallback: str) -> str:
    if re.search(r"(パチンコ|スマパチ|デジパチ|甘デジ|ライトミドル|1/|大当り確率|\b(e|P|PA|PLT)[A-Za-zァ-ヶ一-龠])", text):
        return "パチンコ"
    if re.search(r"(パチスロ|スロット|スマスロ|AT|ART|BT|機械割|\bL[A-Za-zァ-ヶ一-龠])", text):
        return "スロット"
    return fallback


def is_noise(line: str) -> bool:
    noise_words = (
        "新台スケジュール",
        "導入予定機種一覧",
        "過去の導入一覧",
        "設置店舗",
        "導入予定店",
        "解析情報",
        "スペック",
        "メーカー",
        "機種名",
        "もっと見る",
        "Copyright",
    )
    if len(line) < 3 or len(line) > 80:
        return True
    if any(w in line for w in noise_words):
        return True
    if re.fullmatch(r"[\d０-９/／\-年月日（）()・\s]+", line):
        return True
    return False


def parse_page(html: str, default_ym: str, allowed_yms: set[str]) -> tuple[list[dict], dict]:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    lines = [clean(x) for x in soup.get_text("\n").splitlines() if clean(x)]

    cur_ym = default_ym
    cur_date = ""
    cur_type = "スロット"
    found: list[dict] = []
    date_hits = 0
    candidate_samples: list[str] = []

    for line in lines:
        if re.fullmatch(r"パチンコ|スマパチ", line):
            cur_type = "パチンコ"
            continue
        if re.fullmatch(r"パチスロ|スロット|スマスロ", line):
            cur_type = "スロット"
            continue

        ymd_m = re.search(r"(20\d{2})年\s*(\d{1,2})月\s*(\d{1,2})日", line)
        if ymd_m:
            y, m, d = map(int, ymd_m.groups())
            cur_ym = f"{y:04d}-{m:02d}"
            cur_date = f"{m:02d}/{d:02d}"
            date_hits += 1
            continue

        md_m = re.fullmatch(r"(?:導入日|導入開始日)?\s*(\d{1,2})/(\d{1,2})(?:\([月火水木金土日]\))?", line)
        if md_m and cur_ym:
            m, d = map(int, md_m.groups())
            cur_date = f"{m:02d}/{d:02d}"
            date_hits += 1
            continue

        if len(candidate_samples) < 12 and not is_noise(line):
            candidate_samples.append(f"[ym={cur_ym},d={cur_date or '-'},t={cur_type}] {line}")

        if not cur_date or cur_ym not in allowed_yms:
            continue

        if is_noise(line):
            continue

        m_type = infer_type(line, cur_type)
        found.append({
            "ym": cur_ym,
            "date": cur_date,
            "type": m_type,
            "name": line,
            "maker": "メーカー確認中",
            "spec": "P-WORLD取得",
        })

    unique: dict[tuple[str, str, str, str], dict] = {}
    for item in found:
        unique[(item["ym"], item["date"], item["type"], item["name"])] = item

    stats = {
        "lines": len(lines),
        "date_hits": date_hits,
        "found": len(unique),
        "samples": candidate_samples,
    }
    return list(unique.values()), stats


def main() -> None:
    now = datetime.now(JST)
    months = [month_add(now.year, now.month, n) for n in range(3)]
    allowed_yms = {f"{y:04d}-{m:02d}" for y, m in months}
    machines: list[dict] = []
    errors: list[str] = []
    debug_logs: list[str] = []

    urls: list[tuple[str, str]] = [(CALENDAR_URL, f"{now.year:04d}-{now.month:02d}")]
    for year, month in months:
        ym = f"{year:04d}-{month:02d}"
        urls.append((f"{CALENDAR_URL}?year_month={ym}", ym))

    with requests.Session() as session:
        for idx, (url, ym) in enumerate(urls):
            if idx > 0:
                time.sleep(1.5)
            try:
                html = fetch_html(session, url)
                items, stats = parse_page(html, ym, allowed_yms)
                machines.extend(items)
                debug_logs.append(
                    f"{ym} ({url}) -> 行数:{stats['lines']}, 日付一致:{stats['date_hits']}, 抽出:{stats['found']}"
                )
                for sample in stats["samples"][:5]:
                    debug_logs.append(f"    例: {sample}")
            except Exception as exc:
                errors.append(f"{ym} ({url}): {exc}")

    types = {m["type"] for m in machines}
    if len(machines) < 5 or types != {"パチンコ", "スロット"}:
        print("取得データが不十分なため、既存JSONは変更せず終了します。")
        print(f"抽出合計: {len(machines)}件 / 種別: {sorted(types)}")
        for line in debug_logs:
            print(line)
        for error in errors:
            print(f"  エラー: {error}")
        raise SystemExit(0)

    machines.sort(key=lambda x: (x["ym"], x["date"], x["type"], x["name"]))
    payload = {
        "updated_at": now.isoformat(timespec="minutes"),
        "source": CALENDAR_URL,
        "range_months": 3,
        "machines": machines,
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(machines)}機種を更新しました。")
    print(f"パチンコ: {sum(m['type']=='パチンコ' for m in machines)} / パチスロ: {sum(m['type']=='スロット' for m in machines)}")
    if errors:
        print("一部ページは取得できませんでした: " + "; ".join(errors))


if __name__ == "__main__":
    main()

