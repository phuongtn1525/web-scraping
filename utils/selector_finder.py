import requests
from bs4 import BeautifulSoup
from config.settings import HEADERS, BRAND_URLS


def inspect_site(brand: str, search_tags: list[str] = None):
    url = BRAND_URLS.get(brand)
    if not url:
        print(f"Brand '{brand}' not found in settings.")
        return

    print(f"\n{'='*60}")
    print(f"Brand : {brand.upper()}")
    print(f"URL   : {url}")
    print(f"{'='*60}")

    resp = requests.get(url, headers=HEADERS, timeout=15)
    resp.encoding = "utf-8"
    soup = BeautifulSoup(resp.text, "lxml")

    search_tags = search_tags or ["h1", "h2", "h3", "h4", "a", "p"]
    keywords    = ["bike", "xe", "model", "price", "gia", "triệu", "vnd", "cc", "hp"]

    print("\n[!] Elements có thể chứa tên xe / giá:")
    found = 0
    for tag in search_tags:
        for el in soup.find_all(tag):
            text = el.get_text(strip=True).lower()
            if any(kw in text for kw in keywords) and len(text) > 3:
                print(f"  <{tag} class='{el.get('class', '')}'>  →  {el.get_text(strip=True)[:80]}")
                found += 1
            if found >= 20:
                break
        if found >= 20:
            break

    print("\n[!] Top CSS classes xuất hiện nhiều nhất:")
    from collections import Counter
    classes = []
    for el in soup.find_all(True):
        classes.extend(el.get("class", []))
    for cls, count in Counter(classes).most_common(20):
        print(f"  .{cls:40s}  ({count} lần)")


if __name__ == "__main__":
    brand = input("Nhập brand để inspect (honda/yamaha/kawasaki/...): ").strip()
    inspect_site(brand)
    
    save = input("\nLưu full HTML ra file? (y/n): ").strip().lower()
    if save == "y":
        import os
        url  = BRAND_URLS[brand]
        resp = requests.get(url, headers=HEADERS, timeout=15)
        os.makedirs("logs", exist_ok=True)
        path = f"logs/{brand}_raw.html"
        with open(path, "w", encoding="utf-8") as f:
            f.write(resp.text)
        print(f"Saved → {path}")
        print("Mở file này trong browser hoặc VS Code để xem full HTML")