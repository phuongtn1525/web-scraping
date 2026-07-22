from __future__ import annotations

import argparse
import csv
import re
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any

import pdfplumber

from scrapers_pdf.base_pdf_scraper import BasePdfScraper, CANONICAL_FIELDS, fold


class DucatiPdfScraper(BasePdfScraper):


    brand = "ducati"
    pdf_dir = "data/raw-pdf/ducati"
    default_category = "other"
    spec_source_market = "GLOBAL"
    spec_is_foreign = True

    model_map: dict[str, list[dict[str, Any]]] = {
        "Brochure_SuperSport_950": [
            {"model_name": "SuperSport 950", "category": "sport", "model_year": None,
             "variant": "supersport_950"},
            {"model_name": "SuperSport 950 S", "category": "sport", "model_year": None,
             "variant": "supersport_950_s"},
        ],
        "DesertX_2022": [
            {"model_name": "DesertX", "category": "adventure", "model_year": 2022,
             "variant": "desertx"},
        ],
        "DesertX_Rally2024": [
            {"model_name": "DesertX Rally", "category": "adventure", "model_year": 2024,
             "variant": "desertx_rally"},
        ],
        "Diavel_V4_2023": [
            {"model_name": "Diavel V4", "category": "cruiser", "model_year": 2023,
             "variant": "diavel_v4"},
        ],
        "Ducati_Monster": [
            {"model_name": "Monster", "category": "naked", "model_year": None,
             "variant": "monster"},
            {"model_name": "Monster+", "category": "naked", "model_year": None,
             "variant": "monster_plus"},
        ],
        "Hypermotard_698_Mono_2024": [
            {"model_name": "Hypermotard 698 Mono", "category": "supermoto", "model_year": 2024,
             "variant": "hypermotard_698_mono"},
        ],
        "Hypermotard_950_Base-RVE-SP_2024": [
            {"model_name": "Hypermotard 950", "category": "supermoto", "model_year": 2024,
             "variant": "hypermotard_950"},
            {"model_name": "Hypermotard 950 RVE", "category": "supermoto", "model_year": 2024,
             "variant": "hypermotard_950_rve"},
            {"model_name": "Hypermotard 950 SP", "category": "supermoto", "model_year": 2024,
             "variant": "hypermotard_950_sp"},
        ],
        "Multistrada_V2_2022": [
            {"model_name": "Multistrada V2", "category": "adventure", "model_year": 2022,
             "variant": "multistrada_v2"},
            {"model_name": "Multistrada V2 S", "category": "adventure", "model_year": 2022,
             "variant": "multistrada_v2_s"},
        ],
        "Multistrada_V4_RS_2024": [
            {"model_name": "Multistrada V4 RS", "category": "adventure", "model_year": 2024,
             "variant": "multistrada_v4_rs"},
        ],
        "Panigale_V2_2024": [
            {"model_name": "Panigale V2", "category": "sport", "model_year": 2024,
             "variant": "panigale_v2"},
            {"model_name": "Panigale V2 Bayliss 1st Championship 20th Anniversary",
             "category": "sport", "model_year": 2024, "variant": "panigale_v2_bayliss"},
        ],
        "Streetfighter_V2_2023": [
            {"model_name": "Streetfighter V2", "category": "naked", "model_year": 2023,
             "variant": "streetfighter_v2"},
        ],
    }

    # Overrides that are explicitly stated in trim-comparison pages.
    VARIANT_OVERRIDES: dict[str, dict[str, Any]] = {
        "diavel_v4": {
            # pdfplumber can reverse this value/label pair because it sits in a distant column.
            "weights": {"dry": 211.0, "kerb": 236.0},
            "note": "Diavel V4 dimensions table: dry 211 kg, kerb 236 kg",
        },
        "hypermotard_950_sp": {
            "seat_height_mm": 890.0,
            "weights": {"dry": 176.0, "kerb": 198.0},
            "note": "SP comparison table: seat 890 mm, dry 176 kg, kerb 198 kg",
        },
        "multistrada_v2_s": {
            "weights": {"dry": 202.0, "kerb": 225.0},
            "note": "V2 S comparison table: dry 202 kg, kerb 225 kg",
        },
        "panigale_v2_bayliss": {
            # The brochure states that this trim is 3 kg lighter than the standard version.
            "weight_delta_kg": -3.0,
            "note": "Bayliss version is stated as 3 kg lighter than standard",
        },
    }

    WEIGHT_PRIORITY = {
        # Best for cross-model ride-ready comparisons.
        "ready_to_ride": ("kerb", "running_order", "wet", "wet_no_fuel", "dry"),
        # Useful when preserving an existing Ducati dataset built around dry figures.
        "dry": ("dry", "wet_no_fuel", "wet", "kerb", "running_order"),
    }

    def __init__(
        self,
        pdf_dir: str | Path | None = None,
        *,
        weight_policy: str = "ready_to_ride",
        source_market: str = "GLOBAL",
        spec_is_foreign: bool = True,
        include_variants: bool = True,
    ) -> None:
        self.pdf_dir = str(Path(pdf_dir) if pdf_dir else Path(self.pdf_dir))
        if weight_policy not in self.WEIGHT_PRIORITY:
            raise ValueError(
                f"weight_policy must be one of {sorted(self.WEIGHT_PRIORITY)}, got {weight_policy!r}"
            )
        self.weight_policy = weight_policy
        self.spec_source_market = source_market
        self.spec_is_foreign = spec_is_foreign
        self.include_variants = include_variants

    @staticmethod
    def _num(raw: str | None) -> float | None:
        """Parse Ducati's mixed English/European formatting.

        Examples:
        - 1,158 -> 1158 (thousands separator)
        - 1.103 -> 1103 (thousands separator)
        - 14,5 -> 14.5 (decimal comma)
        """
        if raw is None:
            return None
        s = str(raw).strip().replace(" ", "")
        if re.fullmatch(r"\d{1,3}([.,]\d{3})+", s):
            return float(re.sub(r"[.,]", "", s))
        try:
            return float(s.replace(",", "."))
        except ValueError:
            return None

    @staticmethod
    def _clean_text(text: str) -> str:
        text = text.replace("\u00a0", " ")
        text = text.replace("’", "'").replace("“", '"').replace("”", '"')
        text = re.sub(r"[ \t]+", " ", text)
        return text

    def locate_pages(self, pdf) -> list[int]:
        """Find the actual technical-data page, not merely the index page."""
        strong = []
        weak = []
        for i in range(len(pdf.pages) - 1, -1, -1):
            text = fold(pdf.pages[i].extract_text() or "")
            if "technical data" in text:
                weak.append(i)
            if (
                "displacement" in text
                and "seat height" in text
                and re.search(r"\b(?:dry|kerb|wet|weight in)\s+weight\b|\bweight in\b", text)
            ):
                strong.append(i)
        if strong:
            return [max(strong)]
        if weak:
            page = max(weak)
            return [min(page + 1, len(pdf.pages) - 1)]
        return list(range(len(pdf.pages)))

    @staticmethod
    def _engine_cylinders(text: str) -> float | None:
        m = re.search(r"\bEngine\b(.{0,500}?)\bDisplacement\b", text, re.I | re.S)
        engine = m.group(1) if m else text[:1500]
        f = fold(engine)
        if re.search(r"\bsingle[ -]?cylinder\b|\bsuperquadro mono\b", f):
            return 1.0
        if re.search(r"\bv4\b|\b4[ -]?cylinder\b", f):
            return 4.0
        if re.search(r"\bl[ -]?twin\b|\bv2\b|\btwin[ -]?cylinder\b", f):
            return 2.0
        return None

    def _extract_power_hp(self, text: str) -> float | None:
        for line in text.splitlines():
            if "@" not in line or not re.search(r"\b(?:maximum\s+)?power\b", line, re.I):
                continue
            hp = re.search(r"([\d.,]+)\s*hp\b", line, re.I)
            if hp:
                return self._num(hp.group(1))
            kw = re.search(r"([\d.,]+)\s*kW\b", line, re.I)
            if kw:
                value = self._num(kw.group(1))
                return round(value * 1.34102209, 1) if value is not None else None
        return None

    def _extract_torque_nm(self, text: str) -> float | None:
        for line in text.splitlines():
            if not re.search(r"\b(?:maximum\s+)?torque\b", line, re.I):
                continue
            nm = re.search(r"([\d.,]+)\s*Nm\b", line, re.I)
            if nm:
                return self._num(nm.group(1))
        return None

    def _extract_weights(self, text: str) -> dict[str, float]:
        flat = re.sub(r"\s+", " ", text)
        out: dict[str, float] = {}

        simple_patterns = {
            "dry": r"\bDry weight\s+([\d.,]+)\s*kg\b",
            "kerb": r"\bKerb weight\*?\s+([\d.,]+)\s*kg\b",
            "running_order": r"\bWeight in\s+([\d.,]+)\s*kg\b.{0,50}?running order|"
                             r"\bWeight in running order\s+([\d.,]+)\s*kg\b",
        }
        for kind, pattern in simple_patterns.items():
            m = re.search(pattern, flat, re.I)
            if not m:
                continue
            raw = next((g for g in m.groups() if g is not None), None)
            value = self._num(raw)
            if value is not None:
                out[kind] = value

        # Ducati often places "no fuel" in another visual column, so the extracted
        # text may become either "Wet weight 211 kg ... no fuel" or
        # "Wet weight no 151 kg ... fuel". Inspect a wider local context.
        for wet_match in re.finditer(r"\bWet weight\b", flat, re.I):
            context = flat[wet_match.start(): wet_match.start() + 180]
            value_match = re.search(
                r"\bWet weight(?:\s+no(?:\s+fuel)?)?\s+([\d.,]+)\s*kg\b",
                context,
                re.I,
            )
            if not value_match:
                continue
            value = self._num(value_match.group(1))
            if value is None:
                continue
            is_no_fuel = bool(
                re.search(r"\bno\s+fuel\b", context, re.I)
                or (re.search(r"\bWet weight\s+no\b", context, re.I)
                    and re.search(r"\bfuel\b", context, re.I))
            )
            out["wet_no_fuel" if is_no_fuel else "wet"] = value
            break

        return out

    def _extract_tank(self, text: str) -> float | None:
        flat = re.sub(r"\s+", " ", text)
        patterns = (
            r"\bFuel tank\s+([\d.,]+)\s*l\b",
            r"\bFuel tank.{0,160}?\bcapacity\s+([\d.,]+)\s*l\b",
        )
        for pattern in patterns:
            m = re.search(pattern, flat, re.I)
            if m:
                value = self._num(m.group(1))
                if value is not None and 5 <= value <= 35:
                    return value
        return None

    def parse_ducati_specs(self, text: str) -> tuple[dict[str, float], dict[str, float], list[str]]:
        text = self._clean_text(text)
        flat = re.sub(r"\s+", " ", text)
        specs: dict[str, float] = {}
        notes: list[str] = []

        m = re.search(r"\bDisplacement\s+([\d.,]+)\s*(?:cc|cm3|cm³)\b", flat, re.I)
        if m:
            value = self._num(m.group(1))
            if value is not None and 50 <= value <= 2600:
                specs["displacement_cc"] = value

        cylinders = self._engine_cylinders(text)
        if cylinders is not None:
            specs["cylinders"] = cylinders

        hp = self._extract_power_hp(text)
        if hp is not None and 5 <= hp <= 350:
            specs["horsepower_hp"] = hp

        torque = self._extract_torque_nm(text)
        if torque is not None and 5 <= torque <= 250:
            specs["torque_nm"] = torque

        m = re.search(r"\bSeat height\s+(?:Adjustable,?\s*)?([\d.,]+)\s*mm\b", flat, re.I)
        if m:
            value = self._num(m.group(1))
            if value is not None and 600 <= value <= 1000:
                specs["seat_height_mm"] = value
                # Preserve the range in notes when the brochure gives one.
                range_match = re.search(
                    r"\bSeat height\s+Adjustable,?\s*([\d.,]+)\s*mm\s*[-–]\s*([\d.,]+)\s*mm",
                    flat,
                    re.I,
                )
                if range_match:
                    notes.append(
                        f"adjustable seat range {range_match.group(1)}-{range_match.group(2)} mm; "
                        "stored minimum standard height"
                    )

        tank = self._extract_tank(text)
        if tank is not None:
            specs["tank_liter"] = tank

        weights = self._extract_weights(text)

        expected = {
            "displacement_cc", "cylinders", "horsepower_hp", "torque_nm",
            "seat_height_mm", "tank_liter",
        }
        for field in sorted(expected - specs.keys()):
            notes.append(f"{field}: not extracted -> null")
        if not weights:
            notes.append("weight_kg: no recognised Ducati weight label -> null")

        return specs, weights, notes

    def _choose_weight(self, weights: dict[str, float]) -> tuple[float | None, str]:
        for kind in self.WEIGHT_PRIORITY[self.weight_policy]:
            if kind in weights:
                return weights[kind], kind
        return None, "unknown"

    def _metas_for_path(self, path: str | Path) -> list[dict[str, Any]]:
        metas = self.identify_all(str(path))
        if self.include_variants:
            return metas
        return metas[:1]

    def scrape(self) -> list[dict[str, Any]]:
        output: list[dict[str, Any]] = []

        for path_str in self.discover():
            path = Path(path_str)
            try:
                with pdfplumber.open(path) as pdf:
                    kind = self.detect_type(pdf)
                    pages = self.locate_pages(pdf)
                    tech_text = "\n".join(pdf.pages[i].extract_text() or "" for i in pages)

                common_specs, common_weights, common_notes = self.parse_ducati_specs(tech_text)

                for meta in self._metas_for_path(path):
                    specs = deepcopy(common_specs)
                    weights = deepcopy(common_weights)
                    notes = list(common_notes)
                    variant = meta.get("variant")
                    override = self.VARIANT_OVERRIDES.get(variant, {})

                    for field in (
                        "displacement_cc", "cylinders", "horsepower_hp", "torque_nm",
                        "seat_height_mm", "tank_liter",
                    ):
                        if field in override:
                            specs[field] = float(override[field])

                    if "weights" in override:
                        weights.update({k: float(v) for k, v in override["weights"].items()})

                    weight, weight_type = self._choose_weight(weights)
                    if weight is not None and "weight_delta_kg" in override:
                        weight += float(override["weight_delta_kg"])
                    if weight is not None:
                        specs["weight_kg"] = weight
                        notes.append(
                            f"weight policy '{self.weight_policy}' selected {weight_type} weight"
                        )
                    else:
                        notes.append("weight policy could not select a value")

                    if override.get("note"):
                        notes.append(str(override["note"]))

                    if meta.get("unmapped"):
                        notes.insert(0, "UNMAPPED file: model name/category inferred from filename")

                    record = {key: None for key in CANONICAL_FIELDS}
                    record.update(
                        {
                            "brand": self.brand,
                            "model_name": meta.get("model_name"),
                            "model_year": meta.get("model_year"),
                            "category": meta.get("category", self.default_category),
                            "price_vnd": None,
                            "price_status": "not_in_pdf",
                            "weight_type": weight_type,
                            "source": "pdf",
                            "spec_source": f"pdf_{kind}",
                            "spec_source_market": meta.get("market", self.spec_source_market),
                            "spec_is_foreign": meta.get("foreign", self.spec_is_foreign),
                            "source_url": meta.get("source_url", str(path)),
                            "scraped_at": datetime.now().strftime("%Y-%m-%d"),
                            "pdf_notes": "; ".join(dict.fromkeys(notes)),
                        }
                    )
                    record.update(specs)
                    output.append(record)
            except Exception as exc:  # keep batch processing alive
                print(f"    [ducati] ERROR {path.name}: {exc}")

        return output


