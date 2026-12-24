import json
from pathlib import Path

import pytest

from build.build_site import main

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("site")
    assert main(["--out", str(out)]) == 0
    return {n: json.loads((out / f"{n}.json").read_text(encoding="utf-8")) for n in ("beauty", "brands", "kbeauty")}


def test_grid_and_lines_copy_brand_values(built):
    b, src = built["beauty"], built["brands"]
    at = {p["date"]: t for t, p in enumerate(src["points"])}
    for key, g in b["grid"].items():
        assert len(g["dates"]) == len(g["rows"]) > 0
        for d, rows in zip(g["dates"], g["rows"]):
            assert [[b["names"][i], v] for i, v in rows] == [[r["b"], r["v"]] for r in src["ranks"][key][at[d]][:12]]
            p = src["points"][at[d]]
            if p["source"] == "auto":  # 못 받은 날은 넣지 않는다
                assert p["coverage"]["complete"] if key == "total" else p["status"][key] == "ok"
        for brand, vals in b["lines"][key].items():
            for d, v in zip(g["dates"], vals):
                want = src["series"][brand]["values"][key][at[d]]
                auto = src["points"][at[d]]["source"] == "auto"
                assert v == (0 if want is None and auto else want)  # 100위를 다 본 날에 없으면 0


def test_latest_is_last_ok_day_per_country(built):
    b, src = built["beauty"], built["kbeauty"]
    for cc, e in b["latest"].items():
        good = [d for d in src["dates"] if src["days"][d]["countries"].get(cc, {}).get("status") == "ok"]
        assert e["date"] == good[-1]
        assert e["ranks"] == src["days"][good[-1]]["countries"][cc]["ranks"]


def test_file_is_small(built):
    assert len(json.dumps(built["beauty"], ensure_ascii=False)) < 600_000
