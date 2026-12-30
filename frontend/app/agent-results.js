'use client';

import { ChevronDown, SquareArrowOutUpRight } from 'lucide-react';

export function reportDate(value) {
  if (!value) return '';
  return new Intl.DateTimeFormat('en-IN', {
    day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
    timeZone: 'Asia/Kolkata', timeZoneName: 'short',
  }).format(new Date(value));
}

export function reportDay(value) {
  return new Intl.DateTimeFormat('en-IN', {
    day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Asia/Kolkata',
  }).format(new Date(value));
}

const citation = /[a-z0-9-]+#\d+/g;

function byArticle(passages) {
  const articles = new Map();
  for (const p of passages) articles.set(p.article_slug, [...(articles.get(p.article_slug) ?? []), p]);
  return articles;
}

// The articles an answer cites, in the order it first cites them. [1] is the same article in the text and in the list.
export function citedSources(results, reply = '') {
  const passages = new Map((results ?? []).flatMap(r => r.passages ?? []).map(p => [p.citation_id, p]));
  const ids = [...(reply.match(citation) ?? []), ...(results ?? []).flatMap(r => r.findings ?? []).flatMap(f => f.citations)];
  let cited = [...new Set(ids)].map(id => passages.get(id)).filter(Boolean);
  // A prepared summary carries no citations. It still comes from the article that was open.
  if (!cited.length && reply) cited = (results ?? []).filter(r => r.tool === 'read_open_article').flatMap(r => r.passages ?? []);
  const articles = byArticle(cited);
  return { passages, articles, numbers: new Map([...articles.keys()].map((slug, i) => [slug, i + 1])) };
}

function Citations({ passages, numbers, onOpen }) {
  return [...byArticle(passages)].sort(([a], [b]) => numbers.get(a) - numbers.get(b)).map(([slug, cited]) => {
    const label = `Source ${numbers.get(slug)}, ${cited[0].headline}`;
    return <button className="citation" type="button" key={slug} title={label} aria-label={label}
      onClick={() => onOpen(cited)}>[{numbers.get(slug)}]</button>;
  });
}

