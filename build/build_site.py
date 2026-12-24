"""원자료 스냅샷 → docs/data/*.json (사이트는 이 JSON만 읽는다).

    python -m build.build_site

만드는 파일
- docs/data/meta.json     마지막 수집 시각, 국가별 수집 성공/실패
- docs/data/kbeauty.json  탭 1·2용: 날짜별 회사×국가 제품 수, 증감, 신규/이탈, 제품별 순위 추이
- docs/data/beauty.json   뷰티사무라이 '아마존' 탭이 읽는 가벼운 파일 (아래 두 파일에서 추림)
- docs/data/brands.json   브랜드 랭킹 탭: 시점·나라별 브랜드 진입 개수와 순위 (과거 캡처 + 자동 수집)

모든 숫자는 여기서 원자료로 계산한다. 페이지는 고르고 그리기만 한다 (원칙 1·6).
"""

from __future__ import annotations
from datetime import date as calendar_date, timedelta

import argparse
import json
import re
import sys
from pathlib import Path

from build.beauty_tab import build_beauty_tab
from build.brands import BrandResolver, build_brands, load_imported
from scraper.brand_lookup import load_cache as load_asin_brands
from scraper.brands import load_companies, match_company
from scraper.fetchers.base import now_kst
from scraper.markets import MARKETS

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\.json$")  # .attempt-*.json(실패 기록)은 제외
USABLE = ("ok",)


def load_snapshots(data_dir: Path) -> dict[str, dict[str, dict]]:
    """{date: {country: snapshot}}"""
    out: dict[str, dict[str, dict]] = {}
    for cc in MARKETS:
        d = data_dir / "kbeauty" / cc
        if not d.is_dir():
            continue
        for p in sorted(d.iterdir()):
            if SNAPSHOT_RE.match(p.name):
                snap = json.loads(p.read_text(encoding="utf-8"))
                out.setdefault(snap["date"], {})[cc] = snap
    return out


def load_products(path: Path) -> dict[str, dict]:
    """ASIN → 제품 정보"""
    doc = json.loads(path.read_text(encoding="utf-8"))
    by_asin: dict[str, dict] = {}
    for prod in doc.get("products", []):
        for asin in prod.get("asins", []):
            by_asin[asin] = prod
    return by_asin


