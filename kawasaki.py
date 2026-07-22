from scrapers.kawasaki_scraper import KawasakiScraper
from utils.exporter import append_history, latest_snapshot

scraper = KawasakiScraper()
data    = scraper.scrape()

print(f"\nTotal: {len(data)} models")
for d in data:
    print(f"  {d['model_name']:35s} | {str(d['price_vnd']):15s} | {d['category']:12s} | disp={d['displacement_cc']} | hp={d['horsepower_hp']}")

path = append_history(data, "kawasaki")
print(latest_snapshot(path))