def write_csv(records: list[dict[str, Any]], output_path: str | Path) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=CANONICAL_FIELDS)
        writer.writeheader()
        writer.writerows(records)
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description="Scrape official Ducati brochure PDFs")
    parser.add_argument(
        "--pdf-dir",
        default="data/raw-pdf/ducati",
        help="Directory containing Ducati PDF brochures",
    )
    parser.add_argument(
        "--output",
        default="ducati_pdf_output.csv",
        help="CSV output path",
    )
    parser.add_argument(
        "--weight-policy",
        choices=sorted(DucatiPdfScraper.WEIGHT_PRIORITY),
        default="ready_to_ride",
        help="Choose ride-ready weights or preserve dry-weight oriented data",
    )
    parser.add_argument(
        "--source-market",
        default="GLOBAL",
        help="Stored source market, for example GLOBAL or VN",
    )
    parser.add_argument(
        "--local-market",
        action="store_true",
        help="Mark the PDF specifications as non-foreign",
    )
    parser.add_argument(
        "--base-models-only",
        action="store_true",
        help="Skip trims that share a brochure with the base model",
    )
    args = parser.parse_args()

    scraper = DucatiPdfScraper(
        args.pdf_dir,
        weight_policy=args.weight_policy,
        source_market=args.source_market,
        spec_is_foreign=not args.local_market,
        include_variants=not args.base_models_only,
    )
    records = scraper.scrape()
    output = write_csv(records, args.output)
    print(f"[ducati] wrote {len(records)} records -> {output}")


if __name__ == "__main__":
    main()