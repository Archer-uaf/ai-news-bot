import requests
import logging

from datetime import datetime, timezone
from bs4 import BeautifulSoup


logger = logging.getLogger(__name__)

class RssParser:
    def __init__(self, config: dict):
        self.source_name = config["source_name"]
        self.rss_url = config["rss_url"]
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        })

    def fetch_rss(self):
        try:
            response = self.session.get(self.rss_url, timeout=15)
            response.raise_for_status()
            return BeautifulSoup(response.text, "xml")
        except requests.RequestException as e:
            logger.error("Failed to fetch RSS %s [%s]: %s", self.rss_url, self.source_name, e)
            return None

    def parse(self):
        items = []
        soup = self.fetch_rss()
        if not soup:
            return items

        articles = soup.find_all("item")
        logger.info("[%s] Found %d articles in RSS feed", self.source_name, len(articles))

        for article in articles[:15]:
            title_tag = article.find("title")
            link_tag = article.find("link")
            desc_tag = article.find("description") or article.find("content:encoded")

            if not title_tag or not link_tag:
                continue

            title = title_tag.get_text(strip=True)
            url = link_tag.get_text(strip=True)
            raw_text = desc_tag.get_text(strip=True) if desc_tag else title

            if raw_text:
                raw_text = BeautifulSoup(raw_text, "html.parser").get_text(strip=True)
            if len(title) < 10 or not url.startswith("http"):
                continue

            items.append({
                "title": title[:512],
                "url": url[:512],
                "summary": raw_text[:500],
                "source": self.source_name,
                "published_at": datetime.now(timezone.utc),
                "raw_text": raw_text[:5000],
            })

        return items