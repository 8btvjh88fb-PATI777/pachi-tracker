#!/usr/bin/env python3
"""新台スケジュールから当月〜2か月先の機種を取得する。"""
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

KNOWN_MAKERS = (
    "SANKYO", "Bisty", "ビスティ", "京楽", "KYORAKU", "平和", "オリンピア",
    "サミー", "Sammy", "大都技研", "ユニバーサル", "メーシー", "エレコ", "ミズホ",
    "北電子", "山佐", "山佐ネクスト", "ニューギン", "豊丸", "藤商事", "サンセイR&D",
    "高尾", "西陣", "Daiichi", "タイヨーエレック", "コナミ", "エンターライズ",
    "ネット", "オーイズミ", "パイオニア", "ベルコ", "JFJ", "サンスリー", "銀座",
    "フィールズ", "アクロス", "オレンジ", "スパイキー", "三洋物産", "セブンリーグ",
    "D-light", "マルホン", "パオン・ディーピー",
)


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
    if re.search(r"(パチンコ|スマパチ|デジパチ|甘デジ|ライトミドル|大当り確率|図柄揃い|\b(e|P|PA|PLT)[A-Za-zァ-ヶ一-龠])", text):
        return "パチンコ"
    if re.search(r"(パチスロ|スロット|スマスロ|AT|ART|BT|機械割|\bL[A-Za-zァ-ヶ一-龠])", text):
        return "スロット"
    return fallback


def is_maker_line(line: str) -> bool:
    return line in KNOWN_MAKERS or any(line.startswith(m) and len(line) <= len(m) + 4 for m in KNOWN_MAKERS)


def is_noise(line: str) -> bool:
    noise_prefixes = (
        "大当り確率",
        "図柄揃い",
        "機械割",
        "導入予定",
        "導入日",
        "全",
        "更新日",
    )
    noise_words = (
        "P-WORLD",
        "p-world",
        "パチンコ店情報",
        "機種インデックス",
        "求人インデックス",
        "新台スケジュール",
        "過去1ヶ月分の一覧へ",
        "新台予定",
        "設置店舗",
        "導入予定店",
        "解析情報",
        "スペック",
        "もっと見る",
        "登録店舗数",
        "店舗",
        "Copyright",
        "1週間前更新",
        "日前更新",
        "東京都公安委員会検定通過状況",
    )
    if len(line) < 2 or len(line) > 80:
        return True
    if re.fullmatch(r"[\d,，]+", line):
        return True
    if re.search(r"\d+\s*日前更新", line):
        return True
    if any(line.startswith(p) for p in noise_prefixes):
        return True
    if "全" in line and ("パチンコ" in line or "パチスロ" in line or "スロット" in line):
        return True
    if any(w in line for w in noise_words):
        return True
    return False


def collect_calendar_urls(html: str, base_url: str, allowed_yms: set[str]) -> list[tuple[str, str]]:
    soup = BeautifulSoup(html, "html.parser")
    urls: list[tuple[str, str]] = []
    seen: set[str] = set()

    def add_url(u: str, ym: str) -> None:
        full = urljoin(base_url, u)
        if full not in seen:
            seen.add(full)
            urls.append((full, ym))

    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if "introduce_calendar.cgi" in href:
            m = re.search(r"(20\d{2})[-_/]?(\d{2})", href)
            ym = f"{m.group(1)}-{m.group(2)}" if m else ""
            if not ym or ym in allowed_yms:
                add_url(href, ym)

    return urls


def parse_page(html: str, default_ym: str, allowed_yms: set[str]) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    lines = [clean(x) for x in soup.get_text("\n").splitlines() if clean(x)]

    cur_ym = default_ym
    cur_date = ""
    cur_type = "スロット"
    cur_maker = "メーカー確認中"
    found: list[dict] = []

    for idx, line in enumerate(lines):
        if re.fullmatch(r"パチンコ|スマパチ", line):
            cur_type = "パチンコ"
            continue
        if re.fullmatch(r"パチスロ|スロット|スマスロ", line):
            cur_type = "スロット"
            continue

        ymd_slash = re.search(r"(20\d{2})/(\d{1,2})/(\d{1,2})", line)
        if ymd_slash:
            y, m, d = map(int, ymd_slash.groups())
            cur_ym = f"{y:04d}-{m:02d}"
            cur_date = f"{m:02d}/{d:02d}"
            continue

        ymd_kanji = re.search(r"(20\d{2})年\s*(\d{1,2})月\s*(\d{1,2})日", line)
        if ymd_kanji:
            y, m, d = map(int, ymd_kanji.groups())
            cur_ym = f"{y:04d}-{m:02d}"
            cur_date = f"{m:02d}/{d:02d}"
            continue

        if is_maker_line(line):
            cur_maker = line
            continue

        if not cur_date or cur_ym not in allowed_yms:
            continue

        if is_noise(line):
            continue

        next_line = lines[idx + 1] if idx + 1 < len(lines) else ""
        spec_text = next_line if re.search(r"(大当り確率|図柄揃い|機械割|1/)", next_line) else "スペック確認中"
        m_type = infer_type(f"{line} {spec_text}", cur_type)

        found.append({
            "ym": cur_ym,
            "date": cur_date,
            "type": m_type,
            "name": line,
            "maker": cur_maker,
            "spec": spec_text,
        })

    unique: dict[tuple[str, str, str, str], dict] = {}
    for item in found:
        unique[(item["ym"], item["date"], item["type"], item["name"])] = item
    return list(unique.values())


def main() -> None:
    now = datetime.now(JST)
    months = [month_add(now.year, now.month, n) for n in range(3)]
    allowed_yms = {f"{y:04d}-{m:02d}" for y, m in months}
    default_ym = f"{now.year:04d}-{now.month:02d}"
    machines: list[dict] = []
    errors: list[str] = []

    with requests.Session() as session:
        try:
            base_html = fetch_html(session, CALENDAR_URL)
        except Exception as exc:
            print(f"基本URL取得エラー: {exc}")
            raise SystemExit(0)

        machines.extend(parse_page(base_html, default_ym, allowed_yms))

        extra_urls = collect_calendar_urls(base_html, CALENDAR_URL, allowed_yms)
        for url, ym in extra_urls:
            if url == CALENDAR_URL:
                continue
            time.sleep(1.5)
            try:
                html = fetch_html(session, url)
                machines.extend(parse_page(html, ym or default_ym, allowed_yms))
            except Exception as exc:
                errors.append(f"{url}: {exc}")

    unique: dict[tuple[str, str, str, str], dict] = {}
    for item in machines:
        unique[(item["ym"], item["date"], item["type"], item["name"])] = item
    result_list = sorted(unique.values(), key=lambda x: (x["ym"], x["date"], x["type"], x["name"]))

    types = {m["type"] for m in result_list}
    if len(result_list) < 5 or types != {"パチンコ", "スロット"}:
        print("取得データが不十分なため、既存JSONは変更せず終了します。")
        print(f"抽出合計: {len(result_list)}件 / 種別: {sorted(types)}")
        for error in errors:
            print(f"  エラー: {error}")
        raise SystemExit(0)

    payload = {
        "updated_at": now.isoformat(timespec="minutes"),
        "source": "schedule",
        "range_months": 3,
        "machines": result_list,
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(result_list)}機種を更新しました。")
    print(f"パチンコ: {sum(m['type']=='パチンコ' for m in result_list)} / パチスロ: {sum(m['type']=='スロット' for m in result_list)}")
    if errors:
        print("一部ページは取得できませんでした: " + "; ".join(errors))


if __name__ == "__main__":
    main()
