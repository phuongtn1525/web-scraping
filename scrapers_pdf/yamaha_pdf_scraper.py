from __future__ import annotations

import argparse
import csv
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import pdfplumber

from scrapers_pdf.base_pdf_scraper import BasePdfScraper, CANONICAL_FIELDS, fold


class YamahaPdfScraper(BasePdfScraper):
    

    brand = "yamaha"
    pdf_dir = "data/raw-pdf/yamaha"
    default_category = "other"

    # The uploaded brochures use British English and are international fallback
    # sources rather than Vietnam-market specification sheets.
    spec_source_market = "UK"
    spec_is_foreign = True
    weight_type = "wet"

    ocr_lang = "eng"
    ocr_consensus = []
    ocr_passes = []
    col_split_ratio = 1.0
    search_window = 2

    # Kept for compatibility and readability. The final values are extracted by
    # _parse_yamaha_specs(), which handles Yamaha's line-order quirks explicitly.
    label_aliases = {
        "engine type": "cylinders",
        "displacement": "displacement_cc",
        "maximum power": "horsepower_hp",
        "maximum torque": "torque_nm",
        "wet weight": "weight_kg",
        "seat height": "seat_height_mm",
        "fuel tank capacity": "tank_liter",
    }

    word_values = {
        "cylinders": {
            "single cylinder": 1,
            "one cylinder": 1,
            "2 cylinder": 2,
            "two cylinder": 2,
            "in line twin": 2,
            "3 cylinder": 3,
            "three cylinder": 3,
            "in line three cylinder": 3,
            "4 cylinder": 4,
            "four cylinder": 4,
        }
    }

    label_exclude = [
        "fuel consumption",      # L/100 km is not tank capacity
        "oil tank capacity",     # engine oil, not fuel
        "overall height",        # mm, but not seat height
        "minimum ground clearance",
        "wheel base",
        "front travel",
        "rear travel",
        "front brake",
        "rear brake",
        "front suspension",
        "rear suspension",
        "bore x stroke",
        "compression ratio",
        "limited power version", # do not save the A2-restricted value as max power
    ]

    category_keywords = {
        "naked": ["mt07", "mt09", "mt320", "xs900", "xsr900"],
        "touring": ["mt09atr", "tracer"],
        "sport": ["yzf", "r9", "r3"],
    }

    # Match more-specific file stems before broader ones.
    model_map: dict[str, dict[str, Any]] = {
        "MT09ATRDX_en-GB": {
            "model_name": "TRACER 9 GT",
            "category": "touring",
            "model_year": None,
            "variant": "manual",
            "supports_yamt": True,
        },
        "MT09ATR_en-GB": {
            "model_name": "TRACER 9",
            "category": "touring",
            "model_year": None,
            "variant": "manual",
            "supports_yamt": True,
        },
        "MT09DX_en-GB": {
            "model_name": "MT-09 SP",
            "category": "naked",
            "model_year": None,
            "variant": "standard",
        },
        "MT09A_en-GB": {
            "model_name": "MT-09",
            "category": "naked",
            "model_year": None,
            "variant": "manual",
            "supports_yamt": True,
        },
        "MT07A_en-GB": {
            "model_name": "MT-07",
            "category": "naked",
            "model_year": None,
            "variant": "manual",
            "supports_yamt": True,
        },
        "MT320_en-GB": {
            "model_name": "MT-03",
            "category": "naked",
            "model_year": None,
            "variant": "standard",
        },
        "XS900_en-GB": {
            "model_name": "XSR900",
            "category": "naked",
            "model_year": None,
            "variant": "standard",
        },
        "YZF900R9_en-GB": {
            "model_name": "R9",
            "category": "sport",
            "model_year": None,
            "variant": "standard",
        },
        "YZFR320_en-GB": {
            "model_name": "R3",
            "category": "sport",
            "model_year": 2026,
            "variant": "standard",
        },
    }

    def __init__(
        self,
        pdf_dir: str | Path | None = None,
        *,
        source_market: str = "UK",
        spec_is_foreign: bool = True,
        include_yamt_variants: bool = False,
    ) -> None:
        self.pdf_dir = str(Path(pdf_dir) if pdf_dir else Path(self.pdf_dir))
        self.spec_source_market = source_market
        self.spec_is_foreign = spec_is_foreign
        self.include_yamt_variants = include_yamt_variants

    @staticmethod
    def _number(raw: str | None) -> float | None:
        """Parse both English and European number formatting.

        Examples:
        - 10,000 -> 10000
        - 10.000 -> 10000
        - 11,5   -> 11.5
        - 87.5   -> 87.5
        """
        if raw is None:
            return None

        value = str(raw).strip().replace(" ", "")

        # A single group of exactly three trailing digits is normally a
        # thousands separator in Yamaha dimensions/rpm values.
        if re.fullmatch(r"\d{1,3}([.,]\d{3})+", value):
            return float(re.sub(r"[.,]", "", value))

        try:
            return float(value.replace(",", "."))
        except ValueError:
            return None

    @staticmethod
    def _normalise_text(text: str) -> str:
        replacements = {
            "\u00a0": " ",
            "・": "·",
            "×": "x",
            "–": "-",
            "—": "-",
            "º": "°",
        }
        for old, new in replacements.items():
            text = text.replace(old, new)
        return re.sub(r"[ \t]+", " ", text)

    def locate_pages(self, pdf) -> list[int]:
        """Locate Yamaha's specification page near the end of each brochure."""
        strong: list[int] = []

        for index in range(len(pdf.pages) - 1, -1, -1):
            text = fold(pdf.pages[index].extract_text() or "")
            hits = sum(
                phrase in text
                for phrase in (
                    "engine type",
                    "displacement",
                    "maximum power",
                    "maximum torque",
                    "seat height",
                    "wet weight",
                    "fuel tank capacity",
                )
            )
            if hits >= 5:
                strong.append(index)

        if strong:
            return [max(strong)]

        # These brochures normally place the specification table on the
        # penultimate or antepenultimate page. Keep a safe fallback rather than
        # scanning marketing copy and collecting every random millimetre value.
        if len(pdf.pages) >= 3:
            return [len(pdf.pages) - 3]
        return list(range(len(pdf.pages)))

    def identify_all(self, pdf_path) -> list[dict[str, Any]]:
        """Return the base record and, optionally, a separate Y-AMT variant."""
        base_meta = dict(self.identify(pdf_path))
        records = [base_meta]

        if self.include_yamt_variants and base_meta.get("supports_yamt"):
            yamt_meta = dict(base_meta)
            yamt_meta["model_name"] = f'{base_meta["model_name"]} Y-AMT'
            yamt_meta["variant"] = "yamt"
            records.append(yamt_meta)

        return records

    @staticmethod
    def _extract_cylinders(text: str) -> float | None:
        match = re.search(
            r"\bEngine\b(.{0,500}?)\bDisplacement\b",
            text,
            flags=re.IGNORECASE | re.DOTALL,
        )
        engine_text = match.group(1) if match else text[:1200]
        folded = fold(engine_text)

        patterns = (
            (1.0, r"\b1[ -]?cylinder\b|\bone[ -]?cylinder\b|\bsingle[ -]?cylinder\b"),
            (2.0, r"\b2[ -]?cylinder\b|\btwo[ -]?cylinder\b|\bin[ -]?line twin\b"),
            # Handles the extracted sequence: "In-Line Three- Engine type Cylinder".
            (3.0, r"\b3[ -]?cylinder\b|\bthree\b.{0,45}\bcylinder\b|\bcp3\b"),
            (4.0, r"\b4[ -]?cylinder\b|\bfour[ -]?cylinder\b"),
        )

        for value, pattern in patterns:
            if re.search(pattern, folded, re.IGNORECASE | re.DOTALL):
                return value
        return None

    def _extract_power_hp(self, text: str) -> float | None:
        flat = re.sub(r"\s+", " ", text)
        match = re.search(
            r"\bMaximum power\b(.{0,100})",
            flat,
            flags=re.IGNORECASE,
        )
        if not match:
            return None

        context = match.group(1)

        # Use kW as the canonical source and convert to mechanical horsepower.
        # This avoids treating Yamaha's PS figure as if it were SAE hp.
        kw_match = re.search(r"([\d.,]+)\s*kW\b", context, re.IGNORECASE)
        if kw_match:
            kw = self._number(kw_match.group(1))
            return round(kw * 1.34102209, 1) if kw is not None else None

        ps_match = re.search(r"([\d.,]+)\s*PS\b", context, re.IGNORECASE)
        if ps_match:
            ps = self._number(ps_match.group(1))
            return round(ps * 0.98632007, 1) if ps is not None else None

        hp_match = re.search(r"([\d.,]+)\s*hp\b", context, re.IGNORECASE)
        return self._number(hp_match.group(1)) if hp_match else None

    def _extract_torque_nm(self, text: str) -> float | None:
        # Preserve lines because some Yamaha PDFs place the value before the label.
        for line in text.splitlines():
            if not re.search(r"\bMaximum torque\b", line, re.IGNORECASE):
                continue

            match = re.search(
                r"([\d.,]+)\s*N\s*[·.]?\s*m\b",
                line,
                flags=re.IGNORECASE,
            )
            if match:
                return self._number(match.group(1))

        flat = re.sub(r"\s+", " ", text)
        match = re.search(
            r"\bMaximum torque\b.{0,80}?([\d.,]+)\s*N\s*[·.]?\s*m\b"
            r"|([\d.,]+)\s*N\s*[·.]?\s*m\b.{0,80}?\bMaximum torque\b",
            flat,
            flags=re.IGNORECASE,
        )
        if not match:
            return None

        raw = next((group for group in match.groups() if group is not None), None)
        return self._number(raw)

    def _extract_wet_weights(self, text: str) -> dict[str, float]:
        flat = re.sub(r"\s+", " ", text)
        match = re.search(
            r"\bWet weight\s*\(including full oil and fuel tank\)\s*(.{0,180})",
            flat,
            flags=re.IGNORECASE,
        )
        if not match:
            return {}

        context = match.group(1)
        weights: dict[str, float] = {}

        manual = re.search(
            r"(?:Standard\s+6-speed\s+manual|manual)\s*:\s*([\d.,]+)\s*kg\b",
            context,
            flags=re.IGNORECASE,
        )
        yamt = re.search(
            r"Y-AMT\s*:\s*([\d.,]+)\s*kg\b",
            context,
            flags=re.IGNORECASE,
        )

        if manual:
            value = self._number(manual.group(1))
            if value is not None:
                weights["manual"] = value

        if yamt:
            value = self._number(yamt.group(1))
            if value is not None:
                weights["yamt"] = value

        if not weights:
            single = re.search(r"([\d.,]+)\s*kg\b", context, re.IGNORECASE)
            if single:
                value = self._number(single.group(1))
                if value is not None:
                    weights["standard"] = value

        return weights

    def _parse_yamaha_specs(
        self,
        text: str,
        *,
        variant: str,
    ) -> tuple[dict[str, float], list[str]]:
        text = self._normalise_text(text)
        flat = re.sub(r"\s+", " ", text)
        specs: dict[str, float] = {}
        notes: list[str] = []

        displacement = re.search(
            r"\bDisplacement\s+([\d.,]+)\s*cc\b",
            flat,
            flags=re.IGNORECASE,
        )
        if displacement:
            value = self._number(displacement.group(1))
            if value is not None and 50 <= value <= 2600:
                specs["displacement_cc"] = value

        cylinders = self._extract_cylinders(text)
        if cylinders is not None:
            specs["cylinders"] = cylinders

        horsepower = self._extract_power_hp(text)
        if horsepower is not None and 5 <= horsepower <= 350:
            specs["horsepower_hp"] = horsepower

        torque = self._extract_torque_nm(text)
        if torque is not None and 5 <= torque <= 250:
            specs["torque_nm"] = torque

        seat = re.search(
            r"\bSeat height\s+([\d.,]+)\s*mm"
            r"(?:\s*-\s*([\d.,]+)\s*mm)?",
            flat,
            flags=re.IGNORECASE,
        )
        if seat:
            low = self._number(seat.group(1))
            high = self._number(seat.group(2)) if seat.group(2) else None
            if low is not None and 600 <= low <= 1000:
                specs["seat_height_mm"] = low
            if high is not None:
                notes.append(
                    f"adjustable seat range {low:g}-{high:g} mm; stored the lower standard setting"
                )

        tank = re.search(
            r"\bFuel tank capacity\s+([\d.,]+)\s*L\b",
            flat,
            flags=re.IGNORECASE,
        )
        if tank:
            value = self._number(tank.group(1))
            if value is not None and 5 <= value <= 35:
                specs["tank_liter"] = value

        weights = self._extract_wet_weights(text)
        selected_weight: float | None = None

        if variant == "yamt":
            selected_weight = weights.get("yamt")
            if selected_weight is not None:
                notes.append("selected Y-AMT wet weight from shared brochure")
        elif variant == "manual":
            selected_weight = weights.get("manual") or weights.get("standard")
            if "manual" in weights:
                notes.append("selected standard 6-speed manual wet weight from shared brochure")
        else:
            selected_weight = (
                weights.get("standard")
                or weights.get("manual")
                or weights.get("yamt")
            )

        if selected_weight is not None and 100 <= selected_weight <= 460:
            specs["weight_kg"] = selected_weight

        expected = {
            "displacement_cc",
            "cylinders",
            "horsepower_hp",
            "torque_nm",
            "weight_kg",
            "seat_height_mm",
            "tank_liter",
        }
        for field in sorted(expected - specs.keys()):
            notes.append(f"{field}: not extracted -> null")

        return specs, notes

    def scrape(self) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []

        for path in self.discover():
            pdf_path = Path(path)

            try:
                with pdfplumber.open(pdf_path) as pdf:
                    kind = self.detect_type(pdf)
                    pages = self.locate_pages(pdf)
                    text = "\n".join(
                        pdf.pages[index].extract_text() or ""
                        for index in pages
                    )

                for meta in self.identify_all(pdf_path):
                    specs, notes = self._parse_yamaha_specs(
                        text,
                        variant=meta.get("variant", "standard"),
                    )

                    if meta.get("unmapped"):
                        notes.insert(
                            0,
                            "UNMAPPED file: model/category inferred from filename",
                        )

                    record = {field: None for field in CANONICAL_FIELDS}
                    record.update(
                        {
                            "brand": self.brand,
                            "model_name": meta.get("model_name"),
                            "model_year": meta.get("model_year"),
                            "category": meta.get("category", self.default_category),
                            "price_vnd": None,
                            "price_status": None,
                            "weight_type": self.weight_type,
                            "source": "pdf",
                            "spec_source": f"pdf_{kind}",
                            "spec_source_market": meta.get(
                                "market",
                                self.spec_source_market,
                            ),
                            "spec_is_foreign": meta.get(
                                "foreign",
                                self.spec_is_foreign,
                            ),
                            "source_url": meta.get("source_url", str(pdf_path)),
                            "scraped_at": datetime.now().strftime("%Y-%m-%d"),
                            "pdf_notes": "; ".join(dict.fromkeys(notes)),
                        }
                    )
                    record.update(specs)
                    records.append(record)

            except Exception as error:
                print(f"    [yamaha] LỖI {pdf_path.name}: {error}")

        return records


