-- inflow_ru_bot_name_v1: weekly signups by acquisition channel and app language.
-- Weeks start on Thursday (same as `python scripts/ff.py metrics`). Counts only.
SELECT date '2026-11-05' + 7 * ((n.signup_at::date - date '2026-11-05') / 7) AS week,
    COUNT(*) FILTER (WHERE n.acquisition_channel = 'organic' AND t.language_code LIKE 'ru%') AS organic_ru,
    COUNT(*) FILTER (WHERE n.acquisition_channel = 'organic' AND t.language_code LIKE 'ru%' AND n.reached_5_reactions) AS organic_ru_r5,
    COUNT(*) FILTER (WHERE n.acquisition_channel = 'organic' AND t.language_code LIKE 'ru%' AND n.blocked_within_24h) AS organic_ru_blocked_24h,
    COUNT(*) FILTER (WHERE n.acquisition_channel = 'organic' AND coalesce(t.language_code, '') NOT LIKE 'ru%') AS organic_other,
    COUNT(*) AS all_signups,
    COUNT(*) FILTER (WHERE n.reached_5_reactions) AS all_r5
FROM v_new_user n
LEFT JOIN user_tg t ON t.id = n.user_id
WHERE n.segment <> 'excluded' AND n.signup_at >= '2026-11-05'
GROUP BY 1 ORDER BY 1;
