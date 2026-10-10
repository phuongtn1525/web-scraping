from scrapers.honda_scraper        import HondaScraper
from scrapers.yamaha_scraper       import YamahaScraper
from scrapers.kawasaki_scraper     import KawasakiScraper
from scrapers.triumph_scraper      import TriumphScraper
from scrapers.ducati_scraper       import DucatiScraper
from scrapers.aprilia_scraper      import ApriliaScraper
from scrapers.harley_scraper       import HarleyScraper
from scrapers.royalenfield_scraper import RoyalEnfieldScraper
from scrapers.cfmoto_scraper       import CFMotoScraper
from scrapers.motoguzzi_scraper    import MotoGuzziScraper
from scrapers.bmw_scraper          import BMWScraper
from scrapers.voge_scraper         import VOGEScraper
# from scrapers.hyosung_scraper      import HyosungScraper
from scrapers.benda_scraper        import BendaScraper
from scrapers.qjmotor_scraper       import QJMotorScraper
from scrapers.brixton_scraper      import BrixtonScraper
from scrapers.kove_scraper         import KoveScraper

# Single scraper registry. Key = brand key used by allbrands.py and the history file name
# (data/raw/<key>.csv). Add every new brand scraper here and nowhere else.
SCRAPERS = {
    "yamaha":       YamahaScraper,
    "honda":        HondaScraper,
    "kawasaki":     KawasakiScraper,
    "bmw":          BMWScraper,
    "ducati":       DucatiScraper,
    "harley":       HarleyScraper,
    "brixton":      BrixtonScraper,
    "benda":        BendaScraper,
    "aprilia":      ApriliaScraper,
    "motoguzzi":    MotoGuzziScraper,
    "voge":         VOGEScraper,
    "qjmotor":      QJMotorScraper,
    "triumph":      TriumphScraper,
    "royalenfield": RoyalEnfieldScraper,
    "cfmoto":       CFMotoScraper,
    "kove":         KoveScraper,
    # "hyosung":    HyosungScraper,   # stub, no BRAND_URLS entry
}

# Kept for legacy/main.py only.
ALL_SCRAPERS = list(SCRAPERS.values())