def write_csv(records: list[dict[str, Any]], output_path: str | Path) -> Path:
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)

    with output.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=CANONICAL_FIELDS)
        writer.writeheader()
        writer.writerows(records)

    return output


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extract common specifications from official Yamaha PDF brochures."
    )
    parser.add_argument(
        "--pdf-dir",
        default=YamahaPdfScraper.pdf_dir,
        help="Directory containing Yamaha PDF brochures.",
    )
    parser.add_argument(
        "--output",
        default="data/processed/yamaha_pdf.csv",
        help="Destination CSV path.",
    )
    parser.add_argument(
        "--include-yamt-variants",
        action="store_true",
        help="Create separate Y-AMT rows when a brochure provides both manual and Y-AMT weights.",
    )
    parser.add_argument(
        "--source-market",
        default="UK",
        help="Value stored in spec_source_market.",
    )
    parser.add_argument(
        "--vn-source",
        action="store_true",
        help="Mark the PDFs as Vietnam-market sources instead of foreign fallback sources.",
    )
    args = parser.parse_args()

    scraper = YamahaPdfScraper(
        pdf_dir=args.pdf_dir,
        source_market=args.source_market,
        spec_is_foreign=not args.vn_source,
        include_yamt_variants=args.include_yamt_variants,
    )
    records = scraper.scrape()
    output = write_csv(records, args.output)

    print(f"[yamaha] wrote {len(records)} records -> {output}")


if __name__ == "__main__":
    main()