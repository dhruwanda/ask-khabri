'use client';

export function reportDate(value) {
  if (!value) return '';
  return new Intl.DateTimeFormat('en-IN', {
    day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
    timeZone: 'Asia/Kolkata', timeZoneName: 'short',
  }).format(new Date(value));
}

export function CitedReply({ message, onOpen }) {
  const sources = new Map((message.results ?? []).flatMap(r => r.passages ?? []).map(p => [p.citation_id, p]));
  const numbers = new Map();
  // Keep ids for opening the correct passage, even when two articles both cite passage 1.
  const plain = message.reply.replace(/\*\*/g, '')
    .replace(/[【\[]\s*([a-z0-9-]+#\d+(?:\s*[,;]\s*[a-z0-9-]+#\d+)*)\s*[】\]]/g, '$1')
    .replace(/\s+([,.!?])/g, '$1');
  return <p className="cited-reply">{plain.split(/([a-z0-9-]+#\d+)/g).map((part, i) => {
    if (i % 2 === 0) return part;
    const passage = sources.get(part);
    if (!passage) return null;
    if (!numbers.has(part)) numbers.set(part, numbers.size + 1);
    const number = numbers.get(part);
    const label = 'Source ' + number + ', ' + passage.headline + ', passage ' + passage.position;
    return <button className="citation" type="button" key={i} title={label} aria-label={label}
      onClick={() => onOpen(passage)}>[{number}]</button>;
  })}</p>;
}

const statusNames = { confirmed: 'Confirmed', claimed: 'Claimed', disputed: 'Disputed', not_known: 'Not known yet' };

// One passage can hold a confirmed fact beside a claim, so each keeps its own status and source.
export function Evidence({ passage }) {
  return <ul className="evidence">{(passage.evidence ?? []).map((row, i) => <li key={i}>
    <strong>{statusNames[row.status] ?? row.status}</strong>{row.says && `: ${row.says}`} · {row.speaker ? `${row.speaker}, ` : ''}{row.source}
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

function PassageLink({ passage, onOpen }) {
  return <button className="text-button source-link" onClick={() => onOpen(passage)}>
    {passage.headline} · passage {passage.position} · {passage.source_label} · {reportDate(passage.published_at)}
  </button>;
}

export function ToolResult({ result, onOpen, onEvidence }) {
  const passages = result.passages ?? [];
  return <div className="tool-result">
    {result.text && <p>{result.text}</p>}
    {result.since && <small>Since {reportDate(result.since)}</small>}
    {result.choices && <ol>{Object.entries(result.choices).map(([slug, title]) => <li key={slug}>{title}</li>)}</ol>}
    {(result.cards ?? result.articles ?? []).map(article => <div className="result-story" key={article.slug}>
      <button className="text-button" onClick={() => onOpen(article.slug)}>{article.headline}</button>
      <small>{article.role} · {reportDate(article.published_at)}</small>
      {(result.cards || result.tool === 'what_changed' || result.show_summaries) && <p>{article.summary}</p>}
    </div>)}
    {result.findings?.map((finding, index) => <section key={index} className="finding">
      <small>{finding.kind} · {verdictNames[finding.verdict] ?? finding.verdict}</small>
      <h3>{finding.text}</h3>
      <Explanation finding={finding} />
      {finding.citations.map(id => {
        const passage = passages.find(p => p.citation_id === id);
        return passage && <PassageLink key={id} passage={passage} onOpen={onEvidence} />;
      })}
      {finding.sources.length > 0 && <small>{finding.sources.length} distinct underlying {finding.sources.length === 1 ? 'source' : 'sources'}</small>}
    </section>)}
    {!result.findings && passages.length > 0 && <details className="sources">
      <summary>Supporting passages ({passages.length})</summary>
      {passages.map(p => <PassageLink key={p.citation_id} passage={p} onOpen={onEvidence} />)}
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

