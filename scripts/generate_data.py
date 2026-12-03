"""Deterministic synthetic dataset for SmartMarket AI (SYSTEM_DESIGN.md §10).

Everything produced here is SYNTHETIC and labelled as such. Output: JSON files in data/.
Run:  cd backend && uv run python ../scripts/generate_data.py
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.domain.core import (  # noqa: E402
    EVE_DATE,
    SERVICE_DATE,
    default_item_settings,
    rng_for,
    scaled_floor_1000,
)

SEED = 20261210
OUT = ROOT / "data"
HISTORY_DAYS = 120
HISTORY_END = SERVICE_DATE - timedelta(days=2)  # T-2 (2026-12-08)
HISTORY_START = HISTORY_END - timedelta(days=HISTORY_DAYS - 1)
PREORDER_LAUNCH = HISTORY_END - timedelta(days=59)  # B launched 60 days before T-2
HOURS = list(range(10, 21))
LUNCH_HOURS = list(range(10, 16))
DINNER_HOURS = list(range(16, 21))
HOLD_HOURS = 6
REPRESENTATION_K = 20  # each synthetic buyer stands for K people of the cluster (assumption, §10.3)

# ------------------------------------------------------------------ ingredients
# id, name, aliases, base_unit, storage_g_per_unit, needs_cold, shelf_life_days, ref price per base unit (VND)
INGREDIENTS: list[tuple[str, str, list[str], str, int, bool, int, float]] = [
    ("G01", "Gạo tẻ", ["gạo", "gao"], "g", 1, False, 30, 22.0),
    ("G02", "Sườn heo", ["sườn", "suon", "sườn heo"], "g", 1, True, 2, 160.0),
    ("G03", "Thịt nạc vai heo", ["thịt heo", "thit heo", "nạc vai", "thịt"], "g", 1, True, 2, 140.0),
    ("G04", "Thịt gà", ["gà", "ga", "thịt gà"], "g", 1, True, 2, 95.0),
    ("G05", "Thịt bò", ["bò", "bo", "thịt bò"], "g", 1, True, 2, 260.0),
    ("G06", "Trứng gà", ["trứng", "trung", "hột gà"], "cai", 60, True, 10, 3500.0),
    ("G07", "Đậu hũ", ["đậu hũ", "dau hu", "đậu phụ", "tàu hũ"], "g", 1, True, 2, 30.0),
    ("G08", "Rau sống các loại", ["rau", "rau sống", "rau song"], "g", 1, True, 1, 35.0),
    ("G09", "Bánh phở", ["bánh phở", "banh pho"], "g", 1, True, 1, 25.0),
    ("G10", "Bún tươi", ["bún", "bun"], "g", 1, True, 1, 20.0),
    ("G11", "Bánh mì ổ", ["bánh mì", "banh mi", "ổ bánh mì"], "cai", 80, False, 1, 3000.0),
    ("G12", "Gạo nếp", ["nếp", "nep", "gạo nếp"], "g", 1, False, 30, 32.0),
    ("G13", "Xương ống heo", ["xương", "xuong", "xương ống"], "g", 1, True, 2, 60.0),
    ("G14", "Chả lụa", ["chả lụa", "cha lua", "giò lụa"], "g", 1, True, 5, 180.0),
    ("G15", "Pa tê", ["pa tê", "pate", "pa-tê"], "g", 1, True, 5, 150.0),
    ("G16", "Dưa leo", ["dưa leo", "dua leo", "dưa chuột"], "g", 1, True, 3, 25.0),
    ("G17", "Lá trà", ["trà", "tra", "lá trà"], "g", 1, False, 60, 300.0),
    ("G18", "Sữa đặc", ["sữa đặc", "sua dac", "sữa"], "ml", 1, False, 30, 70.0),
    ("G19", "Trân châu", ["trân châu", "tran chau"], "g", 1, False, 2, 60.0),
    ("G20", "Đường", ["đường", "duong"], "g", 1, False, 90, 22.0),
    ("G21", "Tôm", ["tôm", "tom"], "g", 1, True, 1, 280.0),
    ("G22", "Đậu phộng", ["đậu phộng", "dau phong", "lạc"], "g", 1, False, 30, 70.0),
    ("G23", "Nấm", ["nấm", "nam"], "g", 1, True, 3, 80.0),
    ("G24", "Lạp xưởng", ["lạp xưởng", "lap xuong"], "g", 1, True, 10, 220.0),
]
ING = {i[0]: i for i in INGREDIENTS}

# ------------------------------------------------------------------ merchants & menu
# merchant: id, name, category, capacity, cold_storage_g, budget, walk_m
MERCHANTS = [
    ("M01", "Cơm Tấm Cô Ba (giả lập)", "com", 160, 40000, 3_000_000, 250),
    ("M02", "Phở Gia Truyền Chú Tư (giả lập)", "bun_pho", 140, 50000, 3_500_000, 400),
    ("M03", "Cơm Gà Xối Mỡ Út Hiền (giả lập)", "com", 130, 35000, 2_500_000, 300),
    ("M04", "Bánh Mì Anh Năm (giả lập)", "banh_mi", 180, 20000, 1_800_000, 150),
    ("M05", "Xôi Bà Sáu (giả lập)", "xoi", 150, 15000, 1_500_000, 350),
    ("M06", "Bún Bò Huế O Lan (giả lập)", "bun_pho", 130, 45000, 3_000_000, 500),
    ("M07", "Trà Sữa Mây (giả lập)", "do_uong", 200, 10000, 1_200_000, 200),
    ("M08", "Cơm Chay An Lạc (giả lập)", "com", 100, 20000, 1_500_000, 450),
]


@dataclass(frozen=True)
class Item:
    item_id: str
    merchant_id: str
    name: str
    description: str
    tags: list[str]
    is_spicy: bool | None
    is_vegetarian: bool | None
    allergens: list[str] | None
    price: int
    bom: dict[str, int]
    base_demand: float  # mean walk-in portions/day on a normal weekday


def _items() -> list[Item]:
    raw = [
        # M01 cơm tấm
        ("I0101", "M01", "Cơm tấm sườn nướng", "Cơm tấm với sườn heo nướng than, mỡ hành, nước mắm", ["cơm", "sườn", "nướng", "cơm tấm"], False, False, [], 40000, {"G01": 180, "G02": 150, "G08": 30}, 34),
        ("I0102", "M01", "Cơm tấm bì chả trứng", "Cơm tấm bì, chả trứng hấp, đồ chua", ["cơm", "chả", "trứng", "cơm tấm"], False, False, ["trung"], 35000, {"G01": 180, "G03": 60, "G06": 1, "G08": 30}, 26),
        ("I0103", "M01", "Cơm tấm sườn bì chả", "Đĩa cơm tấm đầy đủ sườn, bì, chả", ["cơm", "sườn", "chả", "đầy đủ"], False, False, ["trung"], 50000, {"G01": 200, "G02": 150, "G03": 50, "G06": 1, "G08": 30}, 18),
        ("I0104", "M01", "Cơm tấm gà nướng sả ớt", "Cơm tấm với đùi gà nướng sả ớt cay", ["cơm", "gà", "nướng", "cay"], True, False, [], 38000, {"G01": 180, "G04": 200, "G08": 30}, 16),
        ("I0105", "M01", "Canh rau củ", "Canh rau củ nấu xương thanh mát", ["canh", "rau"], False, False, [], 10000, {"G08": 80, "G13": 50}, 12),
        # M02 phở
        ("I0201", "M02", "Phở bò tái", "Phở bò tái, nước dùng xương hầm 8 tiếng", ["phở", "bò", "nước"], False, False, [], 45000, {"G09": 180, "G05": 90, "G13": 150, "G08": 20}, 30),
        ("I0202", "M02", "Phở gà", "Phở gà ta xé, hành lá", ["phở", "gà", "nước"], False, False, [], 40000, {"G09": 180, "G04": 110, "G13": 150, "G08": 20}, 22),
        ("I0203", "M02", "Phở bò viên", "Phở bò viên dai giòn", ["phở", "bò viên", "nước"], False, False, [], 40000, {"G09": 180, "G05": 70, "G13": 150, "G08": 20}, 15),
        ("I0204", "M02", "Phở chay nấm", "Phở chay nước dùng rau củ và nấm", ["phở", "chay", "nấm"], False, True, [], 35000, {"G09": 180, "G23": 100, "G07": 60, "G08": 30}, 8),
        ("I0205", "M02", "Phở bò sa tế", "Phở bò tái với sa tế cay", ["phở", "bò", "cay", "sa tế"], True, False, ["dau_phong"], 48000, {"G09": 180, "G05": 100, "G13": 150, "G22": 10}, 10),
        # M03 cơm gà
        ("I0301", "M03", "Cơm gà xối mỡ", "Đùi gà chiên xối mỡ giòn, cơm chiên", ["cơm", "gà", "chiên", "giòn"], False, False, [], 38000, {"G01": 180, "G04": 220, "G08": 20}, 30),
        ("I0302", "M03", "Cơm gà luộc", "Gà luộc lá chanh, cơm nấu nước gà", ["cơm", "gà", "luộc", "thanh"], False, False, [], 35000, {"G01": 180, "G04": 180, "G08": 30}, 18),
        ("I0303", "M03", "Cơm gà sốt cay", "Gà chiên sốt cay Hàn Quốc", ["cơm", "gà", "cay", "sốt"], True, False, ["dau_nanh"], 40000, {"G01": 180, "G04": 220}, 14),
        ("I0304", "M03", "Cơm chiên trứng", "Cơm chiên trứng lạp xưởng", ["cơm", "chiên", "trứng", "lạp xưởng"], False, False, ["trung"], 32000, {"G01": 220, "G06": 1, "G24": 40}, 12),
        ("I0305", "M03", "Gà xé phay", "Gà xé trộn rau răm, hành phi", ["gà", "gỏi", "rau"], None, False, [], 35000, {"G04": 160, "G08": 60}, 9),
        # M04 bánh mì
        ("I0401", "M04", "Bánh mì thịt chả", "Bánh mì pa tê, chả lụa, thịt nguội, dưa leo", ["bánh mì", "chả", "pa tê"], False, False, ["gluten"], 25000, {"G11": 1, "G14": 40, "G15": 20, "G16": 20}, 45),
        ("I0402", "M04", "Bánh mì trứng ốp la", "Bánh mì hai trứng ốp la", ["bánh mì", "trứng"], False, True, ["gluten", "trung"], 20000, {"G11": 1, "G06": 2, "G16": 20}, 30),
        ("I0403", "M04", "Bánh mì xíu mại", "Bánh mì xíu mại sốt cà", ["bánh mì", "xíu mại", "thịt"], False, False, ["gluten"], 25000, {"G11": 1, "G03": 70, "G16": 15}, 22),
        ("I0404", "M04", "Bánh mì gà xé", "Bánh mì gà xé sốt bơ", ["bánh mì", "gà"], False, False, ["gluten", "sua"], 25000, {"G11": 1, "G04": 70, "G16": 20}, 18),
        ("I0405", "M04", "Bánh mì chay", "Bánh mì đậu hũ, nấm xào", ["bánh mì", "chay", "đậu hũ"], False, True, ["gluten", "dau_nanh"], 20000, {"G11": 1, "G07": 60, "G23": 40}, 10),
        # M05 xôi
        ("I0501", "M05", "Xôi mặn đầy đủ", "Xôi lạp xưởng, chả lụa, trứng cút, hành phi", ["xôi", "lạp xưởng", "chả"], False, False, ["trung"], 25000, {"G12": 160, "G24": 30, "G14": 30, "G06": 1}, 40),
        ("I0502", "M05", "Xôi gà", "Xôi nếp với gà xé, mỡ hành", ["xôi", "gà"], False, False, [], 25000, {"G12": 160, "G04": 80}, 25),
        ("I0503", "M05", "Xôi đậu phộng", "Xôi đậu phộng muối mè", ["xôi", "đậu phộng", "chay"], False, True, ["dau_phong"], 15000, {"G12": 160, "G22": 30}, 18),
        ("I0504", "M05", "Xôi xéo", "Xôi xéo đậu xanh, hành phi", ["xôi", "chay"], False, True, [], 15000, {"G12": 160, "G07": 20}, 15),
        ("I0505", "M05", "Xôi thịt kho trứng", "Xôi với thịt kho trứng", ["xôi", "thịt kho", "trứng"], False, False, ["trung"], 30000, {"G12": 160, "G03": 80, "G06": 1}, 14),
        # M06 bún bò
        ("I0601", "M06", "Bún bò Huế đặc biệt", "Bún bò Huế giò heo, chả cua, sa tế", ["bún", "bò", "cay", "nước"], True, False, ["hai_san"], 50000, {"G10": 200, "G05": 90, "G13": 180, "G08": 20}, 28),
        ("I0602", "M06", "Bún bò Huế thường", "Bún bò Huế nạm, ít cay", ["bún", "bò", "nước"], None, False, [], 40000, {"G10": 200, "G05": 70, "G13": 180, "G08": 20}, 22),
        ("I0603", "M06", "Bún riêu cua", "Bún riêu cua đồng, đậu hũ chiên", ["bún", "riêu", "cua", "nước"], False, False, ["hai_san"], 38000, {"G10": 200, "G07": 40, "G21": 30, "G08": 30}, 15),
        ("I0604", "M06", "Bún thịt nướng", "Bún thịt nướng chả giò, nước mắm chua ngọt", ["bún", "thịt", "nướng", "khô"], False, False, ["dau_phong"], 40000, {"G10": 200, "G03": 120, "G08": 50, "G22": 10}, 20),
        ("I0605", "M06", "Bún chay", "Bún chay nấm, đậu hũ, nước dùng rau củ", ["bún", "chay", "nấm"], False, True, ["dau_nanh"], 32000, {"G10": 200, "G23": 80, "G07": 60}, 8),
        # M07 trà sữa
        ("I0701", "M07", "Trà sữa trân châu", "Trà sữa truyền thống với trân châu đen", ["trà sữa", "trân châu", "uống"], False, True, ["sua"], 30000, {"G17": 8, "G18": 40, "G19": 50, "G20": 20}, 55),
        ("I0702", "M07", "Trà đào cam sả", "Trà đào cam sả mát lạnh", ["trà", "đào", "uống"], False, True, [], 28000, {"G17": 6, "G20": 25}, 35),
        ("I0703", "M07", "Trà chanh", "Trà chanh giã tay", ["trà", "chanh", "uống"], False, True, [], 15000, {"G17": 5, "G20": 20}, 40),
        ("I0704", "M07", "Sữa tươi trân châu đường đen", "Sữa tươi với trân châu đường đen", ["sữa", "trân châu", "uống"], False, True, ["sua"], 32000, {"G18": 80, "G19": 60, "G20": 25}, 25),
        ("I0705", "M07", "Trà sữa không đường", "Trà sữa ít ngọt cho người ăn kiêng", ["trà sữa", "ít ngọt", "uống"], False, True, ["sua"], 28000, {"G17": 8, "G18": 40}, 12),
        # M08 cơm chay
        ("I0801", "M08", "Cơm chay thập cẩm", "Cơm với đậu hũ, nấm, rau củ xào", ["cơm", "chay", "đậu hũ", "nấm"], False, True, ["dau_nanh"], 30000, {"G01": 180, "G07": 80, "G23": 60, "G08": 40}, 22),
        ("I0802", "M08", "Cơm chay đậu hũ sốt cà", "Đậu hũ chiên sốt cà chua", ["cơm", "chay", "đậu hũ"], False, True, ["dau_nanh"], 28000, {"G01": 180, "G07": 120, "G08": 30}, 16),
        ("I0803", "M08", "Cơm chay nấm kho tiêu", "Nấm kho tiêu đậm đà", ["cơm", "chay", "nấm"], False, True, [], 30000, {"G01": 180, "G23": 120}, 12),
        ("I0804", "M08", "Mì xào chay", "Mì xào rau củ, nấm", ["mì", "chay", "xào"], False, True, ["gluten"], 28000, {"G23": 60, "G08": 60, "G10": 150}, 9),
        ("I0805", "M08", "Cơm chay cay Tứ Xuyên", "Đậu hũ Ma Bà cay tê", ["cơm", "chay", "cay", "đậu hũ"], True, True, ["dau_nanh"], 32000, {"G01": 180, "G07": 120}, 7),
    ]
    return [Item(*r) for r in raw]  # type: ignore[arg-type]


ITEMS = _items()

# ------------------------------------------------------------------ hourly profiles (10..20)
PROFILES: dict[str, list[float]] = {
    "com": [0.06, 0.22, 0.24, 0.12, 0.04, 0.03, 0.05, 0.10, 0.08, 0.04, 0.02],
    "bun_pho": [0.10, 0.18, 0.20, 0.10, 0.05, 0.04, 0.06, 0.10, 0.09, 0.05, 0.03],
    "banh_mi": [0.14, 0.18, 0.16, 0.08, 0.06, 0.06, 0.08, 0.10, 0.07, 0.04, 0.03],
    "xoi": [0.18, 0.20, 0.16, 0.08, 0.05, 0.05, 0.07, 0.09, 0.06, 0.04, 0.02],
    "do_uong": [0.05, 0.07, 0.09, 0.11, 0.12, 0.12, 0.11, 0.10, 0.09, 0.08, 0.06],
}

# ------------------------------------------------------------------ suppliers
WHOLESALE_S01 = {"G02", "G03", "G04", "G05", "G13", "G14", "G15", "G21", "G24"}  # meats
# availability-limited offers (packs) to exercise quotas
LIMITED = {("S01", "G05"): 14, ("S01", "G02"): 12}


def _pack_size(ing_id: str) -> int:
    unit = ING[ing_id][3]
    if unit == "cai":
        return 30
    if ing_id in {"G01", "G12", "G20"}:
        return 10000  # 10 kg bags
    if ing_id in {"G17"}:
        return 1000
    return 1000  # 1 kg / 1 L packs


def _wholesale_tiers(ing_id: str, pack: int) -> list[tuple[int, int, int]]:
    ref = ING[ing_id][7]
    base = ref * pack
    t1 = int(round(base * 0.95 / 1000)) * 1000 or 1000
    t2 = int(round(base * 0.88 / 1000)) * 1000 or 1000
    t3 = int(round(base * 0.82 / 1000)) * 1000 or 1000
    t2, t3 = min(t2, t1), min(t3, min(t2, t1))
    return [(1, 2, t1), (2, 6, t2), (3, 15, t3)]


def build_suppliers() -> tuple[list[dict], list[dict], list[dict]]:
    suppliers = [
        {"supplier_id": "S01", "name": "Đầu mối thịt tươi (giả lập)", "kind": "wholesale", "delivery_fee_per_drop_vnd": 20000, "cutoff_time": "20:00", "delivery_time": "06:00"},
        {"supplier_id": "S02", "name": "Nông sản tổng hợp (giả lập)", "kind": "wholesale", "delivery_fee_per_drop_vnd": 15000, "cutoff_time": "20:00", "delivery_time": "06:00"},
        {"supplier_id": "RETAIL", "name": "Chợ lẻ tham chiếu (giả lập)", "kind": "retail_virtual", "delivery_fee_per_drop_vnd": 0, "cutoff_time": "20:00", "delivery_time": "06:00"},
    ]
    offers: list[dict] = []
    tiers: list[dict] = []
    for ing_id, *_rest in INGREDIENTS:
        sup = "S01" if ing_id in WHOLESALE_S01 else "S02"
        pack = _pack_size(ing_id)
        oid = f"{sup}-{ing_id}"
        offers.append({"offer_id": oid, "supplier_id": sup, "ingredient_id": ing_id, "pack_size": pack, "available_packs": LIMITED.get((sup, ing_id))})
        for tier_no, min_packs, price in _wholesale_tiers(ing_id, pack):
            tiers.append({"offer_id": oid, "tier_no": tier_no, "min_packs": min_packs, "price_per_pack_vnd": price})
        # retail: small packs, +30 %, no minimum, unlimited
        unit = ING[ing_id][3]
        rpack = 1 if unit == "cai" else 100
        rprice = max(1000, int(math.ceil(ING[ing_id][7] * rpack * 1.30 / 100.0)) * 100)
        roid = f"RETAIL-{ing_id}"
        offers.append({"offer_id": roid, "supplier_id": "RETAIL", "ingredient_id": ing_id, "pack_size": rpack, "available_packs": None})
        tiers.append({"offer_id": roid, "tier_no": 1, "min_packs": 1, "price_per_pack_vnd": rprice})
    return suppliers, offers, tiers


# ------------------------------------------------------------------ calendar
HOLIDAYS = {date(2026, 9, 2), date(2026, 9, 1)}


def build_calendar() -> list[dict]:
    rows = []
    d = HISTORY_START
    end = SERVICE_DATE + timedelta(days=10)
    while d <= end:
        g = rng_for(SEED, "rain", d.isoformat())
        rain = bool(g.random() < (0.35 if d.month in (9, 10, 11) else 0.2))
        flip = bool(rng_for(SEED, "rain_forecast", d.isoformat()).random() < 0.2)
        rows.append({"date": d.isoformat(), "dow": d.weekday(), "is_weekend": d.weekday() >= 5, "is_holiday": d in HOLIDAYS, "rain": rain, "rain_forecast": rain != flip, "is_synthetic": True})
        d += timedelta(days=1)
    return rows


DOW_FACTOR = [1.00, 1.02, 1.03, 1.05, 0.98, 0.70, 0.60]


def expected_demand(item: Item, d: date, cal: dict[str, dict]) -> float:
    c = cal[d.isoformat()]
    trend = 1.0 + 0.04 * math.sin((d - HISTORY_START).days / 17.0 + int(item.item_id[1:]))
    mu = item.base_demand * DOW_FACTOR[d.weekday()] * (0.85 if c["rain"] else 1.0) * trend
    if c["is_holiday"]:
        mu *= 0.5
    return mu


def negbin(g: np.random.Generator, mean: float, r: float) -> int:
    p = r / (r + mean)
    return int(g.negative_binomial(r, p))


def hourly_split(g: np.random.Generator, total: int, shares: list[float]) -> list[int]:
    return [int(x) for x in g.multinomial(total, np.array(shares) / sum(shares))]


def build_history(cal: dict[str, dict]) -> list[dict]:
    rows: list[dict] = []
    merchant_cat = {m[0]: m[2] for m in MERCHANTS}
    for it in ITEMS:
        cat = merchant_cat[it.merchant_id]
        shares = PROFILES[cat]
        rho_l = sum(shares[:6])
        r_disp = 10.0
        d = HISTORY_START
        while d <= HISTORY_END:
            g = rng_for(SEED, "hist", it.item_id, d.isoformat())
            mu = expected_demand(it, d, cal)
            true = negbin(g, mu, r_disp)
            hourly = hourly_split(g, true, shares)
            cook_l = math.ceil(mu * rho_l * g.uniform(1.0, 1.3))
            cook_d = math.ceil(mu * (1 - rho_l) * g.uniform(1.0, 1.3))
            sold_l, so_l = _serve(hourly[:6], cook_l, LUNCH_HOURS)
            sold_d, so_d = _serve(hourly[6:], cook_d, DINNER_HOURS)
            rows.append({"item_id": it.item_id, "date": d.isoformat(), "channel": "walk_in", "qty_sold": sold_l + sold_d, "qty_available": cook_l + cook_d, "stockout": so_l is not None or so_d is not None, "stockout_hour_lunch": so_l, "stockout_hour_dinner": so_d, "unit_price_vnd": it.price, "source": "synthetic_generator"})
            if d >= PREORDER_LAUNCH:
                lam_plan, lam_sd = preorder_rates(it)
                p_pre = scaled_floor_1000(it.price, 9, 10)
                rows.append({"item_id": it.item_id, "date": d.isoformat(), "channel": "preorder_meal_plan", "qty_sold": int(g.poisson(lam_plan)), "qty_available": None, "stockout": False, "stockout_hour_lunch": None, "stockout_hour_dinner": None, "unit_price_vnd": p_pre, "source": "synthetic_generator"})
                rows.append({"item_id": it.item_id, "date": d.isoformat(), "channel": "preorder_same_day", "qty_sold": int(g.poisson(lam_sd)), "qty_available": None, "stockout": False, "stockout_hour_lunch": None, "stockout_hour_dinner": None, "unit_price_vnd": p_pre, "source": "synthetic_generator"})
            d += timedelta(days=1)
    return rows


def _serve(hourly: list[int], cooked: int, hours: list[int]) -> tuple[int, int | None]:
    """Serve hourly demand from a batch; return (sold, stockout_hour or None)."""
    left = cooked
    sold = 0
    for h, dem in zip(hours, hourly, strict=True):
        take = min(left, dem)
        sold += take
        left -= take
        if left == 0 and dem > take:
            return sold, h
    return sold, None


TRUTH_DISPERSION = 10.0


def build_truth_params(cal: dict[str, dict]) -> list[dict]:
    """Generative parameters of day T's hidden walk-in demand: the simulator redraws the day for
    every session seed (§10.5b); the default seed reproduces ``sim_truth_demand`` exactly."""
    return [
        {"item_id": it.item_id, "date": SERVICE_DATE.isoformat(), "mean": expected_demand(it, SERVICE_DATE, cal), "dispersion": TRUTH_DISPERSION}
        for it in ITEMS
    ]


def build_truth(cal: dict[str, dict]) -> list[dict]:
    rows = []
    merchant_cat = {m[0]: m[2] for m in MERCHANTS}
    for it in ITEMS:
        g = rng_for(SEED, "truth", it.item_id, SERVICE_DATE.isoformat())
        true = negbin(g, expected_demand(it, SERVICE_DATE, cal), TRUTH_DISPERSION)
        for h, q in zip(HOURS, hourly_split(g, true, PROFILES[merchant_cat[it.merchant_id]]), strict=True):
            rows.append({"item_id": it.item_id, "date": SERVICE_DATE.isoformat(), "hour": h, "true_demand": q})
    return rows


# ------------------------------------------------------------------ buyers
GIVEN = ["An", "Bình", "Châu", "Dũng", "Giang", "Hà", "Hải", "Hạnh", "Hiếu", "Hoa", "Huy", "Khánh", "Khoa", "Lan", "Linh", "Long", "Mai", "My", "Nam", "Ngân", "Nghĩa", "Ngọc", "Nhi", "Phong", "Phúc", "Quân", "Quyên", "Sơn", "Tâm", "Thảo", "Thắng", "Thư", "Tiến", "Trang", "Trí", "Trinh", "Tú", "Tuấn", "Vy", "Yến"]


def build_buyers() -> list[dict]:
    out = []
    for i, name in enumerate(GIVEN, start=1):
        g = rng_for(SEED, "buyer", i)
        allergens = []
        if g.random() < 0.08:
            allergens.append("dau_phong")
        if g.random() < 0.06:
            allergens.append("hai_san")
        prefs = {
            "not_spicy": bool(g.random() < 0.35),
            "vegetarian": bool(g.random() < 0.1),
            "allergens": allergens,
            "likes": [x for x in ["cơm", "phở", "bún", "bánh mì", "xôi", "trà sữa", "gà", "bò"] if g.random() < 0.3],
        }
        out.append({"buyer_id": f"B{i:02d}", "cluster_id": "C01", "display_name": f"{name} (giả lập)", "lunch_budget_vnd": int(g.choice([30000, 35000, 40000, 45000, 50000])), "prefs": prefs, "p_meal_plan": round(float(g.uniform(0.15, 0.45)), 2), "p_same_day": round(float(g.uniform(0.05, 0.25)), 2), "p_golden_hour": round(float(g.uniform(0.1, 0.5)), 2), "p_pickup": round(float(g.uniform(0.85, 0.98)), 2)})
    return out


def item_ok_for(prefs: dict, it: Item) -> bool:
    if prefs["not_spicy"] and it.is_spicy is not False:
        return False
    if prefs["vegetarian"] and it.is_vegetarian is not True:
        return False
    return not (prefs["allergens"] and (it.allergens is None or set(prefs["allergens"]) & set(it.allergens)))


def build_gh_params(buyers: list[dict]) -> list[dict]:
    allowed = {b["buyer_id"]: [it.item_id for it in ITEMS if item_ok_for(b["prefs"], it)] for b in buyers}
    rows = []
    for it in ITEMS:
        beta = 0.0
        for b in buyers:
            n_b = len(allowed[b["buyer_id"]])
            if n_b and it.item_id in allowed[b["buyer_id"]]:
                beta += b["p_golden_hour"] / n_b
        rows.append({"item_id": it.item_id, "beta": round(0.5 * REPRESENTATION_K * beta, 2), "is_assumption": True})
    return rows


def preorder_rates(it: Item) -> tuple[float, float]:
    """Daily Poisson rates of meal-plan and same-day pre-orders (same as history, §10.4)."""
    return max(0.5, it.base_demand * 0.12), max(0.3, it.base_demand * 0.05)


def build_seed_preorders() -> list[dict]:
    """Agents' existing meal-plan pre-orders for day T (status held at P0), anonymous agent
    buyers ``pre_<item>_<n>``, drawn from the same rate as the history channel."""
    by_merchant: dict[str, list[Item]] = {}
    for it in ITEMS:
        by_merchant.setdefault(it.merchant_id, []).append(it)
    capacity = {m[0]: m[3] for m in MERCHANTS}
    out = []
    for it in ITEMS:
        cap = default_item_settings(it.price, capacity[it.merchant_id], len(by_merchant[it.merchant_id]))[2]
        n = min(cap, int(rng_for(SEED, "seedpre", it.item_id).poisson(preorder_rates(it)[0])))
        for k in range(n):
            out.append({"buyer_id": f"pre_{it.item_id}_{k + 1}", "merchant_id": it.merchant_id, "item_id": it.item_id, "service_date": SERVICE_DATE.isoformat(), "qty": 1, "unit_price_vnd": scaled_floor_1000(it.price, 9, 10), "list_price_vnd": it.price})
    return out


def build_same_day_rates() -> list[dict]:
    return [{"item_id": it.item_id, "lambda_same_day": round(preorder_rates(it)[1], 3)} for it in ITEMS]


def build_seed_lots() -> list[dict]:
    """Ingredient stock on hand at end of T-1 per merchant (roughly 30–60 % of a day)."""
    out = []
    by_merchant: dict[str, dict[str, float]] = {}
    for it in ITEMS:
        need = by_merchant.setdefault(it.merchant_id, {})
        for ing, q in it.bom.items():
            need[ing] = need.get(ing, 0.0) + q * it.base_demand
    for mid, need in sorted(by_merchant.items()):
        for ing, daily in sorted(need.items()):
            g = rng_for(SEED, "lot", mid, ing)
            shelf = ING[ing][6]
            frac = float(g.uniform(0.3, 0.6)) if shelf > 2 else float(g.uniform(0.05, 0.2))
            qty = int(daily * frac)
            if qty <= 0:
                continue
            received = EVE_DATE if shelf <= 2 else EVE_DATE - timedelta(days=int(g.integers(1, min(shelf, 4))))
            expiry = received + timedelta(days=shelf - 1)
            if expiry < SERVICE_DATE:
                continue
            cost = int(qty * ING[ing][7])
            out.append({"merchant_id": mid, "ingredient_id": ing, "qty": qty, "total_cost_vnd": cost, "received_date": received.isoformat(), "expiry_date": expiry.isoformat()})
    return out


def main() -> None:
    OUT.mkdir(exist_ok=True)
    cal_rows = build_calendar()
    cal = {r["date"]: r for r in cal_rows}
    suppliers, offers, tiers = build_suppliers()
    buyers = build_buyers()
    merchants = [{"merchant_id": m[0], "cluster_id": "C01", "name": m[1], "category": m[2], "open_time": "06:00", "close_time": "21:00", "daily_cook_capacity": m[3], "cold_storage_g": m[4], "ingredient_budget_vnd": m[5], "walk_distance_m": m[6], "default_auto_standalone": False, "is_synthetic": True} for m in MERCHANTS]
    cat = {m[0]: m[2] for m in MERCHANTS}
    items = [{"item_id": it.item_id, "merchant_id": it.merchant_id, "name": it.name, "description": it.description, "tags": it.tags, "is_spicy": it.is_spicy, "is_vegetarian": it.is_vegetarian, "allergens": it.allergens, "default_list_price_vnd": it.price, "bom_cost_ref_vnd": int(sum(q * ING[g][7] for g, q in it.bom.items())), "category": cat[it.merchant_id]} for it in ITEMS]
    recipes = [{"item_id": it.item_id, "ingredient_id": g, "qty_per_portion": q} for it in ITEMS for g, q in it.bom.items()]
    ingredients = [{"ingredient_id": i[0], "name": i[1], "aliases": i[2], "base_unit": i[3], "storage_g_per_unit": i[4], "needs_cold": i[5], "shelf_life_days": i[6], "ref_price_per_unit_vnd": i[7]} for i in INGREDIENTS]
    profiles = [{"category": c, "hour": h, "share": s} for c, shares in PROFILES.items() for h, s in zip(HOURS, shares, strict=True)]
    hold = [{"category": c, "max_hold_hours": HOLD_HOURS, "is_assumption": True} for c in PROFILES]
    files = {
        "clusters": [{"cluster_id": "C01", "name": "Cụm quanh trường đại học (giả lập)", "is_synthetic": True}],
        "merchants": merchants,
        "menu_items": items,
        "ingredients": ingredients,
        "recipes": recipes,
        "suppliers": suppliers,
        "supplier_offers": offers,
        "supplier_price_tiers": tiers,
        "calendar_features": cal_rows,
        "hourly_profiles": profiles,
        "hold_policy": hold,
        "sales_history": build_history(cal),
        "sim_truth_demand": build_truth(cal),
        "sim_truth_params": build_truth_params(cal),
        "synthetic_buyers": buyers,
        "gh_demand_params": build_gh_params(buyers),
        "seed_preorders": build_seed_preorders(),
        "same_day_rates": build_same_day_rates(),
        "seed_lots": build_seed_lots(),
    }
    digest = hashlib.sha256()
    for name, rows in files.items():
        text = json.dumps(rows, ensure_ascii=False, indent=1, sort_keys=True)
        (OUT / f"{name}.json").write_text(text + "\n", encoding="utf-8")
        digest.update(text.encode("utf-8"))
    manifest = {"dataset_version": digest.hexdigest()[:16], "seed": SEED, "synthetic": True, "counts": {k: len(v) for k, v in files.items()}}
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False))


if __name__ == "__main__":
    main()
