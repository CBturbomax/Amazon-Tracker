"""뷰티사무라이 '아마존' 탭이 읽는 가벼운 파일 (docs/data/beauty.json).

brands.json(2MB)·kbeauty.json(1MB)에서 화면에 쓰는 값만 추린다. 값은 다시 계산하지 않고 그대로 옮긴다.
- grid:     총합계·나라별로 자료가 온전한 시점만, 시점마다 상위 12 브랜드 [이름 번호, 제품 수]
- lines:    추이 차트에 쓰는 브랜드의 시점별 제품 수 (grid 와 같은 시점)
- latest:   나라마다 마지막으로 온전히 받은 날의 K뷰티 제품 순위 (막힌 나라는 그 전 날짜가 남는다)
- products: 제품별·나라별 순위 시계열 (못 받은 날과 100위 밖은 null, 못 받은 날은 ok 로 구분)
"""

from __future__ import annotations

from build.brands import COUNTRY_ORDER, TOTAL

GRID_ROWS = 12
GLOBAL_LINES = 6  # K뷰티 말고 같이 견줄 큰 브랜드 수


def _good(point: dict, key: str) -> bool:
    """그 시점의 그 구역 자료를 믿고 쓸 수 있는가 (총합계는 6개국 모두 정상일 때만)."""
    if point["source"] == "capture":
        return True
    if key == TOTAL:
        return bool(point.get("coverage", {}).get("complete"))
    return point["status"].get(key) == "ok"


def _count(brands: dict, brand: str, key: str, t: int) -> int | None:
    """자동 수집은 100위를 다 봤으므로 없으면 0. 캡처는 상위 브랜드만 있어 없으면 모름(null)."""
    v = brands["series"][brand]["values"][key][t]
    return 0 if v is None and brands["points"][t]["source"] == "auto" else v


def build_beauty_tab(brands: dict, kb: dict) -> dict:
    names: dict[str, int] = {}
    grid, lines = {}, {}
    kbrands = [k["brand"] for k in brands["kbeauty"]]

    good_total = [t for t, p in enumerate(brands["points"]) if _good(p, TOTAL)]
    recent: dict[str, int] = {}
    for t in good_total[-8:]:
        for row in brands["ranks"][TOTAL][t]:
            if row["b"] not in kbrands:
                recent[row["b"]] = recent.get(row["b"], 0) + row["v"]
    rivals = sorted(recent, key=lambda b: (-recent[b], b))[:GLOBAL_LINES]

    for key in [TOTAL, *COUNTRY_ORDER]:
        idx = [t for t, p in enumerate(brands["points"]) if _good(p, key) and brands["ranks"][key][t]]
        grid[key] = {
            "dates": [brands["points"][t]["date"] for t in idx],
            "rows": [[[names.setdefault(r["b"], len(names)), r["v"]] for r in brands["ranks"][key][t][:GRID_ROWS]]
                     for t in idx],
        }
        lines[key] = {b: [_count(brands, b, key, t) for t in idx]
                      for b in [*kbrands, *rivals] if b in brands["series"]}

    latest = {}
    for cc in COUNTRY_ORDER:
        for date in reversed(kb["dates"]):
            e = kb["days"][date]["countries"].get(cc)
            if e and e["status"] == "ok":
                latest[cc] = {"date": date, "ranks": e["ranks"], "prev": e["prev_ranks"],
                              "compared": e["prev_date"] is not None,
                              "out": {o["key"]: o["prev_rank"] for o in e["out"]}}
                break

    products = {k: {"name": p["short"], "company": p["company"],
                    "ranks": {cc: r for cc, r in p["ranks"].items() if any(v is not None for v in r)}}
                for k, p in kb["products"].items()}
    ok = {cc: [int(kb["days"][d]["countries"].get(cc, {}).get("status") == "ok") for d in kb["dates"]]
          for cc in COUNTRY_ORDER}
    return {
        "countries": brands["countries"],
        "companies": kb["companies"],
        "names": list(names),
        "kbeauty": kbrands,
        "rivals": rivals,
        "grid": grid,
        "lines": lines,
        "dates": kb["dates"],
        "ok": ok,
        "latest": latest,
        "products": products,
    }
