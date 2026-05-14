import os
from dotenv import load_dotenv

# Load .env file from project root (two levels up from this file)
load_dotenv()

CRAWL4AI_MAX_DEPTH = int(os.getenv("CRAWL4AI_MAX_DEPTH", "2"))
CRAWL4AI_MAX_PAGES = int(os.getenv("CRAWL4AI_MAX_PAGES", "50"))
CRAWL4AI_SAME_DOMAIN = os.getenv("CRAWL4AI_SAME_DOMAIN", "true").lower() in ("1", "true", "yes")
CRAWL4AI_RESPECT_ROBOTS = os.getenv("CRAWL4AI_RESPECT_ROBOTS", "true").lower() in ("1", "true", "yes")
CRAWL4AI_TIMEOUT = int(os.getenv("CRAWL4AI_TIMEOUT", "30"))
CRAWL4AI_DELAY = float(os.getenv("CRAWL4AI_DELAY", "1.0"))
CRAWL4AI_DEEP_CRAWL_ENABLED = os.getenv("CRAWL4AI_DEEP_CRAWL_ENABLED", "true").lower() in ("1", "true", "yes")