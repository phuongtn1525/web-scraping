from scrapers.honda_scraper        import HondaScraper
from scrapers.yamaha_scraper       import YamahaScraper
from scrapers.kawasaki_scraper     import KawasakiScraper
from scrapers.triumph_scraper      import TriumphScraper
from scrapers.ducati_scraper       import DucatiScraper
from scrapers.aprilia_scraper      import ApriliaScraper
from scrapers.harley_scraper       import HarleyScraper
from scrapers.royal_enfield_scraper import RoyalEnfieldScraper
from scrapers.cfmoto_scraper       import CFMotoScraper
from scrapers.moto_guzzi_scraper   import MotoGuzziScraper

ALL_SCRAPERS = [
    HondaScraper,
    YamahaScraper,
    KawasakiScraper,
    TriumphScraper,
    DucatiScraper,
    ApriliaScraper,
    HarleyScraper,
    RoyalEnfieldScraper,
    CFMotoScraper,
    MotoGuzziScraper,
]