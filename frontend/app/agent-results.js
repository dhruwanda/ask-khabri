'use client';

import { SquareArrowOutUpRight } from 'lucide-react';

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

// Number each article once, in the order the reply cites it, so [1] means the same article in the text and the list.
export function sourceNumbers(results, reply = '') {
  const passages = (results ?? []).flatMap(r => r.passages ?? []);
  const articles = new Map(passages.map(p => [p.citation_id, p.article_slug]));
  const cited = (reply.match(/[a-z0-9-]+#\d+/g) ?? []).map(id => articles.get(id)).filter(Boolean);
  return new Map([...new Set([...cited, ...articles.values()])].map((slug, i) => [slug, i + 1]));
}

export function CitedReply({ message, numbers, onOpen }) {
  const sources = new Map((message.results ?? []).flatMap(r => r.passages ?? []).map(p => [p.citation_id, p]));
  // Keep ids for opening the correct paragraph, since an article can be cited for more than one.
  const plain = message.reply.replace(/\*\*/g, '')
    .replace(/[【\[]\s*([a-z0-9-]+#\d+(?:\s*[,;]\s*[a-z0-9-]+#\d+)*)\s*[】\]]/g, '$1')
    .replace(/\s+([,.!?])/g, '$1');
  return <p className="cited-reply">{plain.split(/([a-z0-9-]+#\d+)/g).map((part, i) => {
    if (i % 2 === 0) return part;
    const passage = sources.get(part);
    if (!passage) return null;
    const number = numbers.get(passage.article_slug);
    const label = 'Source ' + number + ', ' + passage.headline;
    return <button className="citation" type="button" key={i} title={label} aria-label={label}
      onClick={() => onOpen([passage])}>[{number}]</button>;
  })}</p>;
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
function Explanation({ finding }) {
  const links = new Map((finding.websites ?? []).map(site => [site.name, site.url]));
  if (!links.size) return <p>{finding.explanation}</p>;
  const names = [...links.keys()].sort((a, b) => b.length - a.length).map(n => n.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  return <p>{finding.explanation.split(new RegExp(`(${names.join('|')})`, 'g')).map((part, i) =>
    links.has(part) ? <a key={i} href={links.get(part)} target="_blank" rel="noopener noreferrer">{part}</a> : part)}</p>;
}

function SourceLinks({ passages, numbers, onOpen }) {
  const articles = new Map(passages.map(p => [p.article_slug, passages.filter(q => q.article_slug === p.article_slug)]));
  const inOrder = [...articles].sort(([a], [b]) => numbers.get(a) - numbers.get(b));
  return <ul className="source-links">{inOrder.map(([slug, cited]) => <li key={slug}>
    <button className="text-button source-link" type="button" title={cited[0].headline} onClick={() => onOpen(cited)}>
      [{numbers.get(slug)}] Reporting on {reportDay(cited[0].published_at)}
      <SquareArrowOutUpRight size={12} aria-hidden="true" />
    </button>
  </li>)}</ul>;
}

// One report can rest on several sources, and several reports on one. Say so when the two counts differ.
function sourceCount(sources, reports) {
  const count = `${sources} distinct underlying ${sources === 1 ? 'source' : 'sources'}`;
  return sources === reports ? `${count}:` : `${count}, in ${reports} ${reports === 1 ? 'report' : 'reports'}:`;
}

export function ToolResult({ result, numbers = sourceNumbers([result]), onOpen, onEvidence }) {
  const passages = result.passages ?? [];
  const reports = new Set(passages.map(p => p.article_slug)).size;
  return <div className="tool-result">
    {result.text && <p>{result.text}</p>}
    {result.since && <small>Since {reportDate(result.since)}</small>}
    {result.choices && <ol>{Object.entries(result.choices).map(([slug, title]) => <li key={slug}>{title}</li>)}</ol>}
    {(result.cards ?? (result.latest ? [result.latest] : result.articles) ?? []).map(article => <div className="result-story" key={article.slug}>
      <button className="text-button" onClick={() => onOpen(article.slug)}>{article.headline}</button>
      <small>{article.role} · {reportDate(article.published_at)}</small>
      {(result.cards || result.tool === 'what_changed' || result.show_summaries) && <p>{article.summary}</p>}
    </div>)}
    {result.findings?.map((finding, index) => {
      const cited = passages.filter(p => finding.citations.includes(p.citation_id));
      return <section key={index} className="finding">
        <p><strong>Checking the claim:</strong> {finding.text}</p>
        <p><strong>{finding.kind} · {verdictNames[finding.verdict] ?? finding.verdict}</strong></p>
        <Explanation finding={finding} />
        {cited.length > 0 && <>
          <p>{sourceCount(finding.sources.length, new Set(cited.map(p => p.article_slug)).size)}</p>
          <SourceLinks passages={cited} numbers={numbers} onOpen={onEvidence} />
        </>}
      </section>;
    })}
    {!result.findings && passages.length > 0 && <details className="sources">
      <summary>Sources ({reports})</summary>
      <SourceLinks passages={passages} numbers={numbers} onOpen={onEvidence} />
    </details>}
  </div>;
}

export function ToolTrace({ trace }) {
  if (!trace) return null;
  const steps = trace.tools.map(tool => {
    const count = tool.article_count;
    if (!Number.isInteger(count)) return tool.name;
    return `${tool.name} (${count} ${count === 1 ? 'article' : 'articles'})`;
  });
  return <details className="sources"><summary>Tools used</summary>
    <small>{trace.model_calls} model {trace.model_calls === 1 ? 'call' : 'calls'} · {(trace.latency_ms / 1000).toFixed(1)} s</small>
    <p>{steps.join(' → ') || 'No agent tools needed'}</p>
  </details>;
}

