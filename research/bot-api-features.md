# Telegram Bot API features worth using (T9)

Checked 2026-12-22 against the [Bot API changelog](https://core.telegram.org/bots/api-changelog)
from 8.2 (January 2025) to 10.5 (2026-11-22). This is reading, not testing:
nothing below has been tried with our bot. Every item users can see needs the
maintainer's approval first.

Our library (python-telegram-bot 22.8) covers Bot API 10.0. Newer methods work
through `bot.do_api_request("methodName", api_kwargs={...})`.

## Ranked

| # | Feature | What it gives us | Goal metric | Cost |
| --- | --- | --- | --- | --- |
| 1 | Bot settings from code, 10.5 | Removes a manual step before `inline_share_v1` can start | non-self share clicks | one call |
| 2 | Ephemeral replies to buttons, 10.3 and 10.4 | A friend scrolls memes inside the chat where one was shared, without /start | new users per shared meme | medium, needs a probe |
| 3 | Guest mode, 10.0 | Anyone writes `@ffmemesbot` in any chat and the bot posts a meme there | new users from guest memes | small |
| 4 | Polls with pictures, 9.6 and 10.0 | "Which meme is funnier" posts in our channels | forwards in 24 h | small |
| 5 | Rich messages with media and buttons, 10.1 to 10.3 | A meme digest with a button to the bot; albums cannot have buttons | `sc_` clicks | small |
| 6 | Communities, 10.2 | Our channels and the bot listed together | new users from channels | no code |

### 1. Bot settings from code: start inline_share_v1

[`setMySettings`](https://core.telegram.org/bots/api#setmysettings) sets
`inline_feedback_share_denominator`. With 1 the bot hears about every meme sent
through inline mode, which is what the experiment logs as `sent_`. This replaces
the BotFather step in the [rollout checklist](../experiments/2026-12-10-inline-share.md).
Inline mode is already on for the production bot. Still to do: the check with two
real accounts, then the flag. Items 2 and 3 build on this test, so it goes first.

### 2. A feed inside the friend's chat

Today a friend who gets a shared meme has to open the bot and press /start to see
another one. A bot can now answer a button press with a message
[only that person sees](https://core.telegram.org/bots/api#ephemeral-messages-and-commands),
[in place of the original](https://core.telegram.org/bots/api#ephemeralmessageparameters).
So "more memes" could show the next meme right there. After about three memes the
button turns into a link to the bot, because only people who started the bot can
be messaged later.

- **Limits:** the reply must be sent within 15 seconds of the tap, delivery is not
  guaranteed, and the message can disappear after a while or an app restart.
- **Probe first, on a test bot:** does it work on a meme sent through inline mode,
  in a chat the bot is not in? Can the second tap edit the private message?
- **Fix first:** the webhook route reads `callback_query["message"]`. Buttons on
  inline messages have no `message`, so the request would fail and Telegram would
  send it again.
- **Test:** link button against in-chat button, split by (sharer, meme) as in
  `inline_share_v1`. Count new users who reach 5 reactions, not taps.

### 3. Guest mode

When someone mentions the bot in a chat it is not in, or replies to its message,
the bot may post [one reply](https://core.telegram.org/bots/features#guest-bots).
[`answerGuestQuery`](https://core.telegram.org/bots/api#answerguestquery) takes the
same object as inline mode, so `build_inline_share_result` can be reused with its
own link prefix.

- **Needed:** `supports_guest_queries` on (off now), and `guest_message` in the
  webhook's `allowed_updates`. The app does not set the webhook at startup, so
  this is a separate call.
- **Watch out:** the library treats a guest message as an ordinary message, so
  existing handlers can catch it. Route it first and do not store its text: it
  comes from other people's chats.
- **Main risk:** nobody knows they can do this. `friend_challenge` had 0 players.
  Drop it if fewer than 20 different people call the bot in 28 days.

### 4. Polls with pictures

Poll options can carry [photos and videos](https://core.telegram.org/bots/api#inputpolloptionmedia).
T7 learned to test formats rather than rankings, and this is a new format. Run it
as a duel against a normal post after `crosspost_source_proven_duel_v1` ends
(check on 2027-01-08), so the two tests do not mix.

### 5. Rich messages

One message can hold a [slideshow](https://core.telegram.org/bots/api#inputrichblockslideshow)
or a collage, text and [buttons](https://core.telegram.org/bots/api#inputrichblockbuttons).
Use it for a weekly digest in the channels, against the album. Check on a test
channel how it looks when forwarded and in older apps.

### 6. Communities

A [community](https://telegram.org/blog/communities-editor-invisible-messages) links
channels, groups and bots, and members see the other chats in it. The owner sets it
up in the app. Compare new users from channels for 28 days before and after.

## Looked at and not worth it now

- **HTML widgets (10.4).** A swipeable feed inside one message would be the best
  sharing format, but widgets only go to private chats with the bot and cannot be
  forwarded. Look again when Telegram lifts that.
- **Native reactions as likes.** The bot gets them only where it is an admin, so
  not in private chats. For channels we already collect them.
- **Stories.** Posting needs a connected personal account, not the bot.
- **Paid broadcast.** Needs 10,000 or 100,000 Stars (Telegram's pages disagree), and
  30 messages a second is enough for us.
- **Message drafts, topics in private chats, checklists, gifts, managed bots.** They
  do not help people share memes or come back.
