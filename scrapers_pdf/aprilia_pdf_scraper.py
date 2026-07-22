from scrapers_pdf.base_pdf_scraper import BasePdfScraper
 
 
class ApriliaPdfScraper(BasePdfScraper):
    brand = "aprilia"
    pdf_dir = "data/raw-pdf/aprilia"
    weight_type = "wet"                 
    ocr_lang = "vie"
    ocr_consensus = [200, 300]
    col_split_ratio = 1.0               
    ocr_passes = []
    search_window = 2   
 
    label_aliases = {
        "dung tich": "displacement_cc",
        "dung tich xy lanh": "displacement_cc",
        "dung tich xi lanh": "displacement_cc",
        "dung tich binh xang": "tank_liter",
        "binh xang": "tank_liter",
        "cong suat toi da": "horsepower_hp",
        "cong suat": "horsepower_hp",
        "mo-men xoan toi da": "torque_nm",
        "mo men xoan toi da": "torque_nm",
        "momen xoan toi da": "torque_nm",
        "mo-men xoan": "torque_nm",
        "chieu cao yen": "seat_height_mm",
        "do cao yen": "seat_height_mm",
        "trong luong uot": "weight_kg",
        "trong luong": "weight_kg",
        "khoi luong": "weight_kg",
        "dong co": "cylinders",
    }
 
    word_values = {
        "cylinders": {"xi-lanh don": 1, "xi lanh don": 1},
    }
 
    # ---- NHÃN GÂY NHẦM: phải loại, vì cũng chứa đơn vị mm / L ----
    label_exclude = [
        "kich thuoc",           # 'Kích thước (DxRxC) 1995 mm x 745 mm...' -> nhầm chiều cao yên
        "tieu hao nhien lieu",  # '4,38 l/100 km'                          -> nhầm bình xăng
        "ty so nen",            # '13.5±0.5:1'
        "he thong phuoc",       # 'đường kính 41 mm, hành trình 120 mm'
        "he thong phanh",       # 'đĩa phanh 320 mm'
        "banh xe",              # 'Lốp 120/70 ZR 17'
        "hop so", "khung xe", "he thong lam mat", "tinh nang van hanh",
    ]
 
    category_keywords = {
        "sport":     ["rs", "rsv4"],
        "naked":     ["tuono"],
        "adventure": ["tuareg"],
        "supermoto": ["sx"],
        "dual_sport": ["rx"],
    }
 
    # tên file -> model. LƯU Ý: khóa CỤ THỂ HƠN phải đặt TRƯỚC, vì so khớp theo
    # thứ tự khai báo ('Aprilia-RSV4' là chuỗi con của 'Aprilia-RSV4-FACTORY').
    model_map = {
        "Aprilia-RSV4-FACTORY": {"model_name": "Aprilia RSV4 Factory",
                                 "category": "sport", "model_year": None},
        "Aprilia-Tuono-V4-FACTORY": {"model_name": "Aprilia Tuono V4 Factory",
                                     "category": "naked", "model_year": None},
        "Aprilia-RS-660": {"model_name": "Aprilia RS660", "category": "sport",
                           "model_year": None},
        "Aprilia-RSV4": {"model_name": "Aprilia RSV4 Base", "category": "sport",
                         "model_year": None},
        "Aprilia-Tuono-V4": {"model_name": "Aprilia Tuono V4", "category": "naked",
                             "model_year": None},
        "Aprilia-Tuono-660": {"model_name": "Aprilia Tuono 660", "category": "naked",
                              "model_year": None},
        "Aprilia-Tuareg-660": {"model_name": "Aprilia Tuareg 660",
                               "category": "adventure", "model_year": None},
        "Aprilia-RX-125": {"model_name": "Aprilia RX 125", "category": "dual_sport",
                           "model_year": None},
        "Aprilia-SX-125": {"model_name": "Aprilia SX 125", "category": "supermoto",
                           "model_year": None},
    }