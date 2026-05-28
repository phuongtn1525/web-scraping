import os
from dotenv import load_dotenv

load_dotenv(dotenv_path="config/.env")

HEADERS = {
    "User-Agent": os.getenv(
        "USER_AGENT",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    )
}
REQUEST_DELAY = float(os.getenv("REQUEST_DELAY", 2))

BRAND_URLS = {
    "honda"        : "https://www.honda.com.vn/xe-may/san-pham#xe-mo-to",
    "yamaha"       : "https://www.revzoneyamaha-motor.com.vn/bikes/",
    "kawasaki"     : "https://www.kawasaki-motors.vn/vi-vn/cong-cu-mua-hang/so-sanh-xe/xe-mo-to",
    "triumph"      : "https://www.triumph-motorcycles.com.vn/mo-to",
    "ducati"       : "https://ducativietnam.com/",
    "aprilia"      : "https://motoplexhanoi.com/pages/aprilia",
    "harley"       : "https://harleyvietnam.vn/vi/showroom",
    "royal_enfield": "https://www.royalenfield.com/vn/vi/motorcycles/",
    "cfmoto"       : "https://motorrock.com.vn/cf-moto/",
    "moto_guzzi"   : "https://motoplexhanoi.com/pages/moto-guzzi",
}

SCHEMA_FIELDS = [
    "brand", "model_name", "category", "price_vnd", "availability",
    "displacement_cc", "cylinders", "horsepower_hp", "torque_nm",
    "weight_kg", "seat_height_mm", "tank_liter",
    "source_url", "scraped_at",
]