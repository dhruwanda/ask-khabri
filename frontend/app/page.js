'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowLeft, ArrowRight, ArrowUp, Bookmark, Bot, ChevronDown, CircleCheck, CirclePlay,
  Compass, House, LayoutGrid, Plus, ShieldCheck, SlidersHorizontal, UserRound,
} from 'lucide-react';
import { defaultPreferences, findArticle } from './news';

const tabs = [
  ['Home', House], ['Media', CirclePlay], ['Discover', Compass], ['Sections', LayoutGrid], ['Profile', UserRound],
];
const primaryTopics = ['India', 'Delhi', 'Economy', 'Civic', 'Sport', 'Science'];
const extraTopics = ['World', 'Politics', 'Technology', 'Health', 'Climate', 'Education', 'Culture', 'Business', 'Law', 'Transport'];
const localKey = 'ask-khabri-preview-v1';

function usePrompt(options, paused) {
  const [frame, setFrame] = useState(() => ({ index: 0, length: options[0].text.length, deleting: false }));
  const [reducedMotion, setReducedMotion] = useState(false);
  useEffect(() => {
    const media = window.matchMedia('(prefers-reduced-motion: reduce)');
    const update = () => setReducedMotion(media.matches);
    update();
    media.addEventListener('change', update);
    return () => media.removeEventListener('change', update);
  }, []);
  const active = options[frame.index % options.length].text;
  useEffect(() => {
    if (paused || reducedMotion) return;
    const { index, length, deleting } = frame;
    const filled = length >= active.length;
    const delay = deleting ? (length === 0 ? 290 : 23) : (filled ? 2550 : 45);
    const timer = window.setTimeout(() => {
      if (deleting) {
        setFrame(length === 0
          ? { index: (index + 1) % options.length, length: 0, deleting: false }
          : { ...frame, length: length - 1 });
      } else {
        setFrame(filled ? { ...frame, deleting: true } : { ...frame, length: length + 1 });
      }
    }, delay);
    return () => window.clearTimeout(timer);
  }, [active, frame, options.length, paused, reducedMotion]);
  return { active, visible: reducedMotion || paused ? active : active.slice(0, frame.length), reducedMotion };
}

function Composer({ onSend, options }) {
  const [draft, setDraft] = useState('');
  const [focused, setFocused] = useState(false);
  const input = useRef(null);
  const prompt = usePrompt(options, focused || Boolean(draft));

  function submit(event) {
    event.preventDefault();
    const question = draft.trim();
    if (!question) return;
    onSend(question);
    setDraft('');
  }

  return (
    <form className="composer" onSubmit={submit}>
      <div className="composer-body">
        <label className="sr-only" htmlFor="ask-khabri-input">Ask a question</label>
        <input id="ask-khabri-input" ref={input} value={draft} onChange={(event) => setDraft(event.target.value)}
          onFocus={() => setFocused(true)} onBlur={() => setFocused(false)} autoComplete="off"
          placeholder={focused ? 'Ask a question…' : ''} />
        {!draft && !focused && (
          <button className="composer-prompt" type="button" aria-label={`Use suggestion: ${prompt.active}`}
            onClick={() => { setDraft(prompt.active); input.current?.focus(); }}>
            <span aria-hidden="true">{prompt.visible}</span>
            {!prompt.reducedMotion && <span className="cursor" aria-hidden="true" />}
          </button>
        )}
        <button className="send" type="submit" aria-label="Send question" disabled={!draft.trim()}><ArrowUp size={18} /></button>
      </div>
    </form>
  );
}

