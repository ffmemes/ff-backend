import asyncio
import logging
from datetime import UTC, datetime
from typing import NotRequired, TypedDict

from src.config import settings
from src.storage.parsers.base import get_page
from src.storage.parsers.schemas import VkGroupPostParsingResult

logger = logging.getLogger(__name__)
PAGE_SIZE = 100
MAX_TEXT_LENGTH = 200


class _Size(TypedDict):
    width: int
    url: str


class _Photo(TypedDict):
    sizes: list[_Size]


class _Attachment(TypedDict):
    type: str
    photo: _Photo


class _Count(TypedDict):
    count: int


class _Post(TypedDict):
    id: int
    from_id: int
    marked_as_ads: int
    text: str
    date: int
    comments: _Count
    likes: _Count
    reposts: _Count
    views: NotRequired[_Count]
    attachments: NotRequired[list[_Attachment]]


async def fetch_vk_posts(group_url: str, count: int) -> list[VkGroupPostParsingResult]:
    domain = group_url.split("vk.com/", 1)[-1].replace("/", "")
    posts = await _get_wall(domain, 0, count)
    while 0 < len(posts) < count:
        page = await _get_wall(domain, len(posts), count - len(posts))
        await asyncio.sleep(5)
        if not page:
            break
        posts.extend(page)
    return [parse_post(post, domain) for post in posts[:count] if is_short_photo_post(post)]


async def _get_wall(domain: str, offset: int, count: int) -> list[_Post]:
    response = await get_page(
        "https://api.vk.com/method/wall.get",
        {
            "access_token": settings.VK_TOKEN or "",
            "v": "5.92",
            "domain": domain,
            "count": min(count, PAGE_SIZE),
            "offset": offset,
        },
    )
    body = response.json()
    if "response" not in body:
        logger.error("VK refused %s: %s", domain, body)
        return []
    items: list[_Post] = body["response"]["items"]
    return items


def is_short_photo_post(post: _Post) -> bool:
    attached = {attachment["type"] for attachment in post.get("attachments", [])}
    return (
        not post["marked_as_ads"] and attached == {"photo"} and len(post["text"]) < MAX_TEXT_LENGTH
    )


def parse_post(post: _Post, domain: str) -> VkGroupPostParsingResult:
    photos = [attachment["photo"]["sizes"] for attachment in post["attachments"]]
    return VkGroupPostParsingResult(
        post_id=f"{post['from_id']}_{post['id']}",
        content=post["text"],
        date=datetime.fromtimestamp(post["date"], UTC).replace(tzinfo=None),
        media=[max(sizes, key=lambda size: size["width"])["url"] for sizes in photos],
        url=f"https://vk.com/{domain}?w=wall{post['from_id']}_{post['id']}",
        comments=post["comments"]["count"],
        likes=post["likes"]["count"],
        views=(post.get("views") or {"count": 0})["count"],
        reposts=post["reposts"]["count"],
    )
