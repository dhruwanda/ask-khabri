-- Removes only the update added by publish_air_update.sql, so the demo can be shown again.
-- Supabase warns that this deletes data. It touches this one invented article and its invented source.
DELETE FROM ie_mock.articles_v3 WHERE slug = 'delhi-mobile-vans-check-air';
DELETE FROM ie_mock.sources_v3 WHERE slug = 'demo-delhi-mobile-air-vans';

SELECT count(*) AS demo_updates_left FROM ie_mock.articles_v3 WHERE slug = 'delhi-mobile-vans-check-air';
