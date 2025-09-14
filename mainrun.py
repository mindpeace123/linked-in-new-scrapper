import os
import json
import re
import requests
import logging
import tempfile
import uuid
import schedule
from time import sleep
from datetime import timedelta, datetime
from urllib.parse import urlparse
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.image import MIMEImage
import smtplib
from bs4 import BeautifulSoup
import feedparser
import random
from core.content_manager import ContentManager  # Your LinkedIn poster
from utils import get_file_data, custom_print  # Your utils from second script

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Environment Variables

BLOCKED_DOMAINS = os.getenv("BLOCKED_DOMAINS", "").split(",")

# RSS and Keywords
RSS_FEEDS = [
    "https://techcrunch.com/tag/artificial-intelligence/feed/",
    "https://techcrunch.com/tag/funding/feed/",
    "https://techcrunch.com/tag/startups/feed/"
]
KEYWORDS = ["AI", "artificial intelligence", "machine learning", "banking", "fintech", "funding",
            "commodity trading", "crypto", "cryptocurrency", "blockchain", "web3"]
PROCESSED_FILE = "processed_articles.json"


def save_processed_articles(processed):
    with open(PROCESSED_FILE, "w") as f:
        json.dump(list(processed), f)


def is_blocked_url(url):
    try:
        domain = urlparse(url).netloc.lower()
        domain = domain.lstrip("www.")

        logger.debug(f"Checking domain '{domain}' against blocked list: {BLOCKED_DOMAINS}")

        for blocked in BLOCKED_DOMAINS:
            blocked = blocked.strip().lower().lstrip("www.")
            if domain == blocked:
                logger.info(f"⛔ Blocking URL '{url}' - matched blocked domain '{blocked}'")
                return True

        return False

    except Exception as e:
        logger.error(f"Domain check failed for URL '{url}': {e}")
        return False


def fetch_rss_articles(feed_url):
    feed = feedparser.parse(feed_url)
    return [entry.link for entry in feed.entries if hasattr(entry, 'link')]


def scrape_article(url):
    try:
        resp = requests.get(url, timeout=20)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.content, 'html.parser')

        title_tag = soup.find(['h1', 'h2'])
        title = title_tag.get_text().strip() if title_tag else "No Title"
        logger.info(f"🔎 Scraping title: {title}")

        content_tag = soup.find('article') or soup.find('main')
        content = content_tag.get_text(separator=" ").strip() if content_tag else ""
        content = re.sub(r'\s+', ' ', content)

        image_url = None
        og_image = soup.find("meta", property="og:image")
        if og_image and og_image.get("content"):
            image_url = og_image["content"]

        if not image_url:
            twitter_img = soup.find("meta", attrs={"name": "twitter:image"})
            if twitter_img and twitter_img.get("content"):
                image_url = twitter_img["content"]

        if not image_url and content_tag:
            first_img = content_tag.find("img")
            if first_img and first_img.get("src"):
                image_url = first_img["src"]

        return {
            "url": url,
            "title": title,
            "content": content[:3000],
            "image": image_url
        }

    except Exception as e:
        logger.error(f"❌ Scraping failed for {url}: {e}")
        return None


def rewrite_summary_with_huggingface(article, config_path="config.json"):
    try:
        with open(config_path, "r") as f:
            config = json.load(f)

        bio = config.get("bio", "")
        preamble = config.get("gpt_preamble", "")
        token_limit = int(config.get("gpt_token_limit", 250))
        hf_token = config.get("huggingface_api_key")

        if not hf_token:
            raise Exception("Hugging Face API key is missing in config.json.")

        # Using a pre-trained summarization model hosted on Hugging Face
        api_url = "https://api-inference.huggingface.co/models/facebook/bart-large-cnn"

        headers = {
            "Authorization": f"Bearer {hf_token}",
            "Content-Type": "application/json"
        }

        prompt = f"""
{preamble}
Bio:
{bio}

⚠️ DO NOT generate or reword the article title.
⚠️ Start directly with the key points — DO NOT include any introductory phrases.
⚠️ DO NOT include labels like "Summary:", "HTML text:", or any headings.
⚠️ DO NOT write any markdown, HTML tags, or formatting instructions.
⚠️ ONLY return the raw summary text — no quotes, tags, prefixes, or introductory phrases.
⚠️ Avoid hype, avoid rephrasing the title, and do not restate it.

Content: {article['content'][:2000]}
""".strip()

        payload = {
            "inputs": prompt,
            "parameters": {
                "max_length": token_limit,
                "do_sample": False
            }
        }

        response = requests.post(api_url, headers=headers, json=payload, timeout=60)
        response.raise_for_status()
        result = response.json()

        if isinstance(result, list) and "summary_text" in result[0]:
            return result[0]["summary_text"]

        logger.warning("Unexpected Hugging Face API response structure.")
        return article["content"][:300]

    except Exception as e:
        logger.error(f"Hugging Face summary failed: {e}")
        return article["content"][:300]


