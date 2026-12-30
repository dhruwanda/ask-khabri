-- Fictional news for the tests only. Load after the _v3 tables and the topic list, into a disposable database.
-- Paragraph marks: "A" confirmed, "A~" claimed, "A!" disputed, "A?" not known.
-- Reading habits came after the first _v3 tables, so create the table here if it is missing.
CREATE TABLE IF NOT EXISTS ie_mock.reader_habits_v3 (
  reader_id text NOT NULL REFERENCES ie_mock.readers_v3 ON DELETE CASCADE,
  tag text NOT NULL,
  shown double precision NOT NULL DEFAULT 0 CHECK (shown >= 0),
  opened double precision NOT NULL DEFAULT 0 CHECK (opened >= 0),
  counted_month date NOT NULL DEFAULT date_trunc('month', now() AT TIME ZONE 'Asia/Kolkata')::date,
  enabled boolean NOT NULL DEFAULT true,
  PRIMARY KEY (reader_id, tag));
ALTER TABLE ie_mock.reader_habits_v3 ENABLE ROW LEVEL SECURITY;

INSERT INTO ie_mock.readers_v3 (reader_id,channel,reading_level,briefing_minutes,briefing_local_time)
VALUES ('demo-web','web','standard',5,'08:00');

CREATE FUNCTION ie_mock.add_sample(slug text, story text, title text, section text, role text, at text, priority int,
                                   headline text, tags jsonb, sources jsonb, paragraphs jsonb) RETURNS text LANGUAGE sql AS $$
  SELECT ie_mock.add_article_v3(jsonb_build_object(
    'slug',slug, 'story',story, 'role',role, 'at',at, 'event',left(at,10), 'pri',priority, 'h',headline, 'card',left(headline,80),
    'sub','A sample report for the tests.', 'desk','Civic', 'place','Nayanpur', 'tags',tags, 'src',sources, 'p',paragraphs,
    'sum',jsonb_build_array('Simple: '||headline, 'Standard: '||headline, 'Professional: '||headline),
    'q',(SELECT jsonb_agg(jsonb_build_array('Question '||n||' on '||slug||'?',1,'Simple answer.','Standard answer.','Professional answer.')) FROM generate_series(1,3) n)
  ) || CASE WHEN EXISTS (SELECT 1 FROM ie_mock.stories_v3 s WHERE s.slug=story) THEN '{}'
       ELSE jsonb_build_object('new_story',jsonb_build_array(title,section,'A sample story.')) END) $$;

SELECT ie_mock.add_sample('air-dirty-day','ring-road-air-dec-2026','Air quality in Nayanpur','Civic','opening','2026-12-05T18:00:00+05:30',3,
  'Ring Road air index reaches 278','["air-quality","traffic"]','{"A":["air-log-05","Monitoring office log, 5 December","dataset","2026-12-05T13:00:00+05:30"]}',
  '[["The noon index at the Ring Road monitor was 278.","A"],["The city announced traffic restrictions from the next day.","A"]]');
SELECT ie_mock.add_sample('air-wind','ring-road-air-dec-2026','','','update','2026-12-08T18:00:00+05:30',4,
  'Ring Road index falls to 172 as wind picks up','["air-quality","traffic"]',
  '{"A":["air-log-08","Monitoring office log, 8 December","dataset","2026-12-08T13:00:00+05:30"],"B":["city-spokesperson-08","City spokesperson","on_record","2026-12-08T15:00:00+05:30"]}',
  '[["The noon index fell from 278 to 172 between 5 and 8 December.","A"],["The city says its traffic restrictions worked.",{"s":"B~","by":"City spokesperson"}],["The office has not established whether wind or restrictions lowered the index.","A?"]]');
SELECT ie_mock.add_sample('air-context','ring-road-air-dec-2026','','','context','2026-12-09T09:00:00+05:30',2,
  'How the Ring Road monitor works','["air-quality"]','{"A":"air-log-05"}','[["The monitor records one reading an hour.","A"]]');
