# Notes on tables in `src/database.py`

- `meme_source_candidate`: channels seen forwarded into tracked sources, waiting for a moderator
  to promote them into `meme_source`. Never enabled automatically; the Telegram ETL fills it
  (`discover_source_candidates_from_telegram_posts`).
- `meme_raw_telegram.forwards` comes from the Telethon read at about 20-48 h (crossposting stats
  flow); `views` is overwritten then too.
- `user_meme_reaction_merged` rows are what the bot actually delivered before dedup
  moved them off `user_meme_reaction`. The original meme is `meme.duplicate_of`. Do not sum the
  two tables: dedup already copied these deliveries onto the original's live rows.
- `crossposting_decision_log.candidates` JSONB: list of `{meme_id, source_id, rank, nlikes,
  ndislikes, raw_impr_rank, age_days, nmemes_sent, invited_count, pre_inbot_share_clicks,
  pre_inbot_share_click_users, caption_present, src_signal, src_quality_mult, lr_factor,
  impr_factor, age_factor, caption_factor, sent_factor, invited_boost, final_score}`. Rows of
  `model_topN_v1` / `score_topN_v1` (NULL before 2026-11-27) also carry `policy_rank`,
  `propensity`, `model_pred` and the model inputs.
- `recommendation_batch`: one row per queue refill (stage = maturity stage or `low_sent`) or push
  (`push_15m`, `push_24h`, ...). `items` is `[[meme_id, engine, nlikes at that moment], ...]` in
  queue order. There is no retention job, about 1 MB a day; delete old rows if the table outgrows
  its use.
- `user_action` has no foreign key: the first `/start` is logged before the user row exists.
- `sec_to_react` is a median; 99999 means no data.
- The meme columns copied onto `meme_stats` are kept equal by database triggers.
- `message_tg.sender_chat_id` is the channel when posted as a channel (user id 777000 case).