def build_kbeauty(snaps: dict[str, dict[str, dict]], companies, products_by_asin: dict[str, dict]) -> dict:
    dates = sorted(snaps)
    company_ids = [c.id for c in companies]
    company_by_id = {c.id: c for c in companies}
    products: dict[str, dict] = {}
    days: dict[str, dict] = {}
    prev_by_cc: dict[str, dict] = {}  # 국가별 직전 사용 가능 날짜의 결과

    for date in dates:
        day: dict[str, dict] = {}
        for cc in MARKETS:
            snap = snaps[date].get(cc)
            if snap is None:
                continue
            entry = {"status": snap["status"], "collected_at": snap["collected_at"],
                     "items": len(snap.get("items", []))}
            if snap["status"] not in USABLE:
                day[cc] = entry
                continue

            counts = {cid: 0 for cid in company_ids}
            ranks: dict[str, int] = {}
            for it in snap["items"]:
                prod = products_by_asin.get(it["asin"])
                cid = prod.get("company") if prod else None
                if cid not in company_by_id:
                    c = match_company(it.get("title"), companies)
                    cid = c.id if c else None
                if cid is None or it.get("rank") is None:
                    continue
                counts[cid] += 1
                key = prod["id"] if prod else it["asin"]  # 5개국이 대부분 같은 ASIN을 쓴다
                info = products.setdefault(key, {
                    "name": (prod or {}).get("name_ko") or it.get("title") or it["asin"],
                    "name_en": it.get("title"),
                    "company": cid,
                    "needs_review": bool(prod.get("needs_review", True)) if prod else True,
                    "registered": prod is not None,
                    "asins": {},
                })
                info["asins"][cc] = it["asin"]
                if not info["registered"] and it.get("title"):
                    info["name"] = info["name_en"] = it["title"]  # 미등록이면 최신 영문명
                ranks[key] = min(ranks.get(key, 10**6), it["rank"])

            prev = prev_by_cc.get(cc)
            if prev and prev["date"] != (calendar_date.fromisoformat(date) - timedelta(days=1)).isoformat():
                prev = None
            total = sum(counts.values())
            entry.update({
                "counts": counts,
                "total": total,
                "delta": {cid: counts[cid] - prev["counts"][cid] for cid in company_ids} if prev else None,
                "total_delta": total - prev["total"] if prev else None,
                "prev_date": prev["date"] if prev else None,
                "ranks": ranks,
                "prev_ranks": {k: prev["ranks"][k] for k in ranks if prev and k in prev["ranks"]},
                "new": sorted((k for k in ranks if prev and k not in prev["ranks"]), key=ranks.get),
                "out": sorted(({"key": k, "prev_rank": r} for k, r in prev["ranks"].items() if k not in ranks),
                              key=lambda x: x["prev_rank"]) if prev else [],
            })
            prev_by_cc[cc] = {"date": date, "counts": counts, "total": total, "ranks": ranks}
            day[cc] = entry

        # Only compare the identical complete six-country basket.
        usable = [e for e in day.values() if "counts" in e]
        complete = len(usable) == len(MARKETS)
        day_totals = {cid: sum(e["counts"][cid] for e in usable) if complete else None for cid in company_ids}
        previous_date = (calendar_date.fromisoformat(date) - timedelta(days=1)).isoformat()
        previous = days.get(previous_date)
        totals_delta = ({cid: day_totals[cid] - previous["company_totals"][cid] for cid in company_ids}
                        if complete and previous and previous["grand_total"] is not None else None)
        days[date] = {
            "countries": day,
            "company_totals": day_totals,
            "grand_total": sum(day_totals.values()) if complete else None,
            "coverage": {"complete": complete, "ok_count": len(usable), "incomplete": [cc for cc in MARKETS if day.get(cc, {}).get("status") != "ok"]},
            "company_totals_delta": totals_delta,
            "grand_total_delta": sum(totals_delta.values()) if totals_delta else None,
            "company_products": _company_products(day, products, company_ids),
        }
        days[date]["summary"] = _summary(days[date], company_by_id)

    # 추이 차트용 시계열 (dates 순서, 수집 못 한 날은 null)
    series = {cc: {cid: [days[d]["countries"].get(cc, {}).get("counts", {}).get(cid) for d in dates]
                   for cid in company_ids} for cc in MARKETS}
    series_total = {cc: [days[d]["countries"].get(cc, {}).get("total") for d in dates] for cc in MARKETS}
    for key, info in products.items():
        info["short"] = info["name"] if info["registered"] else short_title(info["name"])
        info["ranks"] = {cc: [days[d]["countries"].get(cc, {}).get("ranks", {}).get(key) for d in dates]
                         for cc in MARKETS}

    return {
        "companies": [{"id": c.id, "name": c.name} for c in companies],
        "countries": [{"cc": cc, "name": m["name"], "domain": m["domain"]} for cc, m in MARKETS.items()],
        "dates": dates,
        "latest_date": dates[-1] if dates else None,
        "days": days,
        "series": series,
        "series_total": series_total,
        "products": products,
    }


def _company_products(day: dict, products: dict, company_ids: list[str]) -> dict[str, list[dict]]:
    """회사별 제품 목록: 국가별 순위와 전일 순위. 가장 좋은 순위 순."""
    by_key: dict[str, dict] = {}
    for cc, e in day.items():
        for key, rank in e.get("ranks", {}).items():
            row = by_key.setdefault(key, {"key": key, "ranks": {}, "prev": {}, "best": rank})
            row["ranks"][cc] = rank
            if key in e["prev_ranks"]:
                row["prev"][cc] = e["prev_ranks"][key]
            row["best"] = min(row["best"], rank)
    out: dict[str, list[dict]] = {cid: [] for cid in company_ids}
    for row in sorted(by_key.values(), key=lambda r: (r["best"], -len(r["ranks"]))):
        out[products[row["key"]]["company"]].append(row)
    return out


