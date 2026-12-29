-- For the earlier tables only. The app now reads the _v3 tables, so this no longer changes what readers see.
-- Run once in a private copy of the mock archive, after the demo reader follows air-quality.
-- The single slug makes rerunning this script safe. A fresh copy can repeat the demo.
WITH reporting AS (
    SELECT 'The mock monitoring office has approved a traffic counter at Ring Road. Its first count is still pending.' AS summary,
           transaction_timestamp() AS published
)
SELECT ie_mock.add_article(jsonb_build_object(
    'slug','air-traffic-counter', 'story_slug','air-quality', 'role','update', 'editorial_priority',1,
    'archive_headline','Nayanpur approves a traffic counter beside the Ring Road monitor',
    'card_headline','Traffic counter approved for Ring Road',
    'subheadline','The new instrument could help compare traffic and air readings once counts begin.',
    'byline','Mock News Desk', 'desk','Civic', 'dateline','Nayanpur',
    'event_on',(published AT TIME ZONE 'Asia/Kolkata')::date, 'published_at',published,
    'tags',jsonb_build_array('air-quality','traffic'),
    'summaries',jsonb_build_object('plain',summary,'normal',summary,'complex',summary),
    'passages',jsonb_build_array(
        jsonb_build_object('text',summary,'source_slug','air-counter-notice','source_label','Mock monitoring office notice','source_type','document'),
        jsonb_build_object('text','The notice provides no traffic counts and does not attribute the earlier fall in the air index to traffic restrictions.')
    ),
    'questions',jsonb_build_array(
        jsonb_build_object('question','What changed?', 'evidence_position',1,
            'answers',jsonb_build_object('plain',summary,'normal',summary,'complex',summary)),
        jsonb_build_object('question','Are there any new counts?', 'evidence_position',2,
            'answers',jsonb_build_object('plain','The first count is pending.','normal','The first count is pending.','complex','The first count is pending.')),
        jsonb_build_object('question','Does this explain the earlier fall?', 'evidence_position',2,
            'answers',jsonb_build_object('plain','The notice leaves the cause open.','normal','The notice leaves the cause open.','complex','The notice leaves the cause open.'))
    )
))
FROM reporting WHERE NOT EXISTS (SELECT 1 FROM ie_mock.articles WHERE slug='air-traffic-counter');

