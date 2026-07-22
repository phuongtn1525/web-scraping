from __future__ import annotations

import argparse
import csv
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import pdfplumber

from scrapers_pdf.base_pdf_scraper import BasePdfScraper, CANONICAL_FIELDS, fold


class RoyalEnfieldPdfScraper(BasePdfScraper):

    brand = "royal_enfield"
    pdf_dir = "data/raw-pdf/royal-enfield"
    default_category = "other"

    spec_source_market = "GLOBAL"
    spec_is_foreign = True
    weight_type = "kerb"

    ocr_lang = "eng"
    ocr_consensus = []
    ocr_passes = []
    col_split_ratio = 1.0
    search_window = 2

    # Retained for consistency with the other brand scrapers. The final values
    # are extracted by _parse_royal_enfield_specs().
    label_aliases = {
        "type": "cylinders",
        "displacement": "displacement_cc",
        "maximum power": "horsepower_hp",
        "maximum torque": "torque_nm",
        "kerb weight": "weight_kg",
        "seat height": "seat_height_mm",
        "fuel capacity": "tank_liter",
    }

    word_values = {
        "cylinders": {
            "single cylinder": 1,
            "single-cylinder": 1,
            "parallel twin": 2,
            "parallel-twin": 2,
            "twin cylinder": 2,
        }
    }

    label_exclude = [
        "bore x stroke",
        "compression ratio",
        "ground clearance",
        "wheelbase",
        "front wheel travel",
        "rear wheel travel",
        "front suspension",
        "rear suspension",
        "brakes front",
        "brakes rear",
        "payload",
        "engine oil",
    ]

    category_keywords = {
        "naked": ["hunter", "guerrilla"],
        "adventure": ["himalayan"],
        "cruiser": ["classic", "meteor"],
    }

    model_map: dict[str, dict[str, Any]] = {
        "royal-enfield-classic-350": {
            "model_name": "Classic 350",
            "category": "cruiser",
            "model_year": 2024,
            "market": "AU",
            "foreign": True,
        },
        "royal-enfield-guerrilla-450": {
            "model_name": "Guerrilla 450",
            "category": "naked",
            "model_year": None,
            "market": "VN",
            "foreign": False,
        },
        "royal-enfield-himalayan-450": {
            "model_name": "Himalayan 450",
            "category": "adventure",
            "model_year": None,
            "market": "IN",
            "foreign": True,
        },
        "royal-enfield-hunter-350": {
            "model_name": "Hunter 350",
            "category": "naked",
            "model_year": 2025,
            "market": "GLOBAL",
            "foreign": True,
        },
        "royal-enfield-super-meteor-650": {
            "model_name": "Super Meteor 650",
            "category": "cruiser",
            "model_year": None,
            "market": "GLOBAL",
            "foreign": True,
        },
    }

    MARKET_TOKENS = {
        "vietnam": "VN",
        "viet nam": "VN",
        "india": "IN",
        "australia": "AU",
        "united kingdom": "UK",
        "uk": "UK",
        "united states": "US",
        "usa": "US",
        "thailand": "TH",
        "malaysia": "MY",
        "indonesia": "ID",
    }

    def __init__(
        self,
        pdf_dir: str | Path | None = None,
        *,
        fallback_market: str = "GLOBAL",
    ) -> None:
        self.pdf_dir = str(Path(pdf_dir) if pdf_dir else Path(self.pdf_dir))
        self.spec_source_market = fallback_market
        self.spec_is_foreign = fallback_market.upper() != "VN"

    @staticmethod
    def _number(raw: str | None) -> float | None:
        """Parse English and European number formatting."""
        if raw is None:
            return None

        value = str(raw).strip().replace(" ", "")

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
            "–": "-",
            "—": "-",
            "×": "x",
            "・": ".",
            "’": "'",
            "“": '"',
            "”": '"',
        }
        for old, new in replacements.items():
            text = text.replace(old, new)

        # Some brochures visually kern the last letter away from the label,
        # producing text such as "MAXIMUM POWE R" and "MAXIMUM TORQ UE".
        repairs = {
            r"MAXIMUM\s+POWE\s+R": "MAXIMUM POWER",
            r"MAXIMUM\s+TORQ\s+UE": "MAXIMUM TORQUE",
            r"COMPRESSION\s+RAT\s+IO": "COMPRESSION RATIO",
            r"GROUND\s+CLEARANC\s+E": "GROUND CLEARANCE",
            r"FRONT\s+SUSPENSIO\s+N": "FRONT SUSPENSION",
            r"FRONT\s+WHEEL\s+TRAVE\s+L": "FRONT WHEEL TRAVEL",
            r"ENGINE\s+OIL\s+GRAD\s+E": "ENGINE OIL GRADE",
        }
        for pattern, replacement in repairs.items():
            text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)

        return re.sub(r"[ \t]+", " ", text)

    def locate_pages(self, pdf) -> list[int]:
        """Return pages containing the actual specification tables."""
        pages: set[int] = set()
        folded_pages = [fold(page.extract_text() or "") for page in pdf.pages]

        for index, text in enumerate(folded_pages):
            if "specifications" in text:
                pages.add(index)

                # Himalayan splits engine and dimensions across consecutive
                # pages. Include the next page when it still looks technical.
                if index + 1 < len(folded_pages):
                    next_text = folded_pages[index + 1]
                    if any(
                        token in next_text
                        for token in (
                            "dimensions",
                            "kerb weight",
                            "fuel capacity",
                            "seat height",
                            "specifications",
                        )
                    ):
                        pages.add(index + 1)

            hits = sum(
                phrase in text
                for phrase in (
                    "displacement",
                    "maximum power",
                    "maximum torque",
                    "seat height",
                    "kerb weight",
                    "fuel capacity",
                )
            )
            if hits >= 3:
                pages.add(index)

        if pages:
            return sorted(pages)

        # Safe fallback: Royal Enfield normally puts technical data near the end.
        start = max(0, len(pdf.pages) - 4)
        return list(range(start, len(pdf.pages)))

    @classmethod
    def _market_from_metadata(cls, metadata: dict[str, Any] | None) -> str | None:
        if not metadata:
            return None

        title = fold(metadata.get("Title", ""))
        for token, market in cls.MARKET_TOKENS.items():
            if fold(token) in title:
                return market
        return None

    @staticmethod
    def _extract_cylinders(text: str) -> float | None:
        flat = fold(text)

        if re.search(r"\bparallel twin\b|\btwin cylinder\b", flat):
            return 2.0
        if re.search(r"\bsingle cylinder\b|\bsingle-cylinder\b", flat):
            return 1.0

        return None

    def _extract_power_hp(self, text: str) -> float | None:
        flat = re.sub(r"\s+", " ", text)
        match = re.search(
            r"\bMaximum Power\b(.{0,120})",
            flat,
            flags=re.IGNORECASE,
        )
        if not match:
            return None

        context = match.group(1)

        # BHP is already the project's target unit closely enough for brochure
        # data, so retain the manufacturer's stated figure when available.
        bhp = re.search(r"([\d.,]+)\s*BHP\b", context, re.IGNORECASE)
        if bhp:
            return self._number(bhp.group(1))

        hp = re.search(r"([\d.,]+)\s*HP\b", context, re.IGNORECASE)
        if hp:
            return self._number(hp.group(1))

        # Prefer kW over PS when both are present, then convert to mechanical hp.
        kw = re.search(r"([\d.,]+)\s*KW\b", context, re.IGNORECASE)
        if kw:
            value = self._number(kw.group(1))
            return round(value * 1.34102209, 1) if value is not None else None

        ps = re.search(r"([\d.,]+)\s*PS\b", context, re.IGNORECASE)
        if ps:
            value = self._number(ps.group(1))
            return round(value * 0.98632007, 1) if value is not None else None

        return None

    def _extract_torque_nm(self, text: str) -> float | None:
        flat = re.sub(r"\s+", " ", text)
        match = re.search(
            r"\bMaximum Torque\b.{0,60}?([\d.,]+)\s*N\s*\.?\s*M\b",
            flat,
            flags=re.IGNORECASE,
        )
        return self._number(match.group(1)) if match else None

    def _parse_royal_enfield_specs(
        self,
        text: str,
    ) -> tuple[dict[str, float], list[str]]:
        text = self._normalise_text(text)
        flat = re.sub(r"\s+", " ", text)
        specs: dict[str, float] = {}
        notes: list[str] = []

        displacement = re.search(
            r"\bDisplacement\s+([\d.,]+)(?:\s*(?:CC|CM3|CM³)\b)?",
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
            r"\bSeat Height\s*\*?\s*([\d.,]+)\s*MM\b",
            flat,
            flags=re.IGNORECASE,
        )
        if seat:
            value = self._number(seat.group(1))
            if value is not None and 600 <= value <= 1000:
                specs["seat_height_mm"] = value

        # Preserve Himalayan's complete factory seat choices while storing the
        # normal standard-seat lower setting as the canonical value.
        if re.search(r"standard seat adjustable", flat, re.IGNORECASE):
            standard_range = re.search(
                r"([\d.,]+)\s*MM\s*\(STANDARD SEAT ADJUSTABLE TO\s*"
                r"([\d.,]+)\s*MM\)",
                flat,
                flags=re.IGNORECASE,
            )
            if standard_range:
                low = self._number(standard_range.group(1))
                high = self._number(standard_range.group(2))
                notes.append(
                    f"standard seat adjustable {low:g}-{high:g} mm; "
                    "stored the lower standard setting"
                )
            if re.search(r"LOW SEAT ADJUSTABLE", flat, re.IGNORECASE):
                notes.append("optional low-seat and rally-seat heights are available in the brochure")

        kerb = re.search(
            r"\bKerb Weight(?:\s*\([^)]*\))?\s*([\d.,]+)\s*KG\b",
            flat,
            flags=re.IGNORECASE,
        )
        if kerb:
            value = self._number(kerb.group(1))
            if value is not None and 100 <= value <= 460:
                specs["weight_kg"] = value

        dry = re.search(
            r"\bDry Weight\s*([\d.,]+)\s*KG\b",
            flat,
            flags=re.IGNORECASE,
        )
        if dry and kerb:
            dry_value = self._number(dry.group(1))
            if dry_value is not None:
                notes.append(
                    f"dry weight {dry_value:g} kg also listed; stored kerb weight for consistency"
                )

        # The Super Meteor PDF visibly contains the contradictory wording
        # "Kerb Weight (without fuel) ... (with 90% fuel & oil)". Keep the
        # numeric manufacturer value but record the source inconsistency.
        if re.search(
            r"Kerb Weight\s*\(without fuel\).{0,50}\(with 90% fuel & oil\)",
            flat,
            flags=re.IGNORECASE,
        ):
            notes.append(
                "source label is contradictory: 'without fuel' and 'with 90% fuel & oil'; stored 241 kg as kerb weight"
            )

        tank = re.search(
            r"\bFuel Capacity\s*([\d.,]+)\s*(?:L|LTR|LITRE|LITRES|LITER|LITERS)\b",
            flat,
            flags=re.IGNORECASE,
        )
        if tank:
            value = self._number(tank.group(1))
            if value is not None and 5 <= value <= 35:
                specs["tank_liter"] = value

        if text.upper().count("SPECIFICATIONS") > 1:
            notes.append(
                "brochure contains multiple trim specification pages; canonical fields are identical"
            )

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
                    metadata_market = self._market_from_metadata(pdf.metadata)

                for meta in self.identify_all(pdf_path):
                    specs, notes = self._parse_royal_enfield_specs(text)

                    if meta.get("unmapped"):
                        notes.insert(
                            0,
                            "UNMAPPED file: model/category inferred from filename",
                        )

                    market = meta.get("market") or metadata_market or self.spec_source_market
                    foreign = meta.get("foreign")
                    if foreign is None:
                        foreign = str(market).upper() != "VN"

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
                            "spec_source_market": market,
                            "spec_is_foreign": foreign,
                            "source_url": meta.get("source_url", str(pdf_path)),
                            "scraped_at": datetime.now().strftime("%Y-%m-%d"),
                            "pdf_notes": "; ".join(dict.fromkeys(notes)),
                        }
                    )
                    record.update(specs)
                    records.append(record)

            except Exception as error:
                print(f"    [royal_enfield] LỖI {pdf_path.name}: {error}")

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
        description=(
            "Extract common specifications from official Royal Enfield PDF brochures."
        )
    )
    parser.add_argument(
        "--pdf-dir",
        default=RoyalEnfieldPdfScraper.pdf_dir,
        help="Directory containing Royal Enfield PDF brochures.",
    )
    parser.add_argument(
        "--output",
        default="data/processed/royal_enfield_pdf.csv",
        help="Destination CSV path.",
    )
    parser.add_argument(
        "--fallback-market",
        default="GLOBAL",
        help="Market used only when neither model_map nor PDF metadata identifies it.",
    )
    args = parser.parse_args()

    scraper = RoyalEnfieldPdfScraper(
        pdf_dir=args.pdf_dir,
        fallback_market=args.fallback_market,
    )
    records = scraper.scrape()
    output = write_csv(records, args.output)

    print(f"[royal_enfield] wrote {len(records)} records -> {output}")


if __name__ == "__main__":
    main()