def format_article_html(article_summary):
    title = article_summary['article']['title']
    url = article_summary['article']['url']
    image = article_summary['article'].get("image", "")
    summary = article_summary["summary"]

    return f"""
    <div style="margin-bottom:30px; font-family:sans-serif;">
        {'<img src="' + image + '" style="max-width:100%; height:auto;"/><br>' if image else ''}
        <h3 style="margin-bottom:5px;">
            <a href="{url}" target="_blank" style="text-decoration:none;color:#0073b1;">{title}</a>
        </h3>
        <p style="font-size:15px; line-height:1.6;">{summary}</p>
        <p style="font-size:13px;">
            <a href="{url}" target="_blank" style="color:#888;">Read full article &rarr;</a>
        </p>
        <hr style="border-top: 1px solid #ccc;"/>
    </div>
    """


def load_processed_articles():
    if os.path.exists(PROCESSED_FILE):
        with open(PROCESSED_FILE, "r") as f:
            return set(json.load(f))
    return set()


def build_linkedin_post_content(articles, content_manager):
    text = ""
    media = []
    text_segments = []
    current_pos = 0

    # 1. Add header first
    # 1. Add header first
    today = datetime.today()
    start_date = (today - timedelta(days=7)).strftime("%B %d")
    end_date = today.strftime("%B %d, %Y")

    header = f"""
    I am an AI enthusiast actively explore the evolving AI landscape to drive innovation and compliance in the finance sector. 
    On LinkedIn, I enjoy sharing key AI news and insights to engage and add value to my network of professionals and AI enthusiasts alike. ({start_date} – {end_date}).
    """.strip() + "\n\n"

    text += header
    current_pos += len(header)

    separator = "\n⭐⭐⭐⭐⭐⭐⭐⭐⭐⭐⭐⭐⭐⭐⭐⭐⭐⭐⭐⭐⭐⭐⭐⭐⭐⭐⭐\n\n"
    text += separator
    current_pos += len(separator)

    for idx, art in enumerate(articles):
        title = art["article"]["title"]
        image_url = art["article"].get("image")
        summary_html = art["summary"]
        url = art["article"]["url"]

        # Append title text
        text += title + "\n\n"

        # Add bold style text segment for title
        text_segments.append({
            "start": current_pos,
            "length": len(title),
            "style": ["BOLD"]
        })

        # Add link style to title
        text_segments.append({
            "start": current_pos,
            "length": len(title),
            "type": "LINK",
            "url": url
        })

        current_pos += len(title) + 2  # For \n\n

        # Append summary (plain text only)
        summary_text = BeautifulSoup(summary_html, "html.parser").get_text().strip()

        # Remove title-like summary first sentence
        lines = re.split(r'\n|\.\s+', summary_text)
        if len(lines) > 1 and len(lines[0].split()) <= 12:
            first_line = lines[0].strip()
            if any(keyword in first_line.lower() for keyword in ["motors", "ai", "startup", "funding", "launch", "seed", "raises", "robot", "crypto"]):
                logger.info(f"🧹 Removing possible title from summary: '{first_line}'")
                summary_text = summary_text[len(first_line):].lstrip(" .\n")

        # Remove duplicated title
        if summary_text.lower().startswith(title.lower()):
            summary_text = summary_text[len(title):].lstrip(" :–-").lstrip()

        text += summary_text + "\n"
        current_pos += len(summary_text) + 1

        # Add "Read more" link
        read_more_text = "Read more: " + url 
        text += read_more_text

        start_read_url = current_pos + len("Read more: ")
        text_segments.append({
            "start": start_read_url,
            "length": len(url),
            "type": "LINK",
            "url": url
        })

        current_pos += len(read_more_text) + 1

        if image_url:
            media_urn = content_manager.upload_image_to_linkedin(image_url)
            if media_urn:
                media.append({
                    "category": "IMAGE",
                    "mediaUrn": media_urn
                })

        # Separator except after last article
        if idx < len(articles) - 1:
            separator = "\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            text += separator
            current_pos += len(separator)

    return text, text_segments, media


