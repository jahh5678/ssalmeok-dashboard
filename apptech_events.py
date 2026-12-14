#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""앱테크 이벤트 수집기

공개 피드 두 곳에서 경품·설문·퀴즈 이벤트를 모아
마감일이 이른 순서로 정리한 CSV 한 장을 만든다.

    python3 apptech_events.py                    # events.csv
    python3 apptech_events.py --out 오늘.csv
    python3 apptech_events.py --days 7           # 7일 안에 마감하는 것만
    python3 apptech_events.py --all              # 이미 지난 것도 포함

표준 라이브러리만 씁니다. 설치할 것은 없습니다.

출처
  · 한푼줍줍 RSS          https://hanpun.xyz/rss.xml
  · 딸깍 agent.md         https://ddalkak.work/agent.md

두 곳 모두 공개 피드입니다. 마감일은 각 피드에 적힌 값을 그대로 쓰고,
값이 없는 항목은 버립니다(추측해서 채우지 않습니다).
"""

import argparse
import csv
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta

SOURCES = {
    "hanpun": "https://hanpun.xyz/rss.xml",
    "ddalkak": "https://ddalkak.work/agent.md",
}

UA = "Mozilla/5.0 (compatible; ssalmeok-events/1.0)"


def http_get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    for enc in ("utf-8", "cp949", "euc-kr"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def find_date(text):
    """'2026-12-14 (오늘 마감)' 같은 문자열에서 YYYY-MM-DD만 뽑는다."""
    m = re.search(r"(20\d{2})-(\d{2})-(\d{2})", text or "")
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def guess_kind(*hints):
    """설명 문구에서 유형을 고른다. 애매하면 '기타'."""
    joined = " ".join(h for h in hints if h)
    for key, kind in (
        ("퀴즈", "퀴즈"),
        ("투표", "투표"),
        ("설문", "설문"),
        ("SNS", "SNS"),
        ("댓글", "SNS"),
        ("팔로우", "SNS"),
        ("공모", "공모전"),
    ):
        if key in joined:
            return kind
    return "기타"


# ---------------------------------------------------------------- 한푼줍줍

def parse_hanpun(xml_text):
    """RSS item의 description은 '경품: … / 참여: … / 주최: … / 마감: …' 꼴이다."""
    rows = []
    root = ET.fromstring(xml_text)
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        desc = item.findtext("description") or ""
        fields = {}
        for line in desc.splitlines():
            if ":" in line:
                key, _, val = line.partition(":")
                fields[key.strip()] = val.strip()
        deadline = find_date(fields.get("마감", ""))
        if not (title and link and deadline):
            continue
        rows.append({
            "마감일": deadline,
            "제목": title,
            "주최처": fields.get("주최", ""),
            "유형": guess_kind(fields.get("참여", ""), title),
            "경품": fields.get("경품", ""),
            "링크": link,
            "출처": "한푼줍줍",
        })
    return rows


# ------------------------------------------------------------------ 딸깍

BLOCK_RE = re.compile(r"^###\s+(?:\d+\.\s*)?(.+?)\s*$", re.M)


def parse_ddalkak(md_text):
    """'### 12. 제목 (주최처)' 블록마다 '- 키: 값' 줄이 이어진다."""
    rows = []
    starts = [(m.start(), m.group(1)) for m in BLOCK_RE.finditer(md_text)]
    for idx, (pos, heading) in enumerate(starts):
        end = starts[idx + 1][0] if idx + 1 < len(starts) else len(md_text)
        block = md_text[pos:end]

        head = heading.strip()
        host = ""
        m = re.match(r"(.+?)\s*\((.+)\)\s*$", head)
        if m:
            title, host = m.group(1).strip(), m.group(2).strip()
        else:
            title = head

        fields = {}
        for line in block.splitlines():
            m = re.match(r"^-\s*([^:]+):\s*(.*)$", line.strip())
            if m:
                fields[m.group(1).strip()] = m.group(2).strip()

        deadline = find_date(fields.get("마감", ""))
        link = fields.get("이벤트 페이지", "")
        if not (title and link and deadline):
            continue
        rows.append({
            "마감일": deadline,
            "제목": title,
            "주최처": host,
            "유형": guess_kind(fields.get("방식", ""), title),
            "경품": fields.get("경품", ""),
            "링크": link,
            "출처": "딸깍",
        })
    return rows


# ------------------------------------------------------------------ 정리

def dedupe(rows):
    """링크가 같거나, 제목+주최처가 같으면 한 건으로 본다."""
    seen = set()
    out = []
    for r in rows:
        link_key = re.sub(r"[?#].*$", "", r["링크"]).rstrip("/").lower()
        text_key = (r["제목"].replace(" ", ""), r["주최처"].replace(" ", ""))
        if link_key in seen or text_key in seen:
            continue
        seen.add(link_key)
        seen.add(text_key)
        out.append(r)
    return out


def main():
    ap = argparse.ArgumentParser(description="앱테크 이벤트를 모아 CSV로 저장합니다.")
    ap.add_argument("--out", default="events.csv", help="저장할 파일 (기본 events.csv)")
    ap.add_argument("--days", type=int, default=0, help="N일 안에 마감하는 것만")
    ap.add_argument("--all", action="store_true", help="이미 지난 것도 포함")
    ap.add_argument("--today", help="기준일 (YYYY-MM-DD, 기본 오늘)")
    args = ap.parse_args()

    today = date.fromisoformat(args.today) if args.today else date.today()
    limit = today + timedelta(days=args.days) if args.days else None

    rows = []
    for name, url in SOURCES.items():
        try:
            text = http_get(url)
        except Exception as e:                      # 한 곳이 죽어도 나머지는 살린다
            print(f"[skip] {name}: {e}", file=sys.stderr)
            continue
        parsed = parse_hanpun(text) if name == "hanpun" else parse_ddalkak(text)
        print(f"[ok]   {name}: {len(parsed)}건", file=sys.stderr)
        rows.extend(parsed)

    if not args.all:
        rows = [r for r in rows if r["마감일"] >= today]
    if limit:
        rows = [r for r in rows if r["마감일"] <= limit]

    rows = dedupe(sorted(rows, key=lambda r: (r["마감일"], r["제목"])))

    fields = ["마감일", "제목", "주최처", "유형", "경품", "링크", "출처"]
    with open(args.out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            r = dict(r)
            r["마감일"] = r["마감일"].isoformat()
            w.writerow(r)

    print(f"{args.out}: {len(rows)}건 (기준일 {today.isoformat()})")


if __name__ == "__main__":
    main()
