from scrapers_pdf.base_pdf_scraper import BasePdfScraper
 
 
class HondaPdfScraper(BasePdfScraper):
    brand = "honda"
    pdf_dir = "data/raw-pdf/honda"
    weight_type = "kerb"
    col_split_ratio = 0.5
 
    section_anchor = {
        "section": r"thong so ky thuat",
        "key": r"dung tich xy.?lanh|khoi luong ban than",
    }
 
    market_tokens = ["kieu v", "loai v"]
 
    label_exclude = ["trong tai", "toi da *1", "tai trong"]
 
    search_window = 3
 
    label_aliases = {
        "dung tich xy lanh": "displacement_cc",
        "dung tich xy-lanh": "displacement_cc",
        "dung tich": "displacement_cc",
    }
 
    category_keywords = {
        "touring":   ["gold", "wing", "touring"],
        "adventure": ["africa", "transalp", "adventure", "nx500"],
        "sport":     ["cbr", "fireblade"],
        "cruiser":   ["rebel", "cruiser"],
        "naked":     ["cb", "hornet"],
        "scrambler": ["cl"],
    }
 
    model_map = {
        "CB350Hness": {"model_name": "CB350 H'ness", "category": "naked",
                       "model_year": None, "variant": "CB350"},
        "AfricaTwin-Base": {"model_name": "Africa Twin 2026 - Bản Tiêu chuẩn",
                            "category": "adventure", "model_year": 2026,
                            "variant": "CRF1100A3"},   
        "AfricaTwin-AdventureSports": {"model_name": "Africa Twin 2026 - Bản Adventure Sports",
                                       "category": "adventure", "model_year": 2026,
                                       "variant": "CRF1100DL4"},
        "CB1000Hornet": {"model_name": "CB1000 Hornet", "category": "naked",
                         "model_year": None, "variant": "CB1000SP"},
        "CBR1000RR-R-FirebladeSP": {"model_name": "CBR1000RR-R Fireblade SP 2024",
                                    "category": "sport", "model_year": 2024,
                                    "variant": "CBR1000SP"},
        "CB650R": {"model_name": "CB650R 2024", "category": "naked",
                   "model_year": 2024, "variant": None},
        "CBR650R": {"model_name": "CBR650R 2024", "category": "sport",
                    "model_year": 2024, "variant": None},
        "CL500": {"model_name": "CL500", "category": "scrambler",
                  "model_year": None, "variant": "CL500A"},
        "GoldWing": {"model_name": "Gold Wing 2025", "category": "touring",
                     "model_year": 2025, "variant": "GL1800DA"},
        "Rebel500": {"model_name": "REBEL 500 2025", "category": "cruiser",
                     "model_year": 2025, "variant": "CMX500A"},
        "Rebel1100-DCT": {"model_name": "Rebel 1100 2025", "category": "cruiser",
                          "model_year": 2025, "variant": "CMX1100D"},
        "Transalp750": {"model_name": "Transalp 2025", "category": "adventure",
                        "model_year": 2025, "variant": "XL750"},
 
        "CBR500R-CB500HORNET-NX500": [
            {"model_name": "CBR500R 2024", "category": "sport",
             "model_year": 2024, "variant": "CBR500RA"},
            {"model_name": "CB500 Hornet", "category": "naked",
             "model_year": None, "variant": "CB500FA"},
            {"model_name": "NX500", "category": "adventure",
             "model_year": None, "variant": "CB500XA"},
        ],
        "CBR500R": {"model_name": "CBR500R 2024", "category": "sport",
                    "model_year": 2024, "variant": "CBR500RA"},
    }