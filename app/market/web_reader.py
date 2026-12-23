# TradeSphere — извлечение текста и заголовка из веб-страниц
import urllib.request

from bs4 import BeautifulSoup

from app.net_ssl import create_ssl_context

MAX_LENGTH = 15000


def fetch_text_from_url(url: str) -> tuple[str, str]:
    """Извлекает заголовок и основной текст статьи по URL."""
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "en-US,en;q=0.9",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }
    request = urllib.request.Request(url, headers=headers)
    context = create_ssl_context()
    with urllib.request.urlopen(request, timeout=15, context=context) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        raw = resp.read()
    html = raw.decode(charset, errors="replace")

    soup = BeautifulSoup(html, "html.parser")

    title = ""
    if soup.title and soup.title.string:
        title = soup.title.string.strip()
    if not title:
        og = soup.find("meta", property="og:title")
        if og and og.get("content"):
            title = og["content"].strip()
    if not title:
        h1 = soup.find("h1")
        if h1:
            title = h1.get_text(strip=True)

    for tag in soup(["script", "style", "nav", "header", "footer", "aside"]):
        tag.decompose()

    text = soup.get_text(separator="\n", strip=True)
    if len(text) > MAX_LENGTH:
        text = text[:MAX_LENGTH]
    return title, text
