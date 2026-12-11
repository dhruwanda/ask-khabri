'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowLeft, ArrowRight, ArrowUp, Bookmark, Bot, ChevronDown, CircleCheck, CirclePlay,
  Compass, House, LayoutGrid, Plus, ShieldCheck, SlidersHorizontal, UserRound,
} from 'lucide-react';
import { defaultPreferences, findStory, stories, suggestions } from './news';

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
  const active = options[frame.index].text;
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

function Preferences({ current, onSave, onCancel }) {
  const [draft, setDraft] = useState(current ?? defaultPreferences);
  const [expanded, setExpanded] = useState(false);
  const set = (key, value) => setDraft((old) => ({ ...old, [key]: value }));
  const toggle = (topic) => set('topics', draft.topics.includes(topic)
    ? draft.topics.filter((item) => item !== topic) : [...draft.topics, topic]);
  const topicChip = (topic) => <button className="chip" key={topic} type="button"
    aria-pressed={draft.topics.includes(topic)} onClick={() => toggle(topic)}>{topic}</button>;

  return (
    <form className="setup" onSubmit={(event) => { event.preventDefault(); onSave(draft); }}>
      <h1>{current ? 'Briefing preferences' : 'Set up your briefing.'}</h1>
      <p className="intro-copy">{current ? 'Update what Khabri keeps in mind.' : 'Choose what you want to hear about and how long you have to read.'}</p>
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
      <div className="setup-grid">
        <fieldset>
          <legend>Reading time</legend>
          <div className="choices">{[5, 10, 15].map((minutes) => <button className="chip" key={minutes} type="button"
            aria-pressed={draft.minutes === minutes} onClick={() => set('minutes', minutes)}>{minutes} min</button>)}</div>
        </fieldset>
        <div className="form-select">
          <label htmlFor="read-level">Reading level</label>
          <select id="read-level" value={draft.level} onChange={(event) => set('level', event.target.value)}>
            {['Plain', 'Standard', 'Technical'].map((level) => <option key={level}>{level}</option>)}
          </select>
        </div>
        <div className="form-select">
          <label htmlFor="delivery-time">Briefing time</label>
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

function StoryRow({ story, onOpen, update = false }) {
  const item = update ? story.update : story;
  return (
    <button className="story-row" onClick={() => onOpen(story.id, update)}>
      {story.image && <img src={story.image} alt={story.imageAlt} width="150" height="94" />}
      <span className="story-row-copy">
        <span className="kicker">{update ? 'Update on a story you follow' : story.category}</span>
        <span className="row-title">{item.title}</span>
        <span className="row-summary">{item.summary}</span>
      </span>
      <ArrowRight size={17} aria-hidden="true" />
    </button>
  );
}

export default function Home() {
  const [preferences, setPreferences] = useState(null);
  const [follows, setFollows] = useState([]);
  const [seenUpdates, setSeenUpdates] = useState([]);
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
      setFollows(saved.follows ?? []);
      setSeenUpdates(saved.seenUpdates ?? []);
    } catch {}
    setRestored(true);
  }, []);
  useEffect(() => {
    if (restored) {
      try { window.localStorage.setItem(localKey, JSON.stringify({ preferences, follows, seenUpdates })); } catch {}
    }
  }, [preferences, follows, seenUpdates, restored]);
  useEffect(() => {
    if (region.current) region.current.scrollTop = 0;
  }, [screen, preferences]);
  useEffect(() => {
    if (messages.length && region.current) region.current.scrollTop = region.current.scrollHeight;
  }, [messages]);

  const orderedSuggestions = useMemo(() => {
    const preferred = preferences?.topics ?? defaultPreferences.topics;
    return [...suggestions].sort((first, second) =>
      Number(preferred.includes(second.topic)) - Number(preferred.includes(first.topic))
    );
  }, [preferences]);
  const brief = useMemo(() => {
    const preferred = preferences?.topics ?? defaultPreferences.topics;
    return [stories[0], ...stories.slice(1).sort((first, second) =>
      Number(preferred.includes(second.category)) - Number(preferred.includes(first.category)))];
  }, [preferences]);

  const go = (view, extra = {}) => setScreen({ view, ...extra });
  const openChat = () => go('chat');
  const openStory = (id, update = false) => {
    if (update) {
      const updateId = stories.find((story) => story.id === id)?.update?.id;
      if (updateId) setSeenUpdates((seen) => seen.includes(updateId) ? seen : [...seen, updateId]);
    }
    go('article', { id, update, previous: screen });
  };
  const toggle = (setter, id) => setter((list) => list.includes(id) ? list.filter((item) => item !== id) : [...list, id]);

  function send(question) {
    const story = findStory(question);
    setMessages((old) => [...old, { question, story }]);
    if (screen.view !== 'chat') openChat();
  }

  function submitClaim(event) {
    event.preventDefault();
    if (!claim.trim() && !fileName) return;
    const story = findStory(claim);
    // The static preview can demonstrate the evidence card using selected archive examples.
    const airCausation = story?.id === 'air' && /caused|because|proved|solely/.test(claim.toLowerCase());
    setCheck({
      label: airCausation ? 'Not established by the sample reporting' : 'Insufficient evidence in this preview',
      detail: airCausation
        ? 'A lower air-quality reading establishes an improvement. It does not isolate the effect of traffic restrictions from changing weather.'
        : 'This demo checks sample text against a small archive. It doesn’t open external links or read text from screenshots yet.',
      story,
    });
  }

  const opened = stories.find((story) => story.id === screen.id);
  const openedItem = screen.update ? opened?.update : opened;
  const followedUpdates = stories
    .filter((story) => follows.includes(story.id) && story.update && !seenUpdates.includes(story.update.id))
    .sort((first, second) => second.update.date.localeCompare(first.update.date));

  return (
    <main className="stage">
      <section className="app-frame" aria-label="ask Khabri square preview">
        <header className="app-header">
          <button className="wordmark" aria-label="ask Khabri home" onClick={openChat}><i>ask</i> Khabri</button>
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
                      <div className="brief-meta"><span className="kicker">TODAY</span><span className="demo-edition">Preview edition</span></div>
                      <h1>Your daily brief is ready.</h1>
                      <p>{brief.length} stories <span>·</span> {preferences.topics.length} topics <span>·</span> {followedUpdates.length} new {followedUpdates.length === 1 ? 'development' : 'developments'}</p>
                      <div className="brief-actions">
                        <button className="primary" onClick={() => go('brief')}>Read today’s briefing <ArrowRight size={17} /></button>
                        <button className="text-button edit-preferences" onClick={() => go('preferences')}><SlidersHorizontal size={15} /> Change preferences</button>
                      </div>
                    </section>
                    {messages.length === 0 && followedUpdates.length > 0 &&
                      <StoryRow story={followedUpdates[0]} onOpen={openStory} update />}
                  </>
                ) : <Preferences onSave={setPreferences} />)}
                <div className="messages" aria-live="polite">
                  {messages.map((message, index) => <div key={index} className="exchange">
                    <p className="user-bubble">{message.question}</p>
                    <div className="reply-bubble">
                      <p>{message.story?.summary ?? 'I couldn’t find a matching piece in the sample archive. Try asking about Delhi air quality, ward budgets or home loan rates.'}</p>
                      {message.story && <button className="text-button" onClick={() => openStory(message.story.id)}>Read sample article <ArrowRight size={14} /></button>}
                    </div>
                  </div>)}
                </div>
              </>
            )}

            {screen.view === 'preferences' && <Preferences current={preferences}
              onSave={(choices) => { setPreferences(choices); openChat(); }} onCancel={openChat} />}

            {screen.view === 'brief' && <>
              <button className="text-button back" onClick={openChat}><ArrowLeft size={16} /> Khabri</button>
              <p className="kicker">PREVIEW EDITION</p><h1>Today’s briefing</h1>
              <p className="intro-copy">{brief.length} stories · {preferences?.minutes ?? 5}-minute budget</p>
              <div className="article-list">{brief.map((story) => <StoryRow key={story.id} story={story} onOpen={openStory} />)}</div>
              <p className="caught-up"><CircleCheck size={17} /> You’re caught up.</p>
            </>}

            {screen.view === 'following' && <>
              <button className="text-button back" onClick={openChat}><ArrowLeft size={16} /> Khabri</button>
              <h1>Following</h1>
              {follows.length ? stories.filter((story) => follows.includes(story.id)).map((story) =>
                <section className="follow-item" key={story.id}><h2>{story.title}</h2>
                  <p>{story.update?.summary ?? 'No new developments in the preview.'}</p>
                  <button className="text-button" onClick={() => openStory(story.id, Boolean(story.update))}>
                    {story.update ? 'Read latest update' : 'View story'} <ArrowRight size={14} />
                  </button>
                </section>
              ) : <p className="intro-copy">Follow a story from its article to see what changes here.</p>}
            </>}

            {screen.view === 'article' && openedItem && <>
              <button className="text-button back" onClick={() => setScreen(screen.previous)}><ArrowLeft size={16} /> Back</button>
              <p className="kicker">{opened.category} · {screen.update ? 'SAMPLE UPDATE' : 'SAMPLE ARTICLE'}</p>
              <h1>{openedItem.title}</h1>
              <p className="article-body">{openedItem.body}</p>
              {opened.image && <p className="photo-credit">
                <a href="https://commons.wikimedia.org/wiki/File:India_Gate_in_2025.jpg">Photo by BhuyanBhaskar</a>
                {' · '}<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0, cropped</a>
              </p>}
              <div className="article-actions">
                <button className="outline" onClick={() => toggle(setFollows, opened.id)}>
                  <Plus size={15} /> {follows.includes(opened.id) ? 'Unfollow story' : 'Follow story'}
                </button>
              </div>
              <h2 className="questions-title">Three questions to ask</h2>
              {opened.questions.map(([question, answer]) => <details key={question}>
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
                {check.story && <button className="text-button" onClick={() => openStory(check.story.id)}>Open sample article <ArrowRight size={14} /></button>}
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
            <Bot size={19} strokeWidth={1.8} /><span>ask Khabri</span>
          </button>
        </nav>
      </section>
    </main>
  );
}