def run_digest():
    logger.info("🔧 AI Digest generation started...")

    processed_urls = load_processed_articles()
    logger.info(f"✅ Loaded {len(processed_urls)} previously processed articles.")

    new_articles = []
    MAX_ARTICLES_TO_SCRAPE = 3
    scraped_count = 0

    for feed in RSS_FEEDS:
        logger.info(f"🌐 Fetching articles from: {feed}")
        urls = fetch_rss_articles(feed)
        logger.info(f"📥 Found {len(urls)} articles in feed.")

        for url in urls:
            logger.info(f"🔍 Checking URL: {url}")

            if url in processed_urls:
                logger.info("⏭️ Already processed.")
                continue

            if is_blocked_url(url):
                logger.info("⛔ Blocked domain.")
                continue

            if scraped_count >= MAX_ARTICLES_TO_SCRAPE:
                logger.info("🛑 Reached maximum number of articles to scrape.")
                break

            article = scrape_article(url)
            if article:
                logger.info(f"✅ Scraped article: {article['title']}")
                summary = rewrite_summary_with_huggingface(article)
                new_articles.append({"article": article, "summary": summary})
                processed_urls.add(url)
                scraped_count += 1
            else:
                logger.warning(f"⚠️ Scraping failed for: {url}")

        if scraped_count >= MAX_ARTICLES_TO_SCRAPE:
            break

    logger.info(f"🆕 New articles collected: {len(new_articles)}")
    save_processed_articles(processed_urls)

    if not new_articles:
        logger.info("No new articles to send or post.")
        return

    today = datetime.today()
    start_date = (today - timedelta(days=7)).strftime("%B %d")
    end_date = today.strftime("%B %d, %Y")
    subject = f"📰 Top AI News: {start_date} – {end_date}"

    email_body = f"""
    <div style='font-family:sans-serif;'>
        <img src="cid:bannerimg" style="max-width:100%; height:auto; margin-bottom:20px;" alt="AI Weekly Banner"/>
        <hr style="border:none; border-bottom: 4px solid #000; margin: 0 0 20px 0;" />
        <h2>Top AI News: {start_date} – {end_date}</h2>
    </div>
    """

    for art in new_articles:
        email_body += format_article_html(art)

    manager = ContentManager("config.json")
    linked_in_content_text, linked_in_attributes, linked_in_media = build_linkedin_post_content(
        new_articles, manager)

    try:
        manager.post_content(
            media=linked_in_media,
            text=linked_in_content_text
        )
        logger.info("Posted content to LinkedIn successfully.")
    except Exception as e:
        logger.error(f"Failed to post content to LinkedIn: {e}")


def main_task():
    # Run the main digest task
    run_digest()

    # After the main task is done, schedule the next task
    schedule_next_task()


def schedule_next_task():
    # clear previous schedule
    schedule.clear()

    # Initialize the static variable on the first function call
    if not hasattr(schedule_next_task, "prev_offset_minutes"):
        setattr(schedule_next_task, "prev_offset_minutes", 0)

    config = get_file_data("config.json")

    hour_interval = int(config["hour_interval"]) or 0
    rand_hour_offset = int(config["random_hour_offset"]) or 0
    rand_min_offset = int(config["random_min_offset"]) or 0

    # Calculate the total interval in minutes, including the random offsets
    total_offset_minutes = random.randint(0, rand_hour_offset * 60) + random.randint(0, rand_min_offset)
    total_minutes_interval = (hour_interval * 60) + total_offset_minutes - schedule_next_task.prev_offset_minutes
    schedule_next_task.prev_offset_minutes = total_offset_minutes

    # Compute the exact datetime for the next task
    next_run_time = datetime.now() + timedelta(minutes=total_minutes_interval)
    formatted_next_run_time = next_run_time.strftime('%Y-%m-%d %H:%M:%S')

    custom_print(f"Scheduled to run on {formatted_next_run_time}")

    schedule.every(total_minutes_interval).minutes.do(main_task)


if __name__ == "__main__":
    run_digest()

    # Schedule next run
    schedule_next_task()

    # Loop to keep the script running and check scheduled jobs
    while True:
        schedule.run_pending()
        sleep(1)