// Show an article's number once in a paragraph, at the last place the paragraph cites it.
function CitedParagraph({ text, sources, onOpen }) {
  const parts = text.split(/([a-z0-9-]+#\d+(?:[\s,;]*[a-z0-9-]+#\d+)*)/g);
  const cited = parts.map((part, i) => i % 2 ? part.match(citation).map(id => sources.passages.get(id)).filter(Boolean) : []);
  const all = byArticle([...new Set(cited.flat())]);
  const lastPlace = new Map(cited.flatMap((group, i) => group.map(p => [p.article_slug, i])));
  return parts.map((part, i) => i % 2
    ? <Citations key={i} passages={[...all].filter(([slug]) => lastPlace.get(slug) === i).flatMap(([, p]) => p)}
        numbers={sources.numbers} onOpen={onOpen} />
    : i < parts.length - 1 ? part.trimEnd() : part);
}

export function CitedReply({ reply, sources, onOpen }) {
  const plain = reply.replace(/\*\*/g, '')
    .replace(/[【\[]\s*([a-z0-9-]+#\d+(?:\s*[,;]\s*[a-z0-9-]+#\d+)*)\s*[】\]]/g, '$1');
  return <p className="cited-reply">{plain.split(/(\n+)/).map((text, i) => i % 2 ? text
    : <CitedParagraph key={i} text={text} sources={sources} onOpen={onOpen} />)}</p>;
}

const statusNames = { confirmed: 'confirmed', claimed: 'claimed, not confirmed', disputed: 'disputed', not_known: 'not known yet' };

// One paragraph can hold a confirmed fact beside a claim, so each keeps its own status and source.
export function Evidence({ passage }) {
  return <ul className="evidence">{(passage.evidence ?? []).map((row, i) => <li key={i}>
    Source: {row.speaker ? `${row.speaker}, ` : ''}{row.source} ({row.says && `${row.says}: `}{statusNames[row.status] ?? row.status})
  </li>)}</ul>;
}

const verdictNames = { not_covered: 'Not in our archive' };

// A website is named only when the archive has no report. It is never evidence for a verdict.
function Explanation({ finding, children }) {
  const links = new Map((finding.websites ?? []).map(site => [site.name, site.url]));
  if (!links.size) return <p>{finding.explanation}{children}</p>;
  const names = [...links.keys()].sort((a, b) => b.length - a.length).map(n => n.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  return <p>{finding.explanation.split(new RegExp(`(${names.join('|')})`, 'g')).map((part, i) =>
    links.has(part) ? <a key={i} href={links.get(part)} target="_blank" rel="noopener noreferrer">{part}</a> : part)}{children}</p>;
}

// One closed list for the whole answer. Only the icon is a link.
export function Sources({ sources, onOpen }) {
  if (!sources.articles.size) return null;
  return <details className="sources">
    <summary>Sources ({sources.articles.size})<ChevronDown size={14} aria-hidden="true" /></summary>
    <ol className="source-list">{[...sources.articles].map(([slug, [first, ...rest]]) => <li key={slug}>
      [{sources.numbers.get(slug)}] <em>{first.headline}</em>: <span className="source-date">{reportDay(first.published_at)} <button className="source-link" type="button" title="Open the article" aria-label={`Open the article: ${first.headline}`}
        onClick={() => onOpen([first, ...rest])}><SquareArrowOutUpRight size={13} aria-hidden="true" /></button></span>
    </li>)}</ol>
  </details>;
}

// One report can rest on several sources, and several reports on one. Say so when the two counts differ.
function sourceCount(sources, reports) {
  const count = `${sources} distinct underlying ${sources === 1 ? 'source' : 'sources'}`;
  return sources === reports ? count : `${count}, in ${reports} ${reports === 1 ? 'report' : 'reports'}`;
}

export function ToolResult({ result, sources = citedSources([result]), onOpen, onEvidence }) {
  // Reports that an answer only cites are in its list of sources instead.
  const stories = result.cards ?? (result.latest ? [result.latest]
    : result.listed || result.tool === 'what_changed' ? result.articles : null) ?? [];
  return <div className="tool-result">
    {result.text && <p>{result.text}</p>}
    {result.since && <small>Since {reportDate(result.since)}</small>}
    {result.choices && <ol>{Object.entries(result.choices).map(([slug, title]) => <li key={slug}>{title}</li>)}</ol>}
    {stories.map(article => <div className="result-story" key={article.slug}>
      <button className="text-button" onClick={() => onOpen(article.slug)}>{article.headline}</button>
      <small>{article.role} · {reportDate(article.published_at)}</small>
      {(result.cards || result.tool === 'what_changed' || result.show_summaries) && <p>{article.summary}</p>}
    </div>)}
    {result.findings?.map((finding, index) => {
      const cited = finding.citations.map(id => sources.passages.get(id)).filter(Boolean);
      return <section key={index} className="finding">
        <p><strong>Checking the claim:</strong> {finding.text}</p>
        <p><strong>{finding.kind} · {verdictNames[finding.verdict] ?? finding.verdict}</strong></p>
        <Explanation finding={finding}>{cited.length > 0 && <Citations passages={cited} numbers={sources.numbers} onOpen={onEvidence} />}</Explanation>
        {cited.length > 0 &&
          <small>{sourceCount(finding.sources.length, byArticle(cited).size)}</small>}
      </section>;
    })}
  </div>;
}

export function ToolTrace({ trace }) {
  if (!trace) return null;
  const steps = trace.tools.map(tool => {
    const count = tool.article_count;
    if (!Number.isInteger(count)) return tool.name;
    return `${tool.name} (${count} ${count === 1 ? 'article' : 'articles'})`;
  });
  return <details className="sources"><summary>Tools used<ChevronDown size={14} aria-hidden="true" /></summary>
    <small>{trace.model_calls} model {trace.model_calls === 1 ? 'call' : 'calls'} · {(trace.latency_ms / 1000).toFixed(1)} s</small>
    <p>{steps.join(' → ') || 'No agent tools needed'}</p>
  </details>;
}