function BriefingLimit({ label, unit, value, active, max, onChoose }) {
  const custom = typeof value === 'string';
  return (
    <fieldset className="briefing-limit">
      <legend>{label}</legend>
      <div className="choices">
        {[5, 10, 15].map((preset) => <button className="chip" key={preset} type="button"
          aria-pressed={active && value === preset} onClick={() => onChoose(preset)}>
          {preset}{unit && ` ${unit}`}
        </button>)}
        <input className="custom-limit" type="number" inputMode="numeric" placeholder="Custom"
          aria-label={`Custom ${unit ? 'reading time in minutes' : 'story count'}`}
          data-active={active && custom}
          min={active && custom ? 1 : undefined} max={active && custom ? max : undefined}
          step={active ? 1 : 'any'} required={active && custom} value={custom ? value : ''}
          onChange={(event) => onChoose(event.target.value)} />
      </div>
    </fieldset>
  );
}

function Preferences({ current, onSave, onCancel }) {
  const [draft, setDraft] = useState(() => ({
    ...defaultPreferences, ...current,
    level: current?.level === 'Technical' ? 'Professional' : current?.level ?? defaultPreferences.level,
  }));
  const [expanded, setExpanded] = useState(false);
  const set = (key, value) => setDraft((old) => ({ ...old, [key]: value }));
  const setLimit = (lengthMode, key, value) => setDraft((old) => ({ ...old, lengthMode, [key]: value }));
  const toggle = (topic) => set('topics', draft.topics.includes(topic)
    ? draft.topics.filter((item) => item !== topic) : [...draft.topics, topic]);
  const topicChip = (topic) => <button className="chip" key={topic} type="button"
    aria-pressed={draft.topics.includes(topic)} onClick={() => toggle(topic)}>{topic}</button>;

  return (
    <form className="setup" onSubmit={(event) => { event.preventDefault(); onSave(draft); }}>
      <h1>{current ? 'Briefing preferences' : 'Set up your briefing.'}</h1>
      <p className="intro-copy">{current ? 'Update what Khabri keeps in mind.' : 'Choose your topics and how much you want to read.'}</p>
      <fieldset>
        <legend>Topics you care about</legend>
        <div className="choices">
          {primaryTopics.map(topicChip)}
          <button className="more-topics" type="button" aria-expanded={expanded}
            aria-controls="extra-topics" onClick={() => setExpanded(!expanded)}>
            {expanded ? 'Fewer topics' : 'More topics'} <ChevronDown size={14} />
          </button>
        </div>
        <div className="choices extra-topics" id="extra-topics" hidden={!expanded}>
          {extraTopics.map(topicChip)}
        </div>
      </fieldset>
      <div className="setup-grid briefing-limits" aria-label="Briefing length">
        <BriefingLimit label="Reading time" unit="min" value={draft.minutes} active={draft.lengthMode === 'time'}
          max={60} onChoose={(value) => setLimit('time', 'minutes', value)} />
        <span className="limit-or" aria-hidden="true">or</span>
        <BriefingLimit label="Read top stories" value={draft.storyCount} active={draft.lengthMode === 'stories'}
          max={50} onChoose={(value) => setLimit('stories', 'storyCount', value)} />
      </div>
      <div className="setup-grid">
        <div className="form-select">
          <label htmlFor="read-level">Reading level</label>
          <select id="read-level" value={draft.level} onChange={(event) => set('level', event.target.value)}>
            {['Plain', 'Standard', 'Professional'].map((level) => <option key={level}>{level}</option>)}
          </select>
        </div>
        <div className="form-select">
          <label htmlFor="delivery-time">Schedule briefing</label>
          <input id="delivery-time" type="time" required value={draft.time} onChange={(event) => set('time', event.target.value)} />
        </div>
      </div>
      <div className="setup-actions">
        {current && <button className="text-button" type="button" onClick={onCancel}>Cancel</button>}
        <button className="primary" type="submit">{current ? 'Save preferences' : 'Create my briefing'} <ArrowRight size={17} /></button>
      </div>
    </form>
  );
}

