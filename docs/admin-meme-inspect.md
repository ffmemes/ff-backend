# Admin meme API

Internal HTTP endpoints for agents and operators to inspect a meme without
hand-joining SQL tables, to switch one meme off, and to **download media via the production Telegram
bot token** (file_id cannot be resolved from SQL alone).

## Auth

Set `ADMIN_API_TOKEN` in the app environment (long random secret). When unset,
routes return **503**.

```http
Authorization: Bearer $ADMIN_API_TOKEN
```

or

```http
X-Admin-Token: $ADMIN_API_TOKEN
```

Never commit the token. Never paste real values into the public repo.

## Endpoints

### `GET /admin/memes/{meme_id}`

Compact JSON card:

| Field | Contents |
|-------|----------|
| `meme` | id, status, type, language, caption, dates, duplicate_of, has_telegram_file_id |
| `source` | id, type, url, status, language |
| `stats` | nlikes, ndislikes, nmemes_sent, lr_smoothed, engagement_score, age_days, … |
| `ocr` | has_ocr, calculated_at, description, text, language, model, failures |
| `media` | available, download_path, content_type, filename |

Optional query: `?include_media=true` — embeds base64 when the file is **≤ 4MB**.
Larger files return `media.inline_error` and you should use the media route.

### `GET /admin/memes/{meme_id}/media`

Raw image/video bytes (`Content-Type: image/jpeg` / `video/mp4` / `image/gif`).
Downloaded through `download_meme_content_from_tg` using `TELEGRAM_BOT_TOKEN`.
Files over 20 MB return **413**: the Bot API cannot download them, so do not retry.

### `POST /admin/memes/{meme_id}/status`

Body: `{"status": "rejected", "reason": "logo, not a meme"}`. Takes one live meme
out of the feed. `{"status": "ok", ...}` brings back a meme that was switched off here within 90
days. A meme rejected by a moderator never comes back this way. Anything else returns **409**.
The reason is kept in Redis (`admin_switched_off:<id>`) and in the app log. Look at the media first.
Copies of the same picture: switch off each one. Merging duplicates is not here: it moves
reactions and cannot be undone.

## Agent usage

```bash
# Info only
curl -sS -H "Authorization: Bearer $ADMIN_API_TOKEN" \
  "$SITE_BASE_URL/admin/memes/123456" | jq .

# Save media for visual inspection (images work with the image read tool)
curl -sS -H "Authorization: Bearer $ADMIN_API_TOKEN" \
  "$SITE_BASE_URL/admin/memes/123456/media" -o /tmp/meme_123456.jpg
```

```bash
# Switch one meme off (undo: status "ok")
curl -sS -X POST -H "Authorization: Bearer $ADMIN_API_TOKEN" -H "Content-Type: application/json" \
  -d '{"status": "rejected", "reason": "logo, not a meme"}' \
  "$SITE_BASE_URL/admin/memes/123456/status"
```

`$SITE_BASE_URL` is the production app origin (private ops notes / Coolify).
Do not commit hostnames into this public repo.

Related Telegram-only command: moderators can still use `/meme <id>` in the bot
([`src/tgbot/handlers/moderator/get_meme.py`](../src/tgbot/handlers/moderator/get_meme.py)).
That path is not available to HTTP agents.

## Code

| Piece | Path |
|-------|------|
| Router | [`src/admin/router.py`](../src/admin/router.py) |
| Payload builder | [`src/admin/service.py`](../src/admin/service.py) |
| Auth | [`src/admin/auth.py`](../src/admin/auth.py) |
| Config | `ADMIN_API_TOKEN` in [`src/config.py`](../src/config.py) |
| Tests | [`tests/admin/test_meme_inspect.py`](../tests/admin/test_meme_inspect.py) |
