import logging
import re
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from src.storage.parsers.base import PageError, get_page
from src.storage.parsers.schemas import TgChannelPostParsingResult

logger = logging.getLogger(__name__)
BASE_URL = "https://t.me"
POSTS_PER_PAGE = 10
PAGE_STEP = 20
AUTHOR_CLASSES = {"tgme_widget_message_user", "tgme_widget_message_author"}
_ALBUM_ITEM_URL = re.compile(r"^https://t\.me/[^/]+/\d+\?single$")
_STYLE_URL = re.compile(r"url\(\'(.*?)\'\)")
_TRAILING_NUMBER = re.compile(r"[\d.]+[KM]?$")


async def fetch_telegram_posts(channel: str, count: int) -> list[TgChannelPostParsingResult]:
    """The latest posts from the public web page of the channel, newest first."""
    response = await get_page(f"{BASE_URL}/s/{channel}")
    if "/s/" not in str(response.url):
        logger.warning("No public post list for @%s", channel)
        return []
    page = BeautifulSoup(response.content, "lxml", from_encoding="utf-8")
    found: list[Tag] = []
    url = ""
    for _ in range(count // POSTS_PER_PAGE):
        found.extend(page.find_all("div", class_="tgme_widget_message", attrs={"data-post": True}))
        url = _older_page_url(page, url)
        if not url:
            break
        try:
            response = await get_page(url)
        except PageError as error:
            logger.warning("Only %s posts of @%s: %s", len(found), channel, error)
            break
        page = BeautifulSoup(response.content, "lxml", from_encoding="utf-8")

    posts: list[TgChannelPostParsingResult] = []
    for post in reversed(found):
        if len(posts) == count:
            break
        try:
            posts.append(parse_post(post))
        except Exception:
            logger.warning("Failed to parse post %s", post.get("data-post"), exc_info=True)
    return posts


def _older_page_url(page: BeautifulSoup, current_url: str) -> str:
    """Some pages have no link to older posts: count 20 posts back from the page's own address."""
    more = page.find("a", class_="tme_messages_more", attrs={"data-before": True})
    if more is not None:
        return urljoin(BASE_URL, str(more["href"]))
    if "=" not in current_url:
        current_url = str(page.select("link[rel=canonical][href]")[0]["href"])
    before = int(current_url.split("=")[-1]) - PAGE_STEP
    return urljoin(BASE_URL, f"{current_url.split('=')[0]}={before}") if before > PAGE_STEP else ""


def parse_post(post: Tag) -> TgChannelPostParsingResult:
    date_link = post.select(".tgme_widget_message_footer a.tgme_widget_message_date")[0]
    raw_url = str(date_link["href"])
    url = raw_url.replace("//t.me/", "//t.me/s/")
    text = post.select_one("div.tgme_widget_message_text")
    forwarded_from = post.select_one("a.tgme_widget_message_forwarded_from_name")
    forwarded_url = None if forwarded_from is None else str(forwarded_from["href"])

    media: list[dict[str, str | int | None]] = []
    out_links: list[str] = []
    mentions = []
    hashtags = []
    for link in post.find_all("a"):
        if link.parent is not None and AUTHOR_CLASSES.intersection(link.parent.get("class") or []):
            continue
        href, style = str(link["href"]), str(link.get("style", ""))
        target = urljoin(BASE_URL, href)
        if _ALBUM_ITEM_URL.match(href) or (style and href in (raw_url, url)):
            media.extend({"url": photo} for photo in _STYLE_URL.findall(style))
        elif link.text.startswith("@"):
            mentions.append(link.text.strip("@"))
        elif link.text.startswith("#"):
            hashtags.append(link.text.strip("#"))
        elif target not in (*out_links, raw_url, forwarded_url):
            out_links.append(target)
    media.extend(map(_parse_video, post.select("a.tgme_widget_message_video_player")))

    link_preview = _parse_link_preview(post)
    if link_preview.get("href") in out_links:
        out_links.remove(link_preview["href"])
    views = post.select_one("span.tgme_widget_message_views")
    return TgChannelPostParsingResult(
        post_id=int(url.split("/")[-1]),
        url=url,
        date=datetime.fromisoformat(str(date_link.select("time[datetime]")[0]["datetime"])).replace(
            tzinfo=None
        ),
        content=None if text is None else text.get_text(separator="\n"),
        media=media,
        mentions=mentions,
        hashtags=hashtags,
        forwarded=None
        if forwarded_url is None
        else {"username": forwarded_url.split("t.me/")[1].split("/")[0]},
        forwarded_url=forwarded_url,
        link_preview=link_preview,
        out_links=out_links,
        views=0 if views is None else _parse_number(views.text),
        reactions=_count_reactions(post),
    )


def _parse_video(player: Tag) -> dict[str, str | int | None]:
    thumbnail, video, time = player.find("i"), player.find("video"), player.find("time")
    parsed: dict[str, str | int | None] = {"thumbnailUrl": None, "url": None}
    if thumbnail is not None:
        parsed["thumbnailUrl"] = _STYLE_URL.findall(str(thumbnail["style"]))[0]
        parsed["url"] = None if video is None else str(video["src"])
    if time is not None:
        units = zip((1, 60, 3600), reversed(time.text.split(":")), strict=False)
        parsed["duration"] = sum(seconds * int(value) for seconds, value in units)
    return parsed


def _parse_link_preview(post: Tag) -> dict[str, str]:
    link = post.select_one("a.tgme_widget_message_link_preview")
    if link is None:
        return {}
    preview = {"href": urljoin(BASE_URL, str(link["href"]))}
    parts = {"siteName": "site_name", "title": "title", "description": "description"}
    for key, name in parts.items():
        part = link.select_one(f"div.link_preview_{name}")
        if part is not None:
            preview[key] = part.text
    image = link.select_one("i.link_preview_image")
    if image is not None and str(image["style"]).startswith("background-image:url('"):
        preview["image"] = str(image["style"]).split("'")[1]
    return preview


def _count_reactions(post: Tag) -> int | None:
    block = post.select_one("div.tgme_widget_message_reactions")
    if block is None:
        return None
    numbers = [
        _TRAILING_NUMBER.search(reaction.text.strip())
        for reaction in block.select("span.tgme_reaction")
    ]
    try:
        return sum(_parse_number(number.group() if number else "") for number in numbers)
    except ValueError:
        logger.warning("Unparsed reactions block: %s", block.text)
        return None


def _parse_number(text: str) -> int:
    """12.3K is 12300."""
    compact = text.replace(" ", "")
    for suffix, scale in (("K", 1e3), ("M", 1e6)):
        if compact.endswith(suffix):
            return int(float(compact[:-1]) * scale)
    return int(compact)
