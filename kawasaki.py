from scrapers.kawasaki_scraper import KawasakiScraper
from utils.exporter import save_to_csv

scraper = KawasakiScraper()
data    = scraper.scrape()

print(f"\nTotal: {len(data)} models")
for d in data:
    print(f"  {d['model_name']:35s} | {str(d['price_vnd']):15s} | {d['category']:12s} | disp={d['displacement_cc']} | hp={d['horsepower_hp']} | tank={d['tank_liter']}")

save_to_csv(data, "kawasaki.csv")