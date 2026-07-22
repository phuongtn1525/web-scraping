from scrapers.ducati_scraper import DucatiScraper
from utils.exporter import append_history, latest_snapshot

scraper = DucatiScraper()
data    = scraper.scrape()

print(f"\nTotal: {len(data)} models")
for d in data:
    print(f"  {d['model_name']:35s} | {str(d['price_vnd']):15s} | {d['category']:12s} | disp={d['displacement_cc']} | hp={d['horsepower_hp']}")

path = append_history(data, "ducati")
print(latest_snapshot(path))