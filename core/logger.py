import logging
import os

APP_NAME = os.getenv("APP_NAME", "sleek_snipe_v2")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

logging.basicConfig(
    level=LOG_LEVEL,
    format="%(asctime)s %(levelname)s %(name)s - %(message)s"
)

log = logging.getLogger(APP_NAME)