SELECT ie_mock.add_sample('airline-cuts','cloudbridge-cuts-dec-2026','Cloudbridge flight cuts','Business','opening','2026-12-06T12:00:00+05:30',3,
  'Cloudbridge suspends two services','["aviation"]','{"A":["cloudbridge-notice","Cloudbridge notice","document","2026-12-06T10:00:00+05:30"]}',
  '[["Cloudbridge suspended two flights, including Larkspur.","A"],["Passengers can choose a refund.","A"]]');
SELECT ie_mock.add_sample('airline-audit','cloudbridge-cuts-dec-2026','','','context','2026-12-07T12:00:00+05:30',2,
  'Auditor questions Cloudbridge cash reserves','["aviation","companies"]','{"A":["cloudbridge-auditor","Cloudbridge auditor","on_record","2026-12-07T10:00:00+05:30"]}',
  '[["The auditor says Cloudbridge may run short of cash.",{"s":"A~","by":"Cloudbridge auditor"}]]');
SELECT ie_mock.add_sample('airline-restart','cloudbridge-cuts-dec-2026','','','update','2026-12-10T12:00:00+05:30',3,
  'Cloudbridge restarts one route','["aviation"]','{"A":["airport-log-10","Airport arrivals log","observation","2026-12-10T10:00:00+05:30"]}',
  '[["A Cloudbridge flight landed at Larkspur on 10 December.","A"]]');
SELECT ie_mock.add_sample('funds-investigation','central-ward-funds-dec-2026','Nayanpur ward funds','Civic','opening','2026-12-04T12:00:00+05:30',5,
  'Central Ward allocated ₹12 crore for roads','["public-spending","roads"]','{"A":["funds-register","Civic fund register","document","2026-12-03T10:00:00+05:30"]}',
  '[["The register allocates ₹12 crore to Central Ward.","A"],["The register does not show what was paid.","A?"]]');
SELECT ie_mock.add_sample('funds-chart','central-ward-funds-dec-2026','','','companion','2026-12-04T13:00:00+05:30',2,
  'Ward allocations in one chart','["public-spending"]','{"A":"funds-register"}','[["The chart shows ₹12 crore for Central Ward.","A"]]');
SELECT ie_mock.add_sample('bridge-arrest-report','old-bridge-case-dec-2026','Old Bridge theft case','Law','opening','2026-12-02T12:00:00+05:30',3,
  'Old Bridge theft: contractor accused in Old Bridge complaint','["crime"]','{"A":["bridge-complaint","Police complaint","document","2026-12-02T10:00:00+05:30"]}',
  '[["The complaint accuses contractor Rao of stealing Old Bridge steel.",{"s":"A~","by":"Complainant"}]]');
SELECT ie_mock.add_sample('bridge-cleared','old-bridge-case-dec-2026','','','update','2026-12-11T12:00:00+05:30',3,
  'Court clears Rao','["crime","courts"]','{"A":["bridge-order","District court order","document","2026-12-11T10:00:00+05:30"]}',
  '[["The court found that Rao did not steal the steel.","A"]]');
SELECT ie_mock.add_sample('bollards-count','bollards-dec-2026','Riverbank bollards','Civic','opening','2026-12-03T12:00:00+05:30',2,
  'How many riverbank bollards are missing?','["local-services"]','{"A":["bollard-agency","Riverbank agency","on_record","2026-12-03T10:00:00+05:30"],"B":["bollard-survey","Volunteer survey","observation","2026-12-03T10:00:00+05:30"]}',
  '[["The agency counts 398 bollards and the survey 212.",{"s":"A!","says":"398 bollards"},{"s":"B!","says":"212 bollards"}]]');
SELECT ie_mock.add_sample('train-timings','nayanpur-train-dec-2026','Nayanpur train timings','Transport','opening','2026-12-07T09:00:00+05:30',2,
  'Morning train to leave earlier','["railways"]','{"A":["rail-notice","Railway notice","document","2026-12-07T08:00:00+05:30"]}','[["The morning train will leave at 6.10 am.","A"]]');
SELECT ie_mock.add_sample('chess-final','school-chess-dec-2026','School chess final','Sport','opening','2026-12-08T09:00:00+05:30',1,
  'Nayanpur school wins chess final','["chess"]','{"A":["chess-scores","Match scoresheet","document","2026-12-08T08:00:00+05:30"]}','[["The school won the final by one point.","A"]]');