def _summary(d: dict, company_by_id: dict) -> list[str]:
    """1~3줄 요약. 숫자는 모두 위에서 계산한 값이다."""
    lines: list[str] = []
    usable = {cc: e for cc, e in d["countries"].items() if "counts" in e}
    if not usable:
        return ["수집된 국가가 없습니다."]
    if d["grand_total"] is None:
        missing = " · ".join(MARKETS[cc]["name"] + (" 일부 수집" if d["countries"].get(cc, {}).get("status") == "partial" else " 누락") for cc in d["coverage"]["incomplete"])
        return [f"{len(usable)}/{len(MARKETS)}개국 정상 · {missing}", "비교 기준이 달라 전체 합계·순위·전일 증감을 계산하지 않습니다. 정상 수집된 국가만 개별 비교할 수 있습니다."]
    n = len(usable)
    total = d["grand_total"]
    delta = d["grand_total_delta"]
    change = "" if delta is None else (" (전일과 같음)" if delta == 0 else f" (전일 대비 {delta:+d})")
    lines.append(f"{n}개국 Top 100 안의 K뷰티 제품은 모두 {total}개{change}.")
    top = max(d["company_totals"].items(), key=lambda kv: kv[1])
    if top[1] > 0:
        lines.append(f"가장 많은 회사는 {company_by_id[top[0]].name} ({top[1]}개).")
    new = sum(len(e["new"]) for e in usable.values())
    out = sum(len(e["out"]) for e in usable.values())
    if any(e["prev_date"] for e in usable.values()):
        lines.append(f"새로 들어온 제품 {new}개, 빠진 제품 {out}개.")
    return lines


def short_title(title: str, limit: int = 60) -> str:
    """영문 제품명을 앞부분만 남긴다 (미등록 제품 표시용)."""
    t = re.split(r"\s[-–|]\s|,\s|\s\(", title, maxsplit=1)[0].strip()
    return t if len(t) <= limit else t[:limit].rsplit(" ", 1)[0] + "…"


def build_meta(snaps: dict[str, dict[str, dict]]) -> dict:
    latest = max(snaps) if snaps else None
    countries = []
    for cc, m in MARKETS.items():
        snap = snaps.get(latest, {}).get(cc) if latest else None
        countries.append({
            "cc": cc, "name": m["name"],
            "status": snap["status"] if snap else "missing",
            "collected_at": snap["collected_at"] if snap else None,
            "items": len(snap["items"]) if snap else 0,
        })
    collected = [c["collected_at"] for c in countries if c["collected_at"]]
    return {"latest_date": latest, "last_collected_at": max(collected) if collected else None,
            "countries": countries}


def write_json(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="원자료 → docs/data/*.json")
    ap.add_argument("--data-dir", type=Path, default=ROOT / "data")
    ap.add_argument("--config-dir", type=Path, default=ROOT / "config")
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "data")
    args = ap.parse_args(argv)

    snaps = load_snapshots(args.data_dir)
    companies = load_companies(args.config_dir / "brands.json")
    products = load_products(args.config_dir / "products.json")
    generated_at = now_kst().isoformat(timespec="seconds")

    kb = build_kbeauty(snaps, companies, products)
    meta = build_meta(snaps)
    write_json(args.out / "kbeauty.json", {"generated_at": generated_at, **kb})
    write_json(args.out / "meta.json", {"generated_at": generated_at, **meta})

    aliases = json.loads((args.config_dir / "brand_aliases.json").read_text(encoding="utf-8"))
    resolver = BrandResolver(aliases, load_asin_brands(args.data_dir))
    br = build_brands(snaps, load_imported(args.data_dir), resolver)
    write_json(args.out / "brands.json", {"generated_at": generated_at, **br})
    write_json(args.out / "beauty.json", {"generated_at": generated_at, "collected_at": meta["last_collected_at"],
                                          **build_beauty_tab(br, kb)})
    print(f"빌드 완료: {len(kb['dates'])}일, K뷰티 제품 {len(kb['products'])}개, "
          f"브랜드 랭킹 {len(br['points'])}개 시점·{len(br['series'])}개 브랜드 → {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
