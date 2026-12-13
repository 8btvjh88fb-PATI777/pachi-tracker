#!/usr/bin/env python3
"""DMMぱちタウンの新台カレンダーから当月〜2か月先の機種を取得する。"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "new-machines.json"
BASE = "https://p-town.dmm.com/machines/new_calendar"
JST = timezone(timedelta(hours=9))
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; PACHI-TRACKER/1.0; +https://github.com/)"
}

def month_add(year: int, month: int, offset: int) -> tuple[int, int]:
    n = year * 12 + (month - 1) + offset
    return n // 12, n % 12 + 1

def clean(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip(" ・|｜")

def get_lines(year: int, month: int) -> list[str]:
    url = f"{BASE}?month={month}&year={year}"
    response = requests.get(url, headers=HEADERS, timeout=30)
    response.raise_for_status()
    response.encoding = response.apparent_encoding or "utf-8"
    soup = BeautifulSoup(response.text, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    return [clean(x) for x in soup.get_text("\n").splitlines() if clean(x)]

def parse_month(year: int, month: int) -> list[dict]:
    lines = get_lines(year, month)
    found: list[dict] = []
    date_re = re.compile(r"導入開始日\s*[：:]\s*(20\d{2})年\s*(\d{1,2})月\s*(\d{1,2})日")
    category_re = re.compile(r"^(パチンコ|パチスロ)$")
    noise = ("導入開始日", "大当り確率", "機械割", "導入予定機種一覧", "新台カレンダー")
    for i, line in enumerate(lines):
        dm = date_re.search(line)
        if not dm:
            continue
        y, m, d = map(int, dm.groups())
        # DMMのカード表示では機種名・メーカー・スペックが導入日より前に並ぶ。
        before = lines[max(0, i - 5):i]
        category = next((x for x in lines[i + 1:i + 4] if category_re.match(x)), "")
        if not category:
            # 一部ページでカテゴリの表示位置が異なる場合の保険
            category = next((x for x in reversed(before) if category_re.match(x)), "")
        if category not in ("パチンコ", "パチスロ"):
            continue
        candidates = [
            x for x in before
            if len(x) >= 3 and len(x) <= 70
            and not any(n in x for n in noise)
            and not re.fullmatch(r"[\d０-９.,〜～%％/（）()\-]+", x)
            and not category_re.match(x)
        ]
        if not candidates:
            continue
        # 機種名は通常カード内の最初の長い文字列。メーカー名等は補助情報に回す。
        name = candidates[-1]
        if len(candidates) >= 2 and re.search(r"(SANKYO|サミー|三洋|京楽|ニューギン|平和|藤商事|大都|山佐|オーイズミ|北電子|アクロス|オリンピア|サンセイ|D-light|ビスティ)", candidates[-1]):
            name = candidates[-2]
        maker = ""
        for candidate in candidates:
            if candidate != name and re.search(r"(SANKYO|サミー|三洋|京楽|ニューギン|平和|藤商事|大都|山佐|オーイズミ|北電子|アクロス|オリンピア|サンセイ|D-light|ビスティ|メーカー)", candidate):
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
    # 重複排除
    unique = {}
    for item in found:
        unique[(item["ym"], item["date"], item["type"], item["name"])] = item
    return list(unique.values())

def main() -> None:
    now = datetime.now(JST)
    months = [month_add(now.year, now.month, n) for n in range(3)]
    machines = []
    errors = []
    for year, month in months:
        try:
            machines.extend(parse_month(year, month))
        except Exception as exc:
            errors.append(f"{year}-{month:02d}: {exc}")
    # 不完全な取得で既存データを壊さない。少なくとも5件、両カテゴリを要求。
    types = {m["type"] for m in machines}
    if len(machines) < 5 or types != {"パチンコ", "スロット"}:
        print("取得データが不十分なため、既存JSONは変更しません。", file=sys.stderr)
        for error in errors:
            print(error, file=sys.stderr)
        raise SystemExit(1)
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