function StoryRow({ article, onOpen, update = false }) {
  return (
    <button className="story-row" onClick={() => onOpen(article.slug, update)}>
      <span className="story-row-copy">
        <span className="kicker">{update ? 'Update on a story you follow' : article.section}</span>
        <span className="row-title">{article.headline}</span>
        <span className="row-summary">{article.summary}</span>
      </span>
      <ArrowRight size={17} aria-hidden="true" />
    </button>
  );
}

export default function Home() {
  const [preferences, setPreferences] = useState(null);
  const [follows, setFollows] = useState(null);
  const [edition, setEdition] = useState(null);
  const [archiveError, setArchiveError] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [restored, setRestored] = useState(false);
  const [screen, setScreen] = useState({ view: 'chat' });
  const [messages, setMessages] = useState([]);
  const [claim, setClaim] = useState('');
  const [fileName, setFileName] = useState('');
  const [check, setCheck] = useState(null);
  const region = useRef(null);

  useEffect(() => {
    try {
      const saved = JSON.parse(window.localStorage.getItem(localKey) || '{}');
      setPreferences(saved.preferences ?? null);
      if (saved.following && !Array.isArray(saved.following)) setFollows(saved.following);
    } catch {}
    setRestored(true);
  }, []);
  useEffect(() => {
    if (restored) {
      try { window.localStorage.setItem(localKey, JSON.stringify({ preferences, following: follows })); } catch {}
    }
  }, [preferences, follows, restored]);
  useEffect(() => {
    if (region.current) region.current.scrollTop = 0;
  }, [screen, preferences]);
  useEffect(() => {
    if (messages.length && region.current) region.current.scrollTop = region.current.scrollHeight;
  }, [messages]);

  useEffect(() => {
    if (!restored) return;
    const controller = new AbortController();
    setArchiveError('');
    const { topics, level, lengthMode, minutes, storyCount } = preferences ?? defaultPreferences;
    const limit = lengthMode === 'stories' ? { story_count: Number(storyCount) } : { minutes: Number(minutes) };
    fetch('/api/archive', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ topics, level, ...limit, following: follows }),
      signal: controller.signal,
    }).then(async (response) => {
      if (!response.ok) throw new Error('Couldn’t reach the archive.');
      setEdition(await response.json());
    }).catch((error) => {
      if (error.name !== 'AbortError') setArchiveError('The archive is unavailable. Try again.');
    });
    return () => controller.abort();
  }, [restored, preferences, follows, refresh]);

  const catalogue = edition?.archive ?? [];
  const brief = edition?.cards ?? [];
  const following = follows ?? edition?.following ?? {};
  const followedStories = Object.keys(following).map((slug) => {
    const reports = catalogue.filter((article) => article.story_slug === slug);
    const latest = reports.find((article) => ['update', 'correction'].includes(article.role));
    const cutoff = following[slug] ?? edition?.last_visit_at;
    return { slug, reports, latest, unread: latest && cutoff && Date.parse(latest.published_at) > Date.parse(cutoff) };
  });
  const followedUpdates = followedStories.filter((story) => story.unread)
    .sort((first, second) => Date.parse(second.latest.published_at) - Date.parse(first.latest.published_at));
  const orderedSuggestions = useMemo(() => {
    const prompts = (edition?.cards ?? []).slice(0, 5).map((article) => article.questions?.[0]?.question).filter(Boolean);
    return (prompts.length ? [...new Set(prompts)] : ['Ask about a story in the archive']).map((text) => ({ text }));
  }, [edition]);

  const go = (view, extra = {}) => setScreen({ view, ...extra });
  const openChat = () => go('chat');
  const openStory = (id, update = false) => {
    const article = catalogue.find((item) => item.slug === id);
    if (update && article && Object.hasOwn(following, article.story_slug)) {
      const seen = Math.max(Date.parse(article.published_at), Date.parse(following[article.story_slug]) || 0);
      setFollows({ ...following, [article.story_slug]: new Date(seen).toISOString() });
    }
    go('article', { id, update, previous: screen });
  };

  function toggleFollow(slug) {
    const next = { ...following };
    if (Object.hasOwn(next, slug)) delete next[slug];
    else next[slug] = new Date().toISOString();
    setFollows(next);
  }

  function send(question) {
    const article = findArticle(question, catalogue);
    setMessages((old) => [...old, { question, article }]);
    if (screen.view !== 'chat') openChat();
  }

  function submitClaim(event) {
    event.preventDefault();
    if (!claim.trim() && !fileName) return;
    const article = findArticle(claim, catalogue);
    setCheck({
      label: article ? 'Related reporting' : 'No matching report',
      detail: article
        ? 'This preview found a related article in the mock archive. A claim verdict still requires an evidence comparison.'
        : 'Try a claim about one of the archive’s stories. External links and screenshots are not analysed in this preview.',
      article,
    });
  }

  const opened = catalogue.find((article) => article.slug === screen.id);
  const archiveAvailable = edition && !archiveError;
  const storyLabel = `${brief.length} ${brief.length === 1 ? 'story' : 'stories'}`;
  const budgetLabel = edition?.budget_minutes != null ? ` · ${edition.budget_minutes}-minute budget` : '';

  function savePreferences(choices) {
    setEdition(null);
    setPreferences(choices);
    openChat();
  }

  return (
    <main className="stage">
      <section className="app-frame" aria-label="ask Khabri square preview">
        <header className="app-header">
          <button className="wordmark" aria-label="ask Khabri home" onClick={openChat}><em>ask</em> Khabri</button>
          <button className="claim-button" onClick={() => { setCheck(null); go('check', { previous: screen }); }}>
            <ShieldCheck size={16} strokeWidth={1.9} /> Check a claim
          </button>
        </header>

        <div className="scroll-region" ref={region}>
          <div className="content">
            {screen.view === 'chat' && (
              <>
                <div className="chat-header">
                  <div className="agent-label"><span className="agent-avatar"><Bot size={19} /></span><span>Khabri</span></div>
                  <button className="following text-button" onClick={() => go('following')}><Bookmark size={15} /> Following</button>
                </div>
                {restored && (preferences ? (
                  <>
                    <section className="brief-card">
                      <div className="kicker">TODAY</div>
                      <h1>{archiveAvailable ? 'Your daily brief is ready.' : archiveError ? 'Briefing unavailable.' : 'Preparing your briefing…'}</h1>
                      <p>{archiveAvailable
                        ? `${storyLabel} · ${preferences.topics.length} topics · ${followedUpdates.length} new ${followedUpdates.length === 1 ? 'development' : 'developments'}`
                        : archiveError}</p>
                      <div className="brief-actions">
                        {archiveAvailable && <button className="primary" onClick={() => go('brief')}>Read today’s briefing <ArrowRight size={17} /></button>}
                        {archiveError && <button className="primary" onClick={() => setRefresh((value) => value + 1)}>Try again</button>}
                        <button className="text-button edit-preferences" onClick={() => go('preferences')}><SlidersHorizontal size={15} /> Change preferences</button>
                      </div>
                    </section>
                    {archiveAvailable && messages.length === 0 && followedUpdates.length > 0 &&
                      <StoryRow article={followedUpdates[0].latest} onOpen={openStory} update />}
                  </>
                ) : <Preferences onSave={savePreferences} />)}
                <div className="messages" aria-live="polite">
                  {messages.map((message, index) => <div key={index} className="exchange">
                    <p className="user-bubble">{message.question}</p>
                    <div className="reply-bubble">
                      <p>{message.article?.summary ?? 'I couldn’t find a matching piece in the sample archive. Try asking about Delhi air quality, ward budgets or home loan rates.'}</p>
                      {message.article && <button className="text-button" onClick={() => openStory(message.article.slug)}>Read sample article <ArrowRight size={14} /></button>}
                    </div>
                  </div>)}
                </div>
              </>
            )}

            {screen.view === 'preferences' && <Preferences current={preferences}
              onSave={savePreferences} onCancel={openChat} />}

            {screen.view === 'brief' && <>
              <button className="text-button back" onClick={openChat}><ArrowLeft size={16} /> Khabri</button>
              <h1 className="briefing-title">Today’s briefing</h1>
              <p className="intro-copy">{storyLabel}{budgetLabel}</p>
              <div className="article-list">{brief.map((article) => <StoryRow key={article.slug} article={article} onOpen={openStory} />)}</div>
              <p className="caught-up"><CircleCheck size={17} /> You’re caught up.</p>
            </>}

            {screen.view === 'following' && <>
              <button className="text-button back" onClick={openChat}><ArrowLeft size={16} /> Khabri</button>
              <h1>Following</h1>
              {followedStories.length ? followedStories.map(({ slug, reports, latest }) =>
                <section className="follow-item" key={slug}>
                  <h2>{reports[0]?.story_title ?? slug}</h2>
                  {(latest || reports[0]) && <StoryRow article={latest || reports[0]} onOpen={openStory} update={Boolean(latest)} />}
                </section>
              ) : <p className="intro-copy">Follow a story from its article to see what changes here.</p>}
            </>}

            {screen.view === 'article' && opened && <>
              <button className="text-button back" onClick={() => setScreen(screen.previous)}><ArrowLeft size={16} /> Back</button>
              <p className="kicker">{opened.section} · {opened.is_mock ? 'MOCK ARCHIVE' : 'ARCHIVE'}</p>
              <h1 className="article-headline">{opened.headline}</h1>
              <p className="article-body">{opened.body}</p>
              <div className="article-actions">
                <button className="outline" onClick={() => toggleFollow(opened.story_slug)}>
                  <Plus size={15} /> {Object.hasOwn(following, opened.story_slug) ? 'Unfollow story' : 'Follow story'}
                </button>
              </div>
              <h2 className="questions-title">Three questions to ask</h2>
              {opened.questions.map(({ question, answer, evidence_id }) => <details key={evidence_id + question}>
                <summary>{question}<ChevronDown size={16} /></summary><p>{answer}</p>
              </details>)}
            </>}

            {screen.view === 'check' && <>
              <button className="text-button back" onClick={() => setScreen(screen.previous)}><ArrowLeft size={16} /> Back</button>
              <h1>Check a claim</h1>
              <p className="intro-copy">Bring something you’ve seen and compare it with the available reporting.</p>
              <form className="check-form" onSubmit={submitClaim}>
                <label className="sr-only" htmlFor="claim">Claim or link</label>
                <textarea id="claim" value={claim} onChange={(event) => setClaim(event.target.value)} placeholder="Paste a claim or link…" rows={4} />
                <label className="upload text-button"><Plus size={16} /> {fileName || 'Add screenshot'}
                  <input type="file" accept="image/*" onChange={(event) => setFileName(event.target.files[0]?.name ?? '')} />
                </label>
                <button className="primary" type="submit" disabled={!claim.trim() && !fileName}>Check against sample archive</button>
              </form>
              {check && <section className="check-result" aria-live="polite"><h2>{check.label}</h2>
                <p>{check.detail}</p>
                {check.article && <button className="text-button" onClick={() => openStory(check.article.slug)}>Open sample article <ArrowRight size={14} /></button>}
              </section>}
            </>}

          </div>
        </div>

        {screen.view !== 'check' && <Composer onSend={send} options={orderedSuggestions} />}
        <nav className="bottom-tabs" aria-label="Main navigation">
          {tabs.map(([label, Icon]) => <button className="tab" key={label} type="button" disabled>
            <Icon size={19} strokeWidth={1.8} /><span>{label}</span>
          </button>)}
          <button className="tab selected" type="button" aria-current="page" onClick={openChat}>
            <Bot size={19} strokeWidth={1.8} /><span><em>ask</em> Khabri</span>
          </button>
        </nav>
      </section>
    </main>
  );
}
