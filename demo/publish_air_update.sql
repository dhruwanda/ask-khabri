-- Publishes one new update to "Delhi's winter air", for showing how a followed story changes.
-- The update is invented for the demonstration and is stored as a demo record.
-- 1. In the app, follow "Delhi's winter air" and open "Stories you follow" once.
-- 2. Paste this whole file into the Supabase SQL editor and press Run.
-- 3. Keep the app open. It looks for new reports once a minute.
-- Running it again changes nothing. To repeat the demo, run undo_air_update.sql first.
WITH clock AS (SELECT transaction_timestamp() AS published)
SELECT ie_mock.add_article_v3(jsonb_build_object(
    'at', to_char(published AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'),
    'event', (published AT TIME ZONE 'Asia/Kolkata')::date,
    'src', jsonb_build_object(
        'A', jsonb_build_array('demo-delhi-mobile-air-vans', 'Delhi environment department notice (demo)', 'document',
                               (published AT TIME ZONE 'Asia/Kolkata')::date, 'Invented for the live demonstration'),
        'B', 'delhi-environment-department-27-dec-2026',
        'C', 'general-background')
) || $article${
  "slug": "delhi-mobile-vans-check-air", "story": "delhi-air-nov-2026", "role": "update", "pri": 2,
  "desk": "Delhi", "place": "New Delhi", "tags": ["air-quality", "delhi"],
  "h": "Delhi to use mobile vans to check air in areas far from monitoring stations",
  "card": "Mobile vans to check Delhi's air between stations",
  "sub": "Vans will stop near schools, markets and busy junctions; no date yet for the first readings",
  "sum": [
    "Vans will check the air in parts of Delhi that have no monitoring station nearby. They will stop near schools and markets.",
    "Delhi will use mobile vans to measure air quality in areas far from its fixed monitoring stations. They will stop near schools, markets and busy junctions. No date has been given for the first readings.",
    "Mobile vans will supplement Delhi's fixed monitoring stations to locate pollution hotspots that the city average hides. Their readings will be published separately and will not trigger curbs under the graded plan."
  ],
  "p": [
    ["Delhi will use mobile vans to measure air quality in areas that are far from its fixed monitoring stations, according to a notice from the environment department.", "A"],
    ["The vans will stop near schools, markets and busy junctions. They will take readings in the morning and in the evening, when traffic is heaviest.", "A"],
    ["The aim is to find small areas where the air is much worse than the city average suggests.", "A"],
    ["That gap can be wide. On 27 December, the city's air quality index was 312, while the Sonia Vihar and Sirifort stations were at 386.", "B"],
    ["The city's daily index will still come from the fixed stations. Readings from the vans will be published separately.", "A"],
    ["The vans will not decide when pollution curbs begin or end. Those steps follow the city's index and the weather forecast, under a graded plan that covers Delhi and its neighbouring cities.",
      {"s": "A", "says": "The vans will not decide curbs"}, {"s": "C", "says": "How the graded plan works"}],
    ["The notice does not say how many vans will be used or when the first readings will be released.", "A?"]
  ],
  "q": [
    ["Where will the vans stop?", 2, "Near schools, markets and busy junctions.", "They will stop near schools, markets and busy junctions, with readings in the morning and evening."],
    ["Will the vans' readings lead to new curbs?", 6, "No. Curbs still depend on the city's index and the forecast."],
    ["When will the first readings be released?", 7, "That is not known yet.", "The notice gives no date, and does not say how many vans will be used."]
  ]
}$article$::jsonb)
FROM clock
WHERE NOT EXISTS (SELECT 1 FROM ie_mock.articles_v3 WHERE slug = 'delhi-mobile-vans-check-air');

-- Prepare the update for search by meaning. If that service is down, the update still goes out and is found by its words.
DO $$
BEGIN
    FOR batch IN 1..5 LOOP
        EXIT WHEN ie_mock.fill_meanings_v3(4) = 0;
    END LOOP;
EXCEPTION WHEN OTHERS THEN
    RAISE NOTICE 'Search by meaning was not updated: %', SQLERRM;
END $$;

SELECT s.title AS story, a.card_headline AS newest_update,
       to_char(a.published_at AT TIME ZONE 'Asia/Kolkata', 'DD Mon YYYY, HH24:MI "IST"') AS published
FROM ie_mock.articles_v3 a JOIN ie_mock.stories_v3 s ON s.slug = a.story_slug
WHERE a.slug = 'delhi-mobile-vans-check-air';
