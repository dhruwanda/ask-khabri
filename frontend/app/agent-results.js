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
  return <p>{message.reply.split(/([a-z0-9-]+#\d+)/g).map((part, i) => sources.has(part)
    ? <button className="text-button" key={i} onClick={() => onOpen(sources.get(part))}>{part}</button>
    : part)}</p>;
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
      <small>{finding.kind} · {finding.verdict}</small>
      <h3>{finding.text}</h3>
      <p>{finding.explanation}</p>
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
  return <details className="sources"><summary>Tools used</summary>
    <small>{trace.model_calls} model {trace.model_calls === 1 ? 'call' : 'calls'} · {(trace.latency_ms / 1000).toFixed(1)} s</small>
    <p>{trace.tools.map(t => t.name).join(' → ') || 'No agent tools needed'}</p>
  </details>;
}

