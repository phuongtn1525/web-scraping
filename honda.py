from scrapers.honda_scraper import HondaScraper
from utils.exporter import save_to_csv

scraper = HondaScraper()
data    = scraper.scrape()

print(f"\nTotal: {len(data)} models")
if data:
    for d in data:
        print(f"  {d['model_name']:30s} | {d['price_vnd']} | {d['category']}")
    save_to_csv(data, "honda.csv")