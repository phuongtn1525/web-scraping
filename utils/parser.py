import re
from typing import Optional
from bs4 import BeautifulSoup


def make_soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "lxml")


def safe_text(soup, selector: str) -> str:
  
    el = soup.select_one(selector)
    return el.get_text(strip=True) if el else ""


def safe_attr(soup, selector: str, attr: str) -> str:
    
    el = soup.select_one(selector)
    return el.get(attr, "").strip() if el else ""


def safe_text_list(soup, selector: str) -> list[str]:
   
    return [el.get_text(strip=True) for el in soup.select(selector) if el.get_text(strip=True)]


def clean_text(raw: str) -> str:
   
    return re.sub(r"\s+", " ", raw).strip()


def clean_price(raw: str) -> Optional[float]:

    if not raw:
        return None
    cleaned = re.sub(r"[^\d.]", "", raw.replace(",", "").replace(".", ""))
    try:
        return float(cleaned) if cleaned else None
    except ValueError:
        return None


def parse_spec_table(soup) -> dict:

    specs = {}

    for row in soup.select("table tr"):
        cells = row.select("td, th")
        if len(cells) >= 2:
            label = clean_text(cells[0].get_text())
            value = clean_text(cells[1].get_text())
            if label:
                specs[label] = value

    for dt in soup.select("dl dt"):
        dd = dt.find_next_sibling("dd")
        if dd:
            label = clean_text(dt.get_text())
            value = clean_text(dd.get_text())
            if label:
                specs[label] = value

    for label_el in soup.select(".spec-label, .spec-name, .spec-title"):
        value_el = label_el.find_next_sibling()
        if value_el:
            label = clean_text(label_el.get_text())
            value = clean_text(value_el.get_text())
            if label:
                specs[label] = value

    return specs


def extract_spec_value(specs: dict, keywords: list[str]) -> Optional[str]:

    for label, value in specs.items():
        label_lower = label.lower()
        if any(kw.lower() in label_lower for kw in keywords):
            return value
    return None


def extract_numbers(text: str) -> Optional[float]:

    if not text:
        return None

    cleaned = text.strip()

    cleaned = re.sub(r'(\d)\.(\d{3})(?!\d)', r'\1\2', cleaned)

    cleaned = cleaned.replace(',', '.')

    match = re.search(r'\d+(?:\.\d+)?', cleaned)
    if match:
        try:
            return float(match.group())
        except ValueError:
            return None
    return None