-- Search by meaning for the tests. Load after sample_news.sql. Needs the pgvector extension
-- (on Ubuntu: apt-get install postgresql-16-pgvector). Without this file the app searches by words alone.
-- A stand-in for the real model: each group of related words points in its own direction, and any
-- other text points somewhere of its own.
CREATE SCHEMA IF NOT EXISTS extensions;
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;
CREATE TABLE ie_mock.article_meanings_v3 (article_slug text NOT NULL REFERENCES ie_mock.articles_v3 ON DELETE CASCADE,
  kind text NOT NULL, position smallint NOT NULL, meaning extensions.vector(384) NOT NULL, PRIMARY KEY (article_slug,kind,position));
CREATE FUNCTION ie_mock.text_meanings_v3(texts text[], wait_ms integer DEFAULT 2500)
RETURNS TABLE (n bigint, meaning extensions.vector(384)) LANGUAGE plpgsql AS $$
BEGIN
  IF array_to_string(texts,' ') ILIKE '%outage%' THEN RAISE EXCEPTION 'meaning-v3 answered 546'; END IF;
  RETURN QUERY SELECT t.ordinality, (SELECT array_agg(CASE WHEN d=9+abs(hashtext(t.value))%370 THEN 0.05
      WHEN d=2 AND t.value ~* 'smog|index|ring road|breath' THEN 1 WHEN d=3 AND t.value ~* 'cloudbridge|flight|plane|flying' THEN 1
      WHEN d=4 AND t.value ~* 'refund|money back' THEN 1 WHEN d=5 AND t.value ~* 'register|crore' THEN 1
      WHEN d=6 AND t.value ~* 'steel|theft|rao' THEN 1 WHEN d=7 AND t.value ~* 'bollard' THEN 1 WHEN d=8 AND t.value ~* 'train' THEN 1
      ELSE 0 END::real ORDER BY d) FROM generate_series(1,384) d)::extensions.vector(384)
    FROM unnest(texts) WITH ORDINALITY t(value, ordinality);
END $$;
INSERT INTO ie_mock.article_meanings_v3
SELECT t.article_slug, t.kind, t.position, v.meaning FROM (
  SELECT slug AS article_slug, 'summary' AS kind, 1 AS position, archive_headline AS content FROM ie_mock.articles_v3
  UNION ALL SELECT article_slug, 'passage', position, passage FROM ie_mock.article_passages_v3) t,
  LATERAL ie_mock.text_meanings_v3(ARRAY[t.content]) v;
