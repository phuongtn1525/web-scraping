import os
from dotenv import load_dotenv

load_dotenv(dotenv_path="config/.env")

HEADERS = {
    "User-Agent": os.getenv(
        "USER_AGENT",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
    "Connection": "keep-alive",
}

HARLEY_HEADERS = {
    **HEADERS,
    "Referer": "https://www.harley-davidson.com/vn/vi/motorcycles/2025/index.html",
}

REQUEST_DELAY = float(os.getenv("REQUEST_DELAY", 2))

BRAND_URLS = {
    "honda"        : "https://www.honda.com.vn/xe-may/san-pham#xe-mo-to",
    "yamaha"       : "https://www.revzoneyamaha-motor.com.vn/bikes/",
    "kawasaki"     : "https://www.kawasaki-motors.vn/vi-vn/cong-cu-mua-hang/so-sanh-xe/xe-mo-to",
    # "kawasaki"     : "https://maxmoto.vn/product-category/kawasaki/",
    "triumph"      : "https://www.triumph-motorcycles.com.vn/mo-to",
    "ducati"       : "https://ducativietnam.com/",
    "aprilia"      : "https://motoplexsaigon.com/aprilia",
    "harley"       : "https://harleyvietnam.vn/vi/showroom",
    "royal_enfield": "https://www.royalenfield.com/vn/vi/motorcycles/",
    "cfmoto"       : "https://www.mforcevn.com/category/cfmoto",
    "moto_guzzi"   : "https://motoplexhanoi.com/pages/moto-guzzi",
    "bmw"          : "https://www.bmw-motorcycles.vn/vi/models/modeloverview.html#/filter-tat-ca",
    "benda"        : "https://www.mforcevn.com/category/benda",
    "brixton"      : "https://www.mforcevn.com/category/brixton",
    "qjmotor"      : "https://www.mforcevn.com/category/qj-motor",
    "voge"         : "https://www.mforcevn.com/category/voge",
    "kove"         : "https://hypmoto.com/kove-450-rally/",
}

SCHEMA_FIELDS = [
    "brand", "model_name", "category", "price_vnd", "availability",
    "displacement_cc", "cylinders", "horsepower_hp", "torque_nm",
    "weight_kg", "weight_type", "seat_height_mm", "tank_liter",
    "source_url", "scraped_at",
]