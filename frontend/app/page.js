'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowLeft, ArrowRight, ArrowUp, Bookmark, Bot, ChevronDown, CircleCheck, ImagePlus,
  Plus, ShieldCheck, SlidersHorizontal, UserRound, X,
} from 'lucide-react';
import { currentLevel, defaultPreferences, readingParagraphs, smallerImage } from './news';
import { api, Session } from './session';
import { citedSources, CitedReply, Evidence, reportDate, reportDay, Sources, ToolResult, ToolTrace } from './agent-results';

const primaryTopics = ['India', 'Delhi', 'Economy', 'Civic', 'Sport', 'Science'];
const extraTopics = ['World', 'Politics', 'Technology', 'Health', 'Climate', 'Education', 'Culture', 'Business', 'Law', 'Transport'];
const localKey = 'ask-khabri-preview-v1';
const briefingPresets = [5, 10, 15];
const updateCheckMs = 60_000;

// Count each briefing article once a day. The list stays in this browser and starts again the next day.
function countOnce(username, kind, slugs) {
  const key = `ask-khabri-counted-${username}`;
  const day = new Date().toDateString();
  try {
    const saved = JSON.parse(window.localStorage.getItem(key) || '{}');
    const counted = saved.day === day ? saved : { day, shown: [], opened: [] };
    const fresh = slugs.filter((slug) => !counted[kind].includes(slug)
      && (kind === 'shown' || counted.shown.includes(slug)));
    if (fresh.length) {
      counted[kind].push(...fresh);
      window.localStorage.setItem(key, JSON.stringify(counted));
    }
    return fresh;
  } catch {
    return [];
  }
}

// A quiet check for new reports should not redraw the page when nothing has changed.
function sameEdition(first, second) {
  const content = (edition) => JSON.stringify({ ...edition, generated_at: null });
  return Boolean(first) && content(first) === content(second);
}

function guestState(guest, customized, settings, following) {
  if (!guest) return null;
  const preferences = customized && settings ? {
    topics: settings.topics, subjects: settings.subjects ?? [], level: settings.level, time: settings.time,
    minutes: Number(settings.minutes) || defaultPreferences.minutes,
    story_count: settings.lengthMode === 'stories' ? Number(settings.storyCount) : null,
  } : null;
  return { preferences, following };
}

function ComposerSuggestion({ options, paused, onSelect }) {
  const [frame, setFrame] = useState({ index: 0, length: 0, deleting: false });
  const [animate, setAnimate] = useState(false);
  useEffect(() => {
    const media = window.matchMedia('(prefers-reduced-motion: reduce)');
    const update = () => setAnimate(!media.matches);
    update();
    media.addEventListener('change', update);
    return () => media.removeEventListener('change', update);
  }, []);
  const active = options[frame.index];
  useEffect(() => {
    if (paused || !animate || !active) return;
    const { index, length, deleting } = frame;
    const filled = length >= active.length;
    const delay = deleting ? (length === 0 ? 170 : 18) : (filled ? 1550 : 33);
    const timer = window.setTimeout(() => {
      if (deleting) {
        setFrame(length === 0
          ? { index: index + 1, length: 0, deleting: false }
          : { ...frame, length: length - 1 });
      } else {
        setFrame(filled ? { ...frame, deleting: true } : { ...frame, length: length + 1 });
      }
    }, delay);
    return () => window.clearTimeout(timer);
  }, [active, animate, frame, paused]);
  if (paused || !animate || !active) return null;
  return (
    <button className="composer-prompt" type="button" aria-label={`Use suggestion: ${active}`}
      onClick={() => onSelect(active)}>
      <span aria-hidden="true">{active.slice(0, frame.length)}</span>
      <span className="cursor" aria-hidden="true" />
    </button>
  );
}

function Composer({ onSend, options, hidden, busy }) {
  const [draft, setDraft] = useState('');
  const [focused, setFocused] = useState(false);
  const input = useRef(null);

  function submit(event) {
    event.preventDefault();
    const question = draft.trim();
    if (!question || busy) return;
    onSend(question);
    setDraft('');
  }

  return (
    <form className="composer" onSubmit={submit} hidden={hidden}>
      <div className="composer-body">
        <label className="sr-only" htmlFor="ask-khabri-input">Ask a question</label>
        <input id="ask-khabri-input" maxLength={3200} ref={input} value={draft} onChange={(event) => setDraft(event.target.value)}
          onFocus={() => setFocused(true)} onBlur={() => setFocused(false)} autoComplete="off"
          placeholder="Ask about the news or your briefing" />
        <ComposerSuggestion key={JSON.stringify(options)} options={options}
          paused={hidden || focused || Boolean(draft)}
          onSelect={(question) => { setDraft(question); input.current?.focus(); }} />
        <button className="send" type="submit" aria-label="Send question" disabled={busy || !draft.trim()}><ArrowUp size={18} /></button>
      </div>
    </form>
  );
}

function BriefingLimit({ label, unit, value, active, max, onChoose }) {
  const custom = !briefingPresets.includes(value);
  return (
    <fieldset className="briefing-limit">
      <legend>{label}</legend>
      <div className="choices">
        {briefingPresets.map((preset) => <button className="chip" key={preset} type="button"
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

function Preferences({ current, onSave, onCancel, saving, error }) {
  const submitLabel = current ? 'Save preferences' : 'Create my briefing';
  const [draft, setDraft] = useState(() => ({
    ...defaultPreferences, ...current,
    subjects: current?.subjects ?? [], level: currentLevel(current?.level),
  }));
  const [expanded, setExpanded] = useState(false);
  const set = (key, value) => setDraft((old) => ({ ...old, [key]: value }));
  const setLimit = (lengthMode, key, value) => setDraft((old) => ({ ...old, lengthMode, [key]: value }));
  const toggle = (topic) => set('topics', draft.topics.includes(topic)
    ? draft.topics.filter((item) => item !== topic) : [...draft.topics, topic]);
  // Subjects such as Railways are added in chat. Here they can be switched off and on again.
  const [picked] = useState(draft.subjects);
  const toggleSubject = (name) => set('subjects', draft.subjects.includes(name)
    ? draft.subjects.filter((item) => item !== name) : [...draft.subjects, name]);
  const topicChip = (topic) => <button className="chip" key={topic} type="button"
    aria-pressed={draft.topics.includes(topic)} onClick={() => toggle(topic)}>{topic}</button>;

  return (
    <form className="setup" aria-busy={saving} onSubmit={(event) => { event.preventDefault(); onSave(draft); }}>
      <h1>{current ? 'Briefing preferences' : 'Set up your briefing.'}</h1>
      <p className="intro-copy">{current ? 'Update what Khabri keeps in mind.' : 'Choose your topics and how much you want to read.'}</p>
      <fieldset>
        <legend>Topics you care about</legend>
        <div className="choices">
          {primaryTopics.map(topicChip)}
          {picked.map((name) => <button className="chip" key={name} type="button"
            aria-pressed={draft.subjects.includes(name)} onClick={() => toggleSubject(name)}>{name}</button>)}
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
      <div className="setup-grid setup-controls">
        <div className="form-select">
          <label htmlFor="read-level">Reading level</label>
          <select id="read-level" value={draft.level} onChange={(event) => set('level', event.target.value)}>
            {['Simple', 'Standard', 'Professional'].map((level) => <option key={level}>{level}</option>)}
          </select>
        </div>
        <div className="form-select">
          <label htmlFor="delivery-time">Preferred briefing time</label>
          <input id="delivery-time" type="time" required value={draft.time} onChange={(event) => set('time', event.target.value)} />
        </div>
        <div className="setup-form-actions">
          <button className="compact-action setup-icon setup-submit" type="submit" disabled={saving}
            aria-label={submitLabel} title={submitLabel}>
            <ArrowRight size={16} aria-hidden="true" />
          </button>
          {current && <button className="compact-action setup-icon" type="button" onClick={onCancel} disabled={saving}
            aria-label="Cancel" title="Cancel">
            <X size={16} aria-hidden="true" />
          </button>}
        </div>
      </div>
      {error && <p className="action-error" role="alert">{error}</p>}
    </form>
  );
}

function StoryRow({ article, onOpen, update = Boolean(article.ranking?.followed_update), label }) {
  return (
    <button className="story-row" onClick={() => onOpen(article.slug, update)}>
      <span className="story-row-copy">
        <span className="kicker">{label ?? (update ? 'New update on a story you follow' : article.section)}</span>
        <span className="row-title">{article.headline}</span>
        <span className="row-summary">{article.summary}</span>
      </span>
      <ArrowRight size={17} aria-hidden="true" />
    </button>
  );
}

// The two newest reports come first. Older ones stay behind the arrow.
function FollowedStory({ title, reports, newest, onOpen, onChanges }) {
  const [older, setOlder] = useState(false);
  const shown = older ? reports : reports.slice(0, 2);
  const hidden = reports.length - 2;
  return (
    <section className="follow-item">
      <h2>{title}</h2>
      <button className="text-button" type="button" onClick={onChanges}>What changed?</button>
      {shown.map((article) => <StoryRow key={article.slug} article={article} onOpen={onOpen}
        update={false} label={(article.slug === newest ? 'New · ' : '') + reportDay(article.published_at)} />)}
      {hidden > 0 && <button className="text-button older-updates" type="button" aria-expanded={older}
        onClick={() => setOlder(!older)}>
        {older ? 'Hide older updates' : `${hidden} older ${hidden === 1 ? 'update' : 'updates'}`}
        <ChevronDown size={14} aria-hidden="true" />
      </button>}
    </section>
  );
}

export default function Home() {
  return <Session>{(profile, leave, signup) => (
    <NewsApp key={profile.username} profile={profile} leave={leave} signup={signup} />
  )}</Session>;
}

function NewsApp({ profile, leave, signup }) {
  const { guest } = profile;
  const [preferences, setPreferences] = useState(profile.preferences);
  const [follows, setFollows] = useState(null);
  const [edition, setEdition] = useState(null);
  const [archiveError, setArchiveError] = useState('');
  const [refresh, setRefresh] = useState(0);
  const quiet = useRef(false);
  const [firstSeen, setFirstSeen] = useState({});
  const [restored, setRestored] = useState(!guest);
  const [guestCustomized, setGuestCustomized] = useState(false);
  const [saving, setSaving] = useState(false);
  const [followBusy, setFollowBusy] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const [actionError, setActionError] = useState('');
  const [screen, setScreen] = useState({ view: 'chat' });
  const [messages, setMessages] = useState([]);
  const [claim, setClaim] = useState('');
  const [chatBusy, setChatBusy] = useState(false);
  const [checkBusy, setCheckBusy] = useState(false);
  const conversation = useRef(null);
  const pendingChat = useRef(null);
  const pendingCheck = useRef(null);
  useEffect(() => () => {
    pendingChat.current?.abort();
    pendingCheck.current?.abort();
  }, []);
  const [check, setCheck] = useState(null);
  const [claimImage, setClaimImage] = useState(null);
  const [imageProblem, setImageProblem] = useState('');
  const [changes, setChanges] = useState(null);
  const region = useRef(null);

  useEffect(() => {
    if (!guest) return;
    try {
      const saved = JSON.parse(window.localStorage.getItem(localKey) || '{}');
      if (saved.preferences) {
        setPreferences({ ...saved.preferences, subjects: saved.preferences.subjects ?? [],
          level: currentLevel(saved.preferences.level) });
        setGuestCustomized(true);
      }
      if (saved.following && !Array.isArray(saved.following)) setFollows(saved.following);
    } catch {}
    setRestored(true);
  }, [guest]);
  useEffect(() => {
    if (guest && restored) {
      try {
        window.localStorage.setItem(localKey, JSON.stringify({
          preferences: guestCustomized ? preferences : null, following: follows,
        }));
      } catch {}
    }
  }, [guest, guestCustomized, preferences, follows, restored]);
  useEffect(() => {
    if (region.current) region.current.scrollTop = 0;
  }, [screen, preferences]);
  useEffect(() => {
    if (messages.length && region.current) region.current.scrollTop = region.current.scrollHeight;
  }, [messages]);

  useEffect(() => {
    if (!restored) return;
    const controller = new AbortController();
    const background = quiet.current;
    quiet.current = false;
    if (!background) setArchiveError('');
    const { topics, subjects, level, lengthMode, minutes, storyCount } = preferences ?? defaultPreferences;
    const limit = lengthMode === 'stories' ? { story_count: Number(storyCount) } : { minutes: Number(minutes) };
    const guestSettings = guestCustomized ? { topics, subjects, level, ...limit } : {};
    api('archive', {
      method: 'POST',
      body: guest ? { ...guestSettings, following: follows } : { personal: true },
      username: guest ? undefined : profile.username,
      signal: controller.signal,
    }).then((next) => {
      setArchiveError('');
      setEdition((old) => (sameEdition(old, next) ? old : next));
    }).catch((error) => {
      if (error.status === 401) {
        leave(true).catch(() => setArchiveError('Your session expired. Reload to sign in again.'));
        return;
      }
      if (error.name !== 'AbortError' && !background) {
        setArchiveError(error.status === 409 ? error.message : 'The archive is unavailable. Try again.');
      }
    });
    return () => controller.abort();
  }, [guest, guestCustomized, leave, profile.username, restored, preferences, follows, refresh]);

  // Look for new reports while the app is open. This uses no AI model.
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.hidden) return;
      quiet.current = true;
      setRefresh((n) => n + 1);
    }, updateCheckMs);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    if (screen.view !== 'changes') return;
    const controller = new AbortController();
    setChanges(null);
    api('changes', { method: 'POST', signal: controller.signal, username: guest ? undefined : profile.username,
      body: { story_slug: screen.slug, since: screen.since, guest: guestState(guest, guestCustomized, preferences, follows) },
    }).then(setChanges).catch(error => {
      if (error.name !== 'AbortError') setChanges({ text: error.message });
    });
    return () => controller.abort();
  }, [screen, guest, guestCustomized, preferences, follows, profile.username, edition]);

  const catalogue = edition?.archive ?? [];
  const brief = edition?.cards ?? [];
  const following = follows ?? edition?.following ?? {};
  const followedStories = Object.keys(following).map((slug) => {
    const reports = catalogue.filter((article) => article.story_slug === slug);
    const latest = reports.find((article) => ['update', 'correction'].includes(article.role));
    const cutoff = following[slug] ?? edition?.last_visit_at;
    return { slug, reports, latest, unread: latest && cutoff && Date.parse(latest.published_at) > Date.parse(cutoff) };
  }).filter((story) => story.reports.length); // A guest's browser can follow a story that has left the archive.
  const followedUpdates = followedStories.filter((story) => story.unread)
    .sort((first, second) => Date.parse(second.latest.published_at) - Date.parse(first.latest.published_at));
  // Seeing the list counts as reading it. Keep the "New" label and the earlier reading date until the reader leaves.
  const unreadOnScreen = screen.view === 'following' && !followBusy
    ? followedUpdates.map((story) => story.latest.slug).join() : '';
  useEffect(() => {
    if (!unreadOnScreen) return;
    setFirstSeen((old) => ({ ...old, ...Object.fromEntries(followedUpdates.map(({ slug, latest }) =>
      [slug, { newest: latest.slug, since: old[slug]?.since ?? following[slug] ?? edition?.last_visit_at }])) }));
    markSeen(followedUpdates.map((story) => story.latest));
  }, [unreadOnScreen]);
  const orderedSuggestions = useMemo(() => {
    const stories = new Set();
    const prompts = new Set();
    for (const article of [...(edition?.cards ?? []), ...(edition?.archive ?? [])]) {
      const question = article.questions?.[0]?.question;
      if (!question || stories.has(article.story_slug) || prompts.has(question)) continue;
      stories.add(article.story_slug);
      prompts.add(question);
      if (prompts.size === 5) break;
    }
    return [...prompts];
  }, [edition]);

  const go = (view, extra = {}) => {
    setActionError('');
    if (view === 'chat' || view === 'profile' || view === 'brief') setFirstSeen({});
    setScreen({ view, ...extra });
  };
  const openChat = () => go('chat');
  const openStory = async (id, update = false, evidence = null) => {
    let article = catalogue.find((item) => item.slug === id);
    if (!article) {
      // A new report can appear after the reader opened today's edition.
      try {
        const level = preferences?.level ?? 'Standard';
        article = await api('article?' + new URLSearchParams({ slug: id, level }));
      } catch (error) {
        go('article', { id, evidence, previous: screen, problem: error.message });
        return;
      }
    }
    go('article', { id, article, update, evidence, previous: screen });
    countHabit('opened', [id]);
    if (article && ['update', 'correction'].includes(article.role) && Object.hasOwn(following, article.story_slug)) {
      const seen = Math.max(Date.parse(article.published_at), Date.parse(following[article.story_slug]) || 0);
      if (!following[article.story_slug] || seen > Date.parse(following[article.story_slug])) {
        if (guest) setFollows({ ...following, [article.story_slug]: new Date(seen).toISOString() });
        else changeFollow({ action: 'seen', story_slug: article.story_slug, article_slug: article.slug });
      }
    }
  };

  // Opening the briefing counts as reading the updates listed in it.
  function openBrief() {
    // Keep this list on screen, because moving the reading dates can reorder the next edition.
    go('brief', { cards: brief });
    markSeen(brief.filter((card) => card.ranking?.followed_update));
    countHabit('shown', brief.map((card) => card.slug));
  }

  // Counts per topic help settle near ties. A failed count must never interrupt reading.
  function countHabit(kind, slugs) {
    if (guest || !edition?.habits?.enabled) return;
    const fresh = countOnce(profile.username, kind, slugs);
    if (fresh.length) api('habits', { method: 'POST', body: { [kind]: fresh }, username: profile.username }).catch(() => {});
  }

  async function switchHabits() {
    setSaving(true);
    setActionError('');
    try {
      await api('habits', { method: 'POST', body: { enabled: !edition.habits.enabled }, username: profile.username });
      setEdition(await api('archive', { method: 'POST', body: { personal: true }, username: profile.username }));
    } catch (error) {
      await handleActionError(error);
    } finally {
      setSaving(false);
    }
  }

  function markSeen(updates) {
    if (!updates.length) return;
    if (guest) {
      setFollows({ ...following, ...Object.fromEntries(updates.map((report) => [report.story_slug, report.published_at])) });
    } else {
      changeFollow(updates.map((report) => ({ action: 'seen', story_slug: report.story_slug, article_slug: report.slug })));
    }
  }

  function toggleFollow(slug) {
    const exists = Object.hasOwn(following, slug);
    if (!guest) {
      changeFollow({ action: exists ? 'unfollow' : 'follow', story_slug: slug });
      return;
    }
    const next = { ...following };
    if (exists) delete next[slug];
    else next[slug] = new Date().toISOString();
    setFollows(next);
  }

  async function handleActionError(error) {
    if (error.status === 401) {
      try {
        await leave(true);
      } catch {
        setActionError('Your session expired. Reload to sign in again.');
      }
    } else setActionError(error.message);
  }

  async function changeFollow(change) {
    setFollowBusy(true);
    setActionError('');
    try {
      for (const body of [change].flat()) await api('follows', { method: 'POST', body, username: profile.username });
      // Load the saved state before allowing another edit to this story.
      setEdition(await api('archive', { method: 'POST', body: { personal: true }, username: profile.username }));
    } catch (error) {
      await handleActionError(error);
    } finally {
      setFollowBusy(false);
    }
  }

  function openEvidence(passages) {
    // An answer that used most of an article, such as a summary, would only repeat it in the quote box.
    openStory(passages[0].article_slug, false, passages.length <= 2 ? passages : null);
  }

  async function showAnswerSource(id) {
    const [slug, position] = id.split('#');
    try {
      const passage = await api('passage?' + new URLSearchParams({ article_slug: slug, position }));
      openEvidence([passage]);
    } catch (error) {
      setActionError(error.message);
    }
  }

  async function send(question) {
    if (pendingChat.current) return;
    const controller = new AbortController();
    pendingChat.current = controller;
    setChatBusy(true);
    const openArticle = screen.view === 'article' ? screen.id : null;
    if (screen.view !== 'chat') openChat();
    setMessages(old => [...old, { question, pending: true }]);
    function finish(message) {
      setMessages(old => [...old.slice(0, -1), { question, ...message }]);
    }
    try {
      const answer = await api('chat', { method: 'POST', signal: controller.signal,
        username: guest ? undefined : profile.username,
        body: { message: question, open_article: openArticle, context: conversation.current,
          guest: guestState(guest, guestCustomized, preferences, follows) } });
      conversation.current = answer.context;
      for (const result of answer.results) {
        if (result.preferences) {
          if (guest) setGuestCustomized(true);
          setPreferences(result.preferences);
        }
        if (guest && result.following) setFollows(result.following);
      }
      if (answer.results.some(r => r.refresh)) setRefresh(n => n + 1);
      finish(answer);
    } catch (error) {
      if (error.name !== 'AbortError') {
        finish({ reply: error.message });
        if (error.status === 401) await handleActionError(error);
      }
    } finally {
      pendingChat.current = null;
      setChatBusy(false);
    }
  }

  async function addClaimImage(file) {
    if (!file) return;
    setImageProblem('');
    try {
      setClaimImage(await smallerImage(file));
    } catch {
      setImageProblem('That picture could not be opened. Try a PNG or JPEG, or take a screenshot of it.');
    }
  }

  function pasteClaim(event) {
    const file = [...event.clipboardData.files].find(item => item.type.startsWith('image/'));
    // Copying from a document can carry both words and a picture of them. Keep the words.
    if (!file || event.clipboardData.getData('text/plain')) return;
    event.preventDefault();
    addClaimImage(file);
  }

  async function submitClaim(event) {
    event.preventDefault();
    if ((!claim.trim() && !claimImage) || pendingCheck.current) return;
    const controller = new AbortController();
    pendingCheck.current = controller;
    setCheckBusy(true);
    setCheck(null);
    try {
      setCheck(await api('check-claim', { method: 'POST', signal: controller.signal,
        username: guest ? undefined : profile.username, body: { text: claim.trim(), image: claimImage, guest } }));
    } catch (error) {
      if (error.name !== 'AbortError') {
        setCheck({ text: error.message });
        if (error.status === 401) await handleActionError(error);
      }
    } finally {
      pendingCheck.current = null;
      setCheckBusy(false);
    }
  }

  const opened = screen.article ?? catalogue.find((article) => article.slug === screen.id);
  const topicNames = [...(preferences?.topics ?? []), ...(preferences?.subjects ?? [])];
  const archiveAvailable = edition && !archiveError;
  const countStories = (cards) => `${cards.length} ${cards.length === 1 ? 'story' : 'stories'}`;
  const budgetLabel = edition?.budget_minutes != null ? ` · ${edition.budget_minutes}-minute budget` : '';

  async function savePreferences(choices) {
    setSaving(true);
    setActionError('');
    try {
      if (!guest) {
        const inMinutes = choices.lengthMode !== 'stories';
        const minutes = Number(choices.minutes);
        const validMinutes = Number.isInteger(minutes) && minutes >= 1 && minutes <= 60;
        const preferences = {
          topics: choices.topics, subjects: choices.subjects, level: choices.level, time: choices.time,
          minutes: validMinutes ? minutes : defaultPreferences.minutes,
          story_count: inMinutes ? null : Number(choices.storyCount),
        };
        await api('profile', { method: 'PUT', body: preferences, username: profile.username });
      } else setGuestCustomized(true);
      setEdition(null);
      setPreferences(choices);
      openChat();
    } catch (error) {
      await handleActionError(error);
    } finally {
      setSaving(false);
    }
  }

  async function signOut() {
    setSigningOut(true);
    setActionError('');
    try {
      await leave();
    } catch (error) {
      setActionError(error.message);
      setSigningOut(false);
    }
  }

  return (
    <main className="stage">
      <section className="app-frame" aria-label="ask Khabri">
        <header className="app-header">
          <button className="wordmark" aria-label="ask Khabri home" onClick={openChat}><em>ask</em> Khabri</button>
          <button className="claim-button" onClick={() => { setCheck(null); setClaimImage(null); setImageProblem(''); go('check', { previous: screen }); }}>
            <ShieldCheck size={16} strokeWidth={1.9} /> Check a claim
          </button>
        </header>

        <div className="scroll-region" ref={region}>
          <div className={['chat', 'brief', 'profile'].includes(screen.view) ? 'content content-wide' : 'content'}>
            {screen.view === 'chat' && (
              <>
                <div className="chat-header">
                  <div className="agent-label"><span className="agent-avatar"><Bot size={15} /></span><span>Khabri · Demo archive</span></div>
                  <button className="following text-button" onClick={() => go('following')}><Bookmark size={13} /> Stories you follow</button>
                </div>
                {restored && (preferences ? (
                  <>
                    <section className="brief-card">
                      <div className="brief-copy">
                        <div className="kicker">TODAY</div>
                        <h1>{archiveAvailable ? 'Your daily brief is ready.' : archiveError ? 'Briefing unavailable.' : 'Preparing your briefing…'}</h1>
                        <p>{archiveAvailable
                          ? `${countStories(brief)} · ${topicNames.length} ${topicNames.length === 1 ? 'topic' : 'topics'} · ${followedUpdates.length} new ${followedUpdates.length === 1 ? 'development' : 'developments'}`
                          : archiveError}</p>
                        {archiveError && <button className="text-button retry-brief" onClick={() => setRefresh((value) => value + 1)}>Try again</button>}
                      </div>
                      <div className="brief-actions">
                        <button className="compact-action brief-icon" type="button" aria-label="Change preferences"
                          title="Change preferences" onClick={() => go('preferences')}><SlidersHorizontal size={14} aria-hidden="true" /></button>
                        {archiveAvailable && <button className="compact-action brief-icon open-brief" type="button"
                          aria-label="Read today’s briefing" title="Read today’s briefing"
                          onClick={openBrief}><ArrowRight size={16} aria-hidden="true" /></button>}
                      </div>
                    </section>
                    {archiveAvailable && messages.length === 0 && followedUpdates.length > 0 &&
                      <StoryRow article={followedUpdates[0].latest} onOpen={openStory} update />}
                  </>
                ) : <Preferences onSave={savePreferences} saving={saving} error={actionError} />)}
                <div className="messages" aria-live="polite">
                  {messages.map((message, index) => {
                    const sources = citedSources(message.results, message.reply);
                    return <div key={index} className="exchange">
                      <p className="user-bubble">{message.question}</p>
                      <div className="reply-bubble">
                        {message.pending && <p role="status">Looking into that…</p>}
                        {message.reply && <CitedReply reply={message.reply} sources={sources} onOpen={openEvidence} />}
                        {message.results?.map((result, i) => <ToolResult key={i} result={result} sources={sources}
                          onOpen={openStory} onEvidence={openEvidence} />)}
                        <Sources sources={sources} onOpen={openEvidence} />
                        <ToolTrace trace={message.trace} />
                      </div>
                    </div>;
                  })}
                </div>
              </>
            )}

            {screen.view === 'preferences' && <Preferences current={preferences}
              onSave={savePreferences} onCancel={screen.previous ? () => go('profile') : openChat}
              saving={saving} error={actionError} />}

            {screen.view === 'profile' && (
              <section aria-labelledby="profile-title">
                <h1 className="compact-title" id="profile-title">Profile</h1>
                <div className="profile-row">
                  <h2 className="profile-username">{profile.username}</h2>
                  <div className="compact-actions profile-actions">
                    <button className="compact-action" aria-label="Edit briefing preferences"
                      onClick={() => go('preferences', { previous: screen })}>Preferences</button>
                    <button className="compact-action" aria-label="Stories you follow"
                      onClick={() => go('following', { previous: screen })}>Stories you follow</button>
                    {guest && <button className="compact-action" onClick={signup}>Sign up</button>}
                    <button className="compact-action" onClick={signOut} disabled={signingOut}>
                      {guest ? 'Exit guest' : 'Sign out'}
                    </button>
                  </div>
                </div>
                <div className="profile-topics">
                  <h2>Topics</h2>
                  {topicNames.length ? <ul className="topic-list">
                    {topicNames.map((topic) => <li key={topic} className="chip">{topic}</li>)}
                  </ul> : <p>No topics selected.</p>}
                </div>
                {edition?.habits && <div className="profile-habits">
                  <h2>Reading habits</h2>
                  <p>{!edition.habits.enabled ? 'Off. Your briefing ignores which articles you open.'
                    : edition.habits.names.length ? `You often open: ${edition.habits.names.join(', ')}. Khabri uses this only to choose between articles that are otherwise almost equal.`
                      : 'Khabri has not noticed a habit yet. It starts after you open about 10 articles from your briefings.'}</p>
                  <button className="compact-action" type="button" onClick={switchHabits} disabled={saving}>
                    {edition.habits.enabled ? 'Turn off' : 'Turn on'}
                  </button>
                </div>}
                {actionError && <p className="action-error" role="alert">{actionError}</p>}
              </section>
            )}

            {screen.view === 'brief' && <>
              <button className="text-button back" onClick={openChat}><ArrowLeft size={16} /> Khabri</button>
              <h1 className="briefing-title">Today’s briefing</h1>
              <p className="intro-copy">{countStories(screen.cards)}{budgetLabel}</p>
              <div className="article-list">{screen.cards.map((article) => <StoryRow key={article.slug} article={article} onOpen={openStory} />)}</div>
              <p className="caught-up"><CircleCheck size={17} /> You’re caught up.</p>
            </>}

            {screen.view === 'following' && <>
              <button className="text-button back" onClick={() => screen.previous ? go('profile') : openChat()}>
                <ArrowLeft size={16} /> {screen.previous ? 'Profile' : 'Khabri'}
              </button>
              <h1>Stories you follow</h1>
              {followedStories.length ? followedStories.map(({ slug, reports, latest, unread }) =>
                <FollowedStory key={slug} title={reports[0].story_title ?? slug} reports={reports} onOpen={openStory}
                  newest={unread ? latest.slug : firstSeen[slug]?.newest}
                  onChanges={() => go('changes', { slug, since: firstSeen[slug]?.since, previous: screen })} />
              ) : <p className="intro-copy">Follow a story from its article to see what changes here.</p>}
            </>}

            {screen.view === 'changes' && <>
              <button className="text-button back" onClick={() => setScreen(screen.previous)}><ArrowLeft size={16} /> Stories you follow</button>
              <h1>{catalogue.find(a => a.story_slug === screen.slug)?.story_title ?? screen.slug}</h1>
              {changes ? <ToolResult result={{ ...changes, tool: 'what_changed' }} onOpen={openStory} onEvidence={openEvidence} />
                : <p role="status">Loading developments…</p>}
            </>}

            {screen.view === 'article' && !opened && <>
              <button className="text-button back" onClick={() => setScreen(screen.previous)}><ArrowLeft size={16} /> Back</button>
              <p role="alert">{screen.problem ?? 'This report is unavailable.'}</p>
            </>}

            {screen.view === 'article' && opened && <>
              <button className="text-button back" onClick={() => setScreen(screen.previous)}><ArrowLeft size={16} /> Back</button>
              <p className="kicker">{opened.section} · {opened.record_type === 'demo' ? 'DEMO RECORD' : 'ARCHIVE'}</p>
              <h1 className="article-headline">{opened.headline}</h1>
              <small>Published {reportDate(opened.published_at)}</small>
              {screen.evidence && <aside className="cited-passage" aria-label="What the answer is based on">
                {screen.evidence.map(passage => <div key={passage.citation_id}>
                  <blockquote>“{passage.passage}”</blockquote>
                  <Evidence passage={passage} />
                </div>)}
                {screen.evidence[0].revised_at && <small>Article revised {reportDate(screen.evidence[0].revised_at)}</small>}
              </aside>}
              <div className="article-body">{readingParagraphs(opened.body).map((text, i) => <p key={i}>{text}</p>)}</div>
              <div className="article-actions">
                <button className="outline" onClick={() => toggleFollow(opened.story_slug)} disabled={followBusy}>
                  <Plus size={15} /> {Object.hasOwn(following, opened.story_slug) ? 'Unfollow story' : 'Follow story'}
                </button>
              </div>
              {actionError && <p className="action-error" role="alert">{actionError}</p>}
              <h2 className="questions-title">Three questions to ask</h2>
              {opened.questions.map(({ question, answer, evidence_id }) => <details key={evidence_id + question}>
                <summary>{question}<ChevronDown size={16} /></summary><p>{answer}</p>
                <button className="text-button" onClick={() => showAnswerSource(evidence_id)}>Show the paragraph behind this</button>
              </details>)}
            </>}

            {screen.view === 'check' && <>
              <button className="text-button back" onClick={() => setScreen(screen.previous)}><ArrowLeft size={16} /> Back</button>
              <h1>Check a claim</h1>
              <p className="intro-copy">Bring a message, link or picture you’ve seen and compare it with the available reporting.</p>
              <form className="check-form" onSubmit={submitClaim}>
                <label className="sr-only" htmlFor="claim">Claim or link, or paste a picture</label>
                <textarea id="claim" maxLength={3200} value={claim} onChange={(event) => setClaim(event.target.value)}
                  onPaste={pasteClaim} placeholder="Paste a claim, a link or a picture…" rows={4} />
                {claimImage && <div className="claim-image">
                  <img src={claimImage} alt="The picture to check" />
                  <button className="text-button" type="button" onClick={() => setClaimImage(null)} disabled={checkBusy}>
                    <X size={14} aria-hidden="true" /> Remove picture
                  </button>
                </div>}
                {imageProblem && <p className="action-error" role="alert">{imageProblem}</p>}
                <small>Up to three claims at a time. With a picture or link, you can add what you want checked.</small>
                <div className="check-actions">
                  <button className="primary" type="submit" disabled={checkBusy || (!claim.trim() && !claimImage)}>
                    {checkBusy ? 'Checking the reporting…' : 'Check against sample archive'}
                  </button>
                  <label className="outline upload">
                    <ImagePlus size={15} aria-hidden="true" /> {claimImage ? 'Change picture' : 'Add picture'}
                    <input type="file" accept="image/png,image/jpeg,image/webp" disabled={checkBusy} aria-label="Add a picture"
                      onChange={(event) => { addClaimImage(event.target.files[0]); event.target.value = ''; }} />
                  </label>
                </div>
              </form>
              {check && <section className="check-result" aria-live="polite">
                <ToolResult result={check} onOpen={openStory} onEvidence={openEvidence} />
                <Sources sources={citedSources([check])} onOpen={openEvidence} />
                <ToolTrace trace={check.trace} />
              </section>}
            </>}

          </div>
        </div>

        <Composer busy={chatBusy} onSend={send} options={orderedSuggestions} hidden={screen.view === 'check'} />
        <nav className="bottom-tabs" aria-label="Main navigation">
          <button className={screen.view === 'profile' ? 'tab selected' : 'tab'} type="button"
            aria-current={screen.view === 'profile' ? 'page' : undefined} onClick={() => go('profile')}>
            <UserRound size={19} strokeWidth={1.8} /><span>Profile</span>
          </button>
          <button className={screen.view === 'profile' ? 'tab' : 'tab selected'} type="button"
            aria-current={screen.view === 'profile' ? undefined : 'page'} onClick={openChat}>
            <Bot size={19} strokeWidth={1.8} /><span><em>ask</em> Khabri</span>
          </button>
        </nav>
      </section>
    </main>
  );
}
