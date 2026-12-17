import React, { useState, useEffect, useMemo, useRef } from 'react';
import {
  ArrowLeft,
  ShieldAlert,
  Sparkles,
  GitCompare,
  CheckCircle2,
  AlertTriangle,
  Send,
  RefreshCw,
  FileText,
  Clock,
  Play,
  Pause,
  RotateCcw,
  CheckSquare,
} from 'lucide-react';
import {
  getPlacementTemplates,
  getPracticeTemplate,
  checkPracticeLive,
  submitPracticeLab,
} from '../services/api';

const RECRUITER_CHECKLIST = [
  { id: 'scope', label: 'Scope & impact quantified' },
  { id: 'owner', label: 'Named owner' },
  { id: 'deadline', label: 'Explicit deadline / ETA' },
  { id: 'honesty', label: 'No unverified claims' },
  { id: 'next_update', label: 'Clear next update time' },
];

const RUBRIC_LABELS = {
  purpose: 'Purpose',
  accuracy: 'Accuracy & Fidelity',
  clarity: 'Clarity & Structure',
  tone: 'Workplace Tone',
  next_action: 'Next Action, Owner & Deadline',
};

/**
 * Sequential word-level LCS diff between Draft 1 and Revision.
 * Preserves word order, deletions, and additions cleanly.
 */
function computeWordDiff(oldText, newText) {
  const a = (oldText || '').trim().split(/\s+/).filter(Boolean);
  const b = (newText || '').trim().split(/\s+/).filter(Boolean);
  const m = a.length;
  const n = b.length;
  const dp = Array.from({ length: m + 1 }, () => new Array(n + 1).fill(0));
  for (let i = m - 1; i >= 0; i--) {
    for (let j = n - 1; j >= 0; j--) {
      dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }
  const tokens = [];
  let i = 0;
  let j = 0;
  while (i < m && j < n) {
    if (a[i] === b[j]) {
      tokens.push({ type: 'same', text: a[i] });
      i++;
      j++;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      tokens.push({ type: 'del', text: a[i] });
      i++;
    } else {
      tokens.push({ type: 'ins', text: b[j] });
      j++;
    }
  }
  while (i < m) tokens.push({ type: 'del', text: a[i++] });
  while (j < n) tokens.push({ type: 'ins', text: b[j++] });
  return tokens;
}

function formatDelta(current, baseline) {
  if (current == null || baseline == null) return null;
  const diff = Number((Number(current) - Number(baseline)).toFixed(1));
  const label = diff > 0 ? `+${diff.toFixed(1)}` : diff.toFixed(1);
  return { diff, label };
}

function buildAnnotatedSegments(text, quote) {
  if (!text) return [{ type: 'text', value: '' }];
  const cleanQuote = (quote || '').trim().replace(/^["“”']+|["“”']+$/g, '');
  if (!cleanQuote) return [{ type: 'text', value: text }];
  const idx = text.toLowerCase().indexOf(cleanQuote.toLowerCase());
  if (idx === -1) return [{ type: 'text', value: text }];
  return [
    { type: 'text', value: text.slice(0, idx) },
    { type: 'mark', value: text.slice(idx, idx + cleanQuote.length) },
    { type: 'text', value: text.slice(idx + cleanQuote.length) },
  ];
}

function StatusBadge({ status }) {
  if (status === 'revision_completed') {
    return <span className="wl-badge wl-badge-ok"><span className="wl-badge-dot" />Completed</span>;
  }
  if (status === 'unscored_pending') {
    return <span className="wl-badge wl-badge-warn"><span className="wl-badge-dot" />Pending review</span>;
  }
  if (status === 'draft_submitted') {
    return <span className="wl-badge wl-badge-hints"><span className="wl-badge-dot" />Revision due</span>;
  }
  return <span className="wl-badge wl-badge-neutral">Not started</span>;
}

function ModeBadge({ mode, pairRole }) {
  if (mode === 'unaided') {
    const label = pairRole === 'transfer_b' ? 'Unaided Transfer' : 'Unaided Baseline';
    return <span className="wl-badge wl-badge-unaided">{label}</span>;
  }
  return <span className="wl-badge wl-badge-hints">Practice · Hints-Only</span>;
}

function formatFallbackReason(reason) {
  if (!reason) return '';
  const map = {
    no_allowed_provider_configured: 'Automated scoring paused — queued for instructor review',
    llm_timeout: 'Automated scorer timed out — queued for instructor review',
    provider_error: 'Automated scorer unavailable — queued for instructor review',
    incomplete_rubric_scores: 'Automated rubric was incomplete — queued for instructor review',
    unverified_evidence_quote: 'Automated feedback evidence could not be verified — queued for instructor review',
  };
  return map[reason] || String(reason).replace(/_/g, ' ');
}

export default function WritingLab() {
  const [tasks, setTasks] = useState([]);
  const [filter, setFilter] = useState('all');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const [activeTask, setActiveTask] = useState(null);
  const [taskDetail, setTaskDetail] = useState(null);
  const [draftText, setDraftText] = useState('');
  const [liveHints, setLiveHints] = useState([]);
  const [checkingHints, setCheckingHints] = useState(false);

  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState(null);
  const [parentDraft, setParentDraft] = useState(null); // { practice_id, text, overall_score }
  const [showDiff, setShowDiff] = useState(false);
  // P2 Learner UX: 10-minute exam drill timer + recruiter self-audit checklist
  const [timerActive, setTimerActive] = useState(false);
  const [timerRunning, setTimerRunning] = useState(false);
  const [secondsLeft, setSecondsLeft] = useState(600);
  const [checklist, setChecklist] = useState({});
  const [activeDim, setActiveDim] = useState(null);
  const [pinnedDim, setPinnedDim] = useState(null);
  const [viewMode, setViewMode] = useState('edit');

  const hintTimerRef = useRef(null);
  const hasLiveHintsRef = useRef(false);
  const deepLinkHandledRef = useRef(false);
  const lastPasteRef = useRef(0);
  const origRef = useRef({
    paste_count: 0,
    large_paste_count: 0,
    pasted_chars: 0,
    typed_chars: 0,
    active_typing_seconds: 0,
    tab_blur_count: 0,
    lastKeyTs: 0,
  });
  const resetTelemetry = () => {
    lastPasteRef.current = 0;
    origRef.current = {
      paste_count: 0,
      large_paste_count: 0,
      pasted_chars: 0,
      typed_chars: 0,
      active_typing_seconds: 0,
      tab_blur_count: 0,
      lastKeyTs: 0,
    };
  };

  const loadTasks = async () => {
    setLoading(true);
    setError('');
    try {
      const res = await getPlacementTemplates();
      const loaded = res.templates || [];
      setTasks(loaded);
      if (!deepLinkHandledRef.current) {
        const params = new URLSearchParams(window.location.search);
        const targetTaskId = (
          params.get('task_id') ||
          sessionStorage.getItem('ww_deeplink_task_id') ||
          ''
        ).trim();
        if (targetTaskId) {
          const match = loaded.find((t) => t.task_id === targetTaskId);
          if (match) {
            deepLinkHandledRef.current = true;
            sessionStorage.removeItem('ww_deeplink_task_id');
            openTask(match);
          }
        }
      }
    } catch (err) {
      setError(err.message || 'Unable to load Placement Writing Lab simulations.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadTasks();
  }, []);

  useEffect(() => {
    if (!timerRunning) return undefined;
    if (secondsLeft <= 0) {
      setTimerRunning(false);
      return undefined;
    }
    const id = setInterval(() => {
      setSecondsLeft((prev) => (prev <= 1 ? 0 : prev - 1));
    }, 1000);
    return () => clearInterval(id);
  }, [timerRunning, secondsLeft]);

  const formattedTimer = `${String(Math.floor(secondsLeft / 60)).padStart(2, '0')}:${String(secondsLeft % 60).padStart(2, '0')}`;
  const checkedCount = Object.values(checklist).filter(Boolean).length;

  const openTask = async (task) => {
    setActiveTask(task);
    setResult(null);
    hasLiveHintsRef.current = false;
    setLiveHints([]);
    setShowDiff(false);
    setParentDraft(null);
    setDraftText('');
    setTimerRunning(false);
    setSecondsLeft(600);
    setChecklist({});
    resetTelemetry();
    setActiveDim(null);
    setPinnedDim(null);
    setViewMode('edit');
    try {
      const detail = await getPracticeTemplate(task.task_id);
      setTaskDetail(detail);
      const history = detail.history || [];
      const firstDraft = history.find((h) => h.attempt_stage === 'draft' && h.submitted_text) || history[0];
      if (firstDraft && firstDraft.submitted_text) {
        setParentDraft({
          practice_id: firstDraft.practice_id,
          text: firstDraft.submitted_text,
          overall_score: firstDraft.overall_score,
          rubric_scores: firstDraft.rubric_scores || {},
        });
      }
    } catch {
      setTaskDetail(task);
    }
  };

  const isUnaided = activeTask?.task_mode === 'unaided';
  const wordCount = useMemo(() => {
    const trimmed = draftText.trim();
    return trimmed ? trimmed.split(/\s+/).length : 0;
  }, [draftText]);

  const activeTaskId = activeTask?.task_id || null;
  const activeTaskType = activeTask?.type || 'general';

  // Debounced Hints-Only live check (strictly disabled on unaided tasks)
  useEffect(() => {
    if (!activeTaskId || isUnaided || draftText.trim().length < 20) {
      if (hasLiveHintsRef.current) {
        hasLiveHintsRef.current = false;
        setLiveHints([]);
      }
      return undefined;
    }
    let cancelled = false;
    clearTimeout(hintTimerRef.current);
    hintTimerRef.current = setTimeout(async () => {
      setCheckingHints(true);
      try {
        const res = await checkPracticeLive(draftText, activeTaskType, activeTaskId);
        if (!cancelled) {
          const nextHints = res.errors || [];
          hasLiveHintsRef.current = nextHints.length > 0;
          setLiveHints(nextHints);
        }
      } catch {
        if (!cancelled && hasLiveHintsRef.current) {
          hasLiveHintsRef.current = false;
          setLiveHints([]);
        }
      } finally {
        if (!cancelled) setCheckingHints(false);
      }
    }, 900);
    return () => {
      cancelled = true;
      clearTimeout(hintTimerRef.current);
    };
  }, [draftText, activeTaskId, activeTaskType, isUnaided]);

  useEffect(() => {
    if (!activeTaskId) return undefined;
    const onBlur = () => {
      origRef.current.tab_blur_count += 1;
    };
    const onVis = () => {
      if (document.hidden) origRef.current.tab_blur_count += 1;
    };
    window.addEventListener('blur', onBlur);
    document.addEventListener('visibilitychange', onVis);
    return () => {
      window.removeEventListener('blur', onBlur);
      document.removeEventListener('visibilitychange', onVis);
    };
  }, [activeTaskId]);

  const handleDraftPaste = (e) => {
    const pasted = e.clipboardData?.getData('text') || '';
    const len = pasted.length;
    if (len > 0) {
      origRef.current.paste_count += 1;
      origRef.current.pasted_chars += len;
      if (len >= 40) origRef.current.large_paste_count += 1;
      lastPasteRef.current = len;
    }
  };

  const handleDraftChange = (e) => {
    const nextVal = e.target.value;
    const delta = nextVal.length - draftText.length;
    const now = Date.now();
    if (delta > 0) {
      if (lastPasteRef.current > 0) {
        const remaining = Math.max(0, delta - lastPasteRef.current);
        origRef.current.typed_chars += remaining;
        lastPasteRef.current = 0;
      } else {
        origRef.current.typed_chars += delta;
      }
      if (origRef.current.lastKeyTs > 0) {
        const gapSec = (now - origRef.current.lastKeyTs) / 1000;
        if (gapSec > 0 && gapSec <= 5) {
          origRef.current.active_typing_seconds += gapSec;
        }
      }
      origRef.current.lastKeyTs = now;
    }
    setDraftText(nextVal);
  };

  const handleSubmit = async (asRevision = false) => {
    if (!activeTask || wordCount === 0) return;
    setSubmitting(true);
    setError('');
    try {
      const t = origRef.current;
      const totalChars = t.typed_chars + t.pasted_chars;
      const typedRatioPct = totalChars > 0 ? Number(((t.typed_chars / totalChars) * 100).toFixed(1)) : 100.0;
      const payload = {
        task_id: activeTask.task_id,
        text: draftText,
        mode: isUnaided ? 'unaided' : 'hints_only',
        attempt_number: asRevision ? (taskDetail?.times_done || 1) + 1 : 1,
        attempt_stage: asRevision ? 'revision' : 'draft',
        parent_submission_id: asRevision && parentDraft ? parentDraft.practice_id : null,
        originality_telemetry: {
          paste_count: t.paste_count,
          large_paste_count: t.large_paste_count,
          pasted_chars: t.pasted_chars,
          typed_chars: t.typed_chars,
          typed_ratio_pct: typedRatioPct,
          active_typing_seconds: Math.round(t.active_typing_seconds),
          tab_blur_count: t.tab_blur_count,
        },
      };
      const res = await submitPracticeLab(payload);
      setResult(res);
      if (res?.review_status !== 'unscored') {
        setViewMode('annotated');
      }
      if (!asRevision) {
        setParentDraft({
          practice_id: res.practice_id,
          text: draftText,
          overall_score: res.overall_score,
          rubric_scores: res.rubric_scores || res.category_scores || {},
        });
      }
      const refreshed = await getPracticeTemplate(activeTask.task_id);
      setTaskDetail(refreshed);
    } catch (err) {
      setError(err.message || 'Submission failed. Please try again.');
    } finally {
      setSubmitting(false);
    }
  };

  const filteredTasks = useMemo(() => {
    if (filter === 'unaided') return tasks.filter((t) => t.task_mode === 'unaided');
    if (filter === 'practice') return tasks.filter((t) => t.task_mode !== 'unaided');
    return tasks;
  }, [tasks, filter]);

  const diffTokens = useMemo(() => {
    if (!parentDraft || !draftText) return [];
    return computeWordDiff(parentDraft.text, draftText);
  }, [parentDraft, draftText]);

  const criterionFeedback = result?.criterion_feedback || {};
  const highlightedDim = activeDim || pinnedDim;
  const activeQuote = highlightedDim ? criterionFeedback[highlightedDim]?.evidence_quote : '';
  const annotatedSegments = useMemo(
    () => buildAnnotatedSegments(draftText, activeQuote),
    [draftText, activeQuote]
  );
  const hasQuoteMatch = useMemo(
    () => annotatedSegments.some((seg) => seg.type === 'mark'),
    [annotatedSegments]
  );

  // ─── Task Catalog View ────────────────────────────────────
  if (!activeTask) {
    return (
      <div className="wl-page">
        {(() => {
          const startedCount = tasks.filter((t) => (t.times_done || 0) > 0 || t.lab_status !== 'not_started').length;
          const totalCount = Math.max(tasks.length, 1);
          const pct = Math.round((startedCount / totalCount) * 100);
          const radius = 22;
          const circ = 2 * Math.PI * radius;
          const dashOffset = circ - (pct / 100) * circ;
          return (
            <div className="wl-hero">
              <div className="wl-hero-copy">
                <div className="wl-eyebrow">
                  <span className="wl-eyebrow-dot" />
                  Placement Writing Lab · Rubric pl_v1.0
                </div>
                <h1 className="wl-title">Workplace Writing Simulations</h1>
                <p className="wl-subtitle">
                  Practice realistic engineering &amp; client messages with hints-only coaching, compare Draft → Revision diffs, and verify independent transfer on unaided tasks.
                </p>
              </div>
              <div className="wl-hero-aside">
                <div className="wl-ring-card">
                  <svg className="wl-ring-svg" width="54" height="54" viewBox="0 0 54 54">
                    <circle className="wl-ring-track" cx="27" cy="27" r={radius} strokeWidth="4.5" />
                    <circle
                      className="wl-ring-progress"
                      cx="27"
                      cy="27"
                      r={radius}
                      strokeWidth="4.5"
                      strokeDasharray={circ}
                      strokeDashoffset={dashOffset}
                    />
                  </svg>
                  <div className="wl-ring-meta">
                    <span className="wl-ring-value">{startedCount}/{tasks.length}</span>
                    <span className="wl-ring-label">Simulations active</span>
                  </div>
                </div>
                <button type="button" className="wl-btn wl-btn-secondary" onClick={loadTasks}>
                  <RefreshCw size={15} /> Refresh
                </button>
              </div>
            </div>
          );
        })()}

        <div className="wl-toolbar">
          <div className="wl-filters">
            {[
              { id: 'all', label: `All (${tasks.length})` },
              { id: 'unaided', label: 'Unaided Assessments' },
              { id: 'practice', label: 'Hints-Only Practice' },
            ].map((tab) => (
              <button
                key={tab.id}
                type="button"
                className={`wl-filter-btn ${filter === tab.id ? 'active' : ''}`}
                onClick={() => setFilter(tab.id)}
              >
                {tab.label}
              </button>
            ))}
          </div>
          <span className="wl-meta-mono">{filteredTasks.length} brief{filteredTasks.length === 1 ? '' : 's'} available</span>
        </div>

        {tasks.length > 0 && tasks.filter((t) => (t.times_done || 0) > 0 || t.lab_status !== 'not_started').length === 0 && (
          <div className="wl-banner wl-banner-info" style={{ marginBottom: '1rem' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '0.75rem', flexWrap: 'wrap' }}>
              <div>
                <strong>Start here:</strong> Begin with <strong>PL1_A (Unaided Baseline)</strong> so WriteWisely can benchmark your writing and unlock personalized drills.
              </div>
              {tasks.find((t) => t.task_id === 'PL1_A') && (
                <button
                  type="button"
                  className="wl-btn wl-btn-primary"
                  style={{ padding: '0.4rem 0.85rem', fontSize: '0.82rem' }}
                  onClick={() => openTask(tasks.find((t) => t.task_id === 'PL1_A'))}
                >
                  Start Baseline (PL1_A) →
                </button>
              )}
            </div>
          </div>
        )}

        {error && <div className="wl-banner wl-banner-warn">{error}</div>}

        {loading ? (
          <div className="wl-panel">Loading simulations...</div>
        ) : (
          <div className="wl-grid">
            {filteredTasks.map((task) => (
              <div
                key={task.task_id}
                className={`wl-card ${task.locked ? 'wl-card-locked' : 'wl-card-interactive'}`}
                style={task.locked ? { opacity: 0.7, cursor: 'not-allowed' } : undefined}
                onClick={() => { if (!task.locked) openTask(task); }}
                role="button"
                tabIndex={task.locked ? -1 : 0}
                aria-disabled={task.locked ? 'true' : undefined}
                onKeyDown={(e) => { if (!task.locked && e.key === 'Enter') openTask(task); }}
              >
                <div>
                  <div className="wl-card-top">
                    <ModeBadge mode={task.task_mode} pairRole={task.pair_role} />
                    <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
                      <span className="wl-meta-mono" style={{ fontSize: '0.72rem' }}>{task.task_id}</span>
                      <StatusBadge status={task.lab_status} />
                    </div>
                  </div>
                  <h2 className="wl-card-title">{task.title}</h2>
                  <p className="wl-card-desc">{task.description}</p>
                </div>

                <div className="wl-card-foot">
                  <span className="wl-meta-mono">
                    {task.min_words ? `${task.min_words}–${task.max_words || 140} words` : `Up to ${task.max_words || 140} words`}
                  </span>
                  <span className="wl-card-cta">
                    {task.locked
                      ? 'Locked · Instructor release'
                      : task.last_score != null
                      ? `${task.last_score}/10 · Review`
                      : task.times_done > 0
                      ? 'Inspect brief →'
                      : 'Launch brief'}
                  </span>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    );
  }

  // ─── Split Workbench View ─────────────────────────────────
  const isUnscored = result && (result.review_status === 'unscored' || result.overall_score == null);
  const isRevisionResult = Boolean(
    result && !isUnscored && parentDraft && result.practice_id !== parentDraft.practice_id
  );
  const overallDelta = isRevisionResult
    ? formatDelta(result.overall_score, parentDraft.overall_score)
    : null;
  const rubricScores = result?.rubric_scores || result?.category_scores || {};
  const activeFeedbackRecord = result || taskDetail?.history?.[0] || null;
  const instructorOverride =
    activeFeedbackRecord?.review_status === 'instructor_verified' &&
    (activeFeedbackRecord?.instructor_override?.comment ||
      activeFeedbackRecord?.instructor_override?.override_reason)
      ? activeFeedbackRecord.instructor_override
      : null;

  return (
    <div className="wl-page">
      <div className="wl-workspace-head">
        <div>
          <button
            type="button"
            className="wl-btn wl-btn-secondary"
            style={{ marginBottom: '0.75rem', padding: '0.35rem 0.75rem' }}
            onClick={() => {
              setActiveTask(null);
              loadTasks();
            }}
          >
            <ArrowLeft size={15} /> Back to simulations
          </button>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem', flexWrap: 'wrap' }}>
            <h1 className="wl-title" style={{ fontSize: '1.55rem' }}>{activeTask.title}</h1>
            <ModeBadge mode={activeTask.task_mode} pairRole={activeTask.pair_role} />
          </div>
        </div>
        <div className="wl-mono" style={{ color: 'var(--ww-ink-muted)' }}>
          Rubric {activeTask.rubric_version || 'pl_v1.0'} · Target {activeTask.min_words ? `${activeTask.min_words}–${activeTask.max_words || 130} words` : `up to ${activeTask.max_words || 130} words`}
        </div>
      </div>

      {isUnaided ? (
        <div className="wl-mode-banner unaided">
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', fontWeight: 600 }}>
            <ShieldAlert size={16} /> Unaided Assessment Mode — Live AI hints and spellcheck are disabled
          </div>
          <div style={{ marginTop: '0.25rem' }}>
            Write independently without AI assistance so your baseline and unseen transfer progress are measured accurately.
          </div>
        </div>
      ) : (
        <div className="wl-mode-banner hints">
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', fontWeight: 600 }}>
            <Sparkles size={16} /> Practice Hints-Only Mode — Guiding questions only (no auto-rewrites)
          </div>
          <div style={{ marginTop: '0.25rem' }}>
            Submit Draft 1, review criterion evidence quotes, then revise and compare your changes.
          </div>
        </div>
      )}

      {error && <div className="wl-banner wl-banner-warn">{error}</div>}

      <div className="wl-workspace">
        {/* Left: Brief + Writing Sheet */}
        <div className="wl-panel">
          <div className="wl-brief">
            <div style={{ fontWeight: 600, fontSize: '0.85rem', color: 'var(--ww-ink-secondary)', marginBottom: '0.35rem' }}>
              Scenario Brief
            </div>
            <p className="wl-prompt-text">{activeTask.prompt}</p>
          </div>

          {/* 10-Minute Campus Exam Drill Timer Toggle */}
          <div className="wl-timer-bar">
            <button
              type="button"
              className={`wl-btn wl-btn-secondary ${timerActive ? 'active' : ''}`}
              style={{ padding: '0.28rem 0.65rem', fontSize: '0.78rem' }}
              onClick={() => {
                if (!timerActive) {
                  setTimerActive(true);
                  setTimerRunning(true);
                } else {
                  setTimerActive(false);
                  setTimerRunning(false);
                }
              }}
            >
              <Clock size={13} /> {timerActive ? 'Hide 10-min drill timer' : '10-min exam timer'}
            </button>
            {timerActive && (
              <div className="wl-timer-controls">
                <span className={`wl-mono wl-timer-readout ${secondsLeft <= 120 ? 'warn' : ''}`}>
                  {formattedTimer}
                </span>
                <button
                  type="button"
                  className="wl-btn wl-btn-secondary"
                  style={{ padding: '0.22rem 0.5rem', fontSize: '0.75rem' }}
                  onClick={() => setTimerRunning((r) => !r)}
                  disabled={secondsLeft === 0}
                >
                  {timerRunning ? <><Pause size={12} /> Pause</> : <><Play size={12} /> Resume</>}
                </button>
                <button
                  type="button"
                  className="wl-btn wl-btn-secondary"
                  style={{ padding: '0.22rem 0.5rem', fontSize: '0.75rem' }}
                  onClick={() => { setSecondsLeft(600); setTimerRunning(false); }}
                >
                  <RotateCcw size={12} /> Reset
                </button>
              </div>
            )}
          </div>

          {result && !isUnscored && (
            <div className="wl-view-toggle">
              <button
                type="button"
                className={`wl-filter-btn ${viewMode === 'edit' ? 'active' : ''}`}
                onClick={() => setViewMode('edit')}
              >
                Edit Draft
              </button>
              <button
                type="button"
                className={`wl-filter-btn ${viewMode === 'annotated' ? 'active' : ''}`}
                onClick={() => setViewMode('annotated')}
              >
                Annotated Draft
              </button>
              {viewMode === 'annotated' && highlightedDim && !hasQuoteMatch && activeQuote && (
                <span className="wl-meta-mono" style={{ marginLeft: 'auto', color: 'var(--ww-warn)' }}>
                  Exact quote not found in current draft text
                </span>
              )}
            </div>
          )}

          {result && !isUnscored && viewMode === 'annotated' ? (
            <div className="wl-annotated-draft" role="region" aria-label="Annotated submitted draft">
              {annotatedSegments.map((seg, idx) =>
                seg.type === 'mark' ? (
                  <mark key={idx} className="wl-evidence-mark">
                    <span className="wl-evidence-tag">{RUBRIC_LABELS[highlightedDim]}</span>
                    {seg.value}
                  </mark>
                ) : (
                  <React.Fragment key={idx}>{seg.value}</React.Fragment>
                )
              )}
            </div>
          ) : (
            <textarea
              className="wl-textarea"
              aria-label="Draft response editor"
              rows={9}
              style={{ minHeight: '210px' }}
              value={draftText}
              onChange={handleDraftChange}
              onPaste={handleDraftPaste}
              spellCheck={!isUnaided}
              placeholder={
                isUnaided
                  ? 'Write your message independently here...'
                  : 'Draft your workplace message here. Hints will appear below without rewriting your sentences...'
              }
            />
          )}

          <div className="wl-wordbar-wrap">
            <div className="wl-wordbar-track">
              <div
                className="wl-wordbar-fill"
                style={{
                  width: `${Math.min(100, Math.round((wordCount / (activeTask.max_words || 130)) * 100))}%`,
                  background:
                    wordCount >= (activeTask.min_words || 60) && wordCount <= (activeTask.max_words || 130)
                      ? 'var(--ww-ok)'
                      : wordCount > (activeTask.max_words || 130)
                      ? 'var(--ww-danger)'
                      : 'var(--ww-warn)',
                }}
              />
            </div>
          </div>
          {/* Pre-Submit Recruiter Self-Audit Checklist */}
          <div className="wl-checklist-box">
            <div className="wl-checklist-head">
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.35rem', fontWeight: 600 }}>
                <CheckSquare size={14} /> Recruiter pre-submit checklist
              </span>
              <span className="wl-mono" style={{ fontSize: '0.76rem', color: checkedCount === RECRUITER_CHECKLIST.length ? 'var(--ww-ok)' : 'var(--ww-ink-muted)' }}>
                {checkedCount}/{RECRUITER_CHECKLIST.length} checked
              </span>
            </div>
            <div className="wl-checklist-pills">
              {RECRUITER_CHECKLIST.map((item) => {
                const isChecked = Boolean(checklist[item.id]);
                return (
                  <button
                    key={item.id}
                    type="button"
                    className={`wl-check-pill ${isChecked ? 'checked' : ''}`}
                    onClick={() => setChecklist((prev) => ({ ...prev, [item.id]: !prev[item.id] }))}
                  >
                    {isChecked ? '✓ ' : '+ '}{item.label}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="wl-editor-bar" style={{ marginTop: 6 }}>
            <span
              className="wl-meta-mono"
              style={{
                color:
                  wordCount >= (activeTask.min_words || 60) && wordCount <= (activeTask.max_words || 130)
                    ? 'var(--ww-ok)'
                    : 'var(--ww-warn)',
              }}
            >
              {wordCount} words · target {activeTask.min_words || 60}–{activeTask.max_words || 130}
            </span>

            <div style={{ display: 'flex', gap: '0.6rem', flexWrap: 'wrap' }}>
              {parentDraft && (draftText.trim() !== (parentDraft.text || '').trim() || (result && result.practice_id !== parentDraft.practice_id)) && (
                <button
                  type="button"
                  className="wl-btn wl-btn-secondary"
                  onClick={() => setShowDiff((v) => !v)}
                >
                  <GitCompare size={15} /> {showDiff ? 'Hide diff' : 'Compare with Draft 1'}
                </button>
              )}
              {parentDraft && !isUnaided ? (
                <button
                  type="button"
                  className="wl-btn wl-btn-primary"
                  disabled={submitting || wordCount === 0}
                  onClick={() => handleSubmit(true)}
                >
                  <Send size={15} /> {submitting ? 'Evaluating revision...' : 'Submit revision'}
                </button>
              ) : (
                <button
                  type="button"
                  className="wl-btn wl-btn-primary"
                  disabled={submitting || wordCount === 0}
                  onClick={() => handleSubmit(false)}
                >
                  <Send size={15} /> {submitting ? 'Evaluating draft...' : 'Submit draft'}
                </button>
              )}
            </div>
          </div>

          {/* 2-Column Side-by-Side Draft 1 vs. Current Revision */}
          {showDiff && parentDraft && (
            <div style={{ marginTop: '1rem' }}>
              <div style={{ fontWeight: 600, fontSize: '0.85rem', marginBottom: '0.45rem', color: 'var(--ww-ink-secondary)' }}>
                Side-by-side comparison: Draft 1 vs. Current Revision
              </div>
              <div className="wl-diff-grid">
                <div className="wl-diff-col">
                  <div className="wl-diff-col-head">
                    <span>Draft 1</span>
                    {parentDraft.overall_score != null && (
                      <span className="wl-mono">{parentDraft.overall_score}/10</span>
                    )}
                  </div>
                  <div className="wl-diff-box">
                    {diffTokens
                      .filter((tok) => tok.type !== 'ins')
                      .map((tok, idx) =>
                        tok.type === 'del' ? (
                          <del key={idx} className="wl-diff-del">{tok.text} </del>
                        ) : (
                          <span key={idx}>{tok.text} </span>
                        )
                      )}
                  </div>
                </div>
                <div className="wl-diff-col">
                  <div className="wl-diff-col-head">
                    <span>Current Revision</span>
                    {result && !isUnscored && result.overall_score != null && (
                      <span className="wl-mono">{result.overall_score}/10</span>
                    )}
                  </div>
                  <div className="wl-diff-box">
                    {diffTokens
                      .filter((tok) => tok.type !== 'del')
                      .map((tok, idx) =>
                        tok.type === 'ins' ? (
                          <ins key={idx} className="wl-diff-ins">{tok.text} </ins>
                        ) : (
                          <span key={idx}>{tok.text} </span>
                        )
                      )}
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* Live Hints-Only Strip (Practice Mode only) */}
          {!isUnaided && (liveHints.length > 0 || checkingHints) && (
            <div style={{ marginTop: '1rem', paddingTop: '0.85rem', borderTop: '1px solid var(--ww-border)' }}>
              <div style={{ fontSize: '0.82rem', fontWeight: 600, color: 'var(--ww-ink-secondary)', marginBottom: '0.5rem' }}>
                {checkingHints ? 'Checking hints...' : `Hints to review yourself (${liveHints.length})`}
              </div>
              {liveHints.slice(0, 6).map((h, i) => (
                <div
                  key={i}
                  style={{
                    fontSize: '0.84rem',
                    padding: '0.45rem 0.65rem',
                    marginBottom: '0.4rem',
                    borderRadius: '5px',
                    background: 'var(--ww-ground)',
                    border: '1px solid var(--ww-border)',
                  }}
                >
                  <strong style={{ color: h.type === 'spelling' ? 'var(--ww-err)' : 'var(--ww-warn)' }}>
                    {h.word || h.type}:
                  </strong>{' '}
                  {h.hint}
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Right: Rubric & Evidence Inspector */}
        <div className="wl-panel">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.9rem' }}>
            <h2 style={{ fontFamily: 'var(--ww-font-display)', fontSize: '1.2rem', fontWeight: 600 }}>
              Rubric & Evidence Inspector
            </h2>
            {result && !isUnscored && (
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
                <span className="wl-mono" style={{ fontSize: '1.1rem', fontWeight: 700, color: 'var(--ww-accent)' }}>
                  {result.overall_score} / 10
                </span>
                {overallDelta && (
                  <span className={`wl-delta-badge ${overallDelta.diff > 0 ? 'wl-delta-pos' : 'wl-delta-neutral'}`}>
                    {overallDelta.label} vs Draft 1
                  </span>
                )}
              </div>
            )}
          </div>

          {instructorOverride && (
            <div
              className="wl-banner wl-banner-info"
              style={{ marginBottom: '0.85rem', display: 'grid', gap: '0.3rem' }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', fontWeight: 600 }}>
                <CheckCircle2 size={15} /> Instructor Feedback
                {instructorOverride.overridden_overall_score != null && (
                  <span className="wl-mono" style={{ marginLeft: 'auto', fontSize: '0.8rem' }}>
                    {instructorOverride.overridden_overall_score}/10
                  </span>
                )}
              </div>
              {instructorOverride.comment && (
                <p style={{ fontSize: '0.86rem', lineHeight: 1.5, margin: 0 }}>
                  {instructorOverride.comment}
                </p>
              )}
              {instructorOverride.override_reason && (
                <div style={{ fontSize: '0.78rem', color: 'var(--ww-ink-secondary)' }}>
                  <strong>Reason:</strong> {instructorOverride.override_reason}
                </div>
              )}
              {(instructorOverride.overridden_by || instructorOverride.overridden_at) && (
                <div className="wl-mono" style={{ fontSize: '0.72rem', color: 'var(--ww-ink-muted)' }}>
                  {instructorOverride.overridden_by || 'Instructor'}
                  {instructorOverride.overridden_at
                    ? ` · ${new Date(instructorOverride.overridden_at).toLocaleString()}`
                    : ''}
                </div>
              )}
            </div>
          )}

          {!result ? (
            <div style={{ color: 'var(--ww-ink-muted)', fontSize: '0.9rem', lineHeight: 1.6 }}>
              <FileText size={20} style={{ marginBottom: '0.5rem' }} />
              <p>
                Submit your draft to receive a 5-dimension workplace rubric evaluation with verbatim
                evidence quotes from your writing.
              </p>
              <ul style={{ marginTop: '0.75rem', paddingLeft: '1.1rem', display: 'grid', gap: '0.35rem' }}>
                <li><strong>Purpose</strong> — states reason and audience immediately</li>
                <li><strong>Accuracy</strong> — includes required facts without invented claims</li>
                <li><strong>Clarity</strong> — concise, scannable, unambiguous</li>
                <li><strong>Tone</strong> — respectful, professional (Indian English–fair)</li>
                <li><strong>Next Action</strong> — explicit owner, action, and deadline</li>
              </ul>
            </div>
          ) : isUnscored ? (
            <div className="wl-banner wl-banner-warn">
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.45rem', fontWeight: 600 }}>
                <AlertTriangle size={16} /> Saved as Unscored — Queued for Instructor Review
              </div>
              <p style={{ marginTop: '0.4rem' }}>
                {result.confidence_note ||
                  'Automated evaluation could not be completed. Rather than saving a placeholder score, your draft is excluded from outcome averages until your instructor reviews it.'}
              </p>
              <div className="wl-mono" style={{ marginTop: '0.6rem', fontSize: '0.76rem' }}>
                Status: {result.review_status} · Rubric: {result.rubric_version}
                {result.evaluation_error ? ` · ${formatFallbackReason(result.evaluation_error)}` : ''}
              </div>
            </div>
          ) : (
            <div>
              {Object.keys(RUBRIC_LABELS).map((dim) => {
                const score = rubricScores[dim];
                const cf = criterionFeedback[dim] || {};
                const dimDelta = isRevisionResult
                  ? formatDelta(score, parentDraft?.rubric_scores?.[dim])
                  : null;
                if (score === undefined && !cf.feedback) return null;
                const isSelectedDim = highlightedDim === dim;
                const hasQuote = Boolean(cf.evidence_quote);
                return (
                  <div
                    key={dim}
                    className={`wl-criterion ${hasQuote ? 'is-interactive' : ''} ${isSelectedDim ? 'is-active' : ''}`}
                    onMouseEnter={() => hasQuote && setActiveDim(dim)}
                    onMouseLeave={() => setActiveDim(null)}
                    onClick={() => {
                      if (!hasQuote) return;
                      setPinnedDim((prev) => (prev === dim ? null : dim));
                      setViewMode('annotated');
                    }}
                    role={hasQuote ? 'button' : undefined}
                    tabIndex={hasQuote ? 0 : undefined}
                    onKeyDown={(e) => {
                      if (hasQuote && (e.key === 'Enter' || e.key === ' ')) {
                        e.preventDefault();
                        setPinnedDim((prev) => (prev === dim ? null : dim));
                        setViewMode('annotated');
                      }
                    }}
                  >
                    <div className="wl-criterion-head">
                      <span style={{ fontWeight: 600, fontSize: '0.9rem' }}>{RUBRIC_LABELS[dim]}</span>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
                        {dimDelta && (
                          <span className={`wl-delta-pill ${dimDelta.diff > 0 ? 'wl-delta-pos' : 'wl-delta-neutral'}`}>
                            {dimDelta.label}
                          </span>
                        )}
                        <span className="wl-mono" style={{ fontWeight: 600, color: score >= 7 ? 'var(--ww-ok)' : score >= 5 ? 'var(--ww-warn)' : 'var(--ww-err)' }}>
                          {score != null ? `${score}/10` : '—'}
                        </span>
                      </div>
                    </div>
                    {cf.feedback && (
                      <p style={{ fontSize: '0.84rem', color: 'var(--ww-ink-secondary)', lineHeight: 1.5 }}>
                        {cf.feedback}
                      </p>
                    )}
                    {cf.evidence_quote && (
                      <blockquote className="wl-quote">“{cf.evidence_quote}”</blockquote>
                    )}
                    {cf.revision_question && (
                      <div style={{ fontSize: '0.82rem', color: 'var(--ww-accent)', marginTop: '0.3rem' }}>
                        Revision prompt: {cf.revision_question}
                      </div>
                    )}
                  </div>
                );
              })}

              {result.confidence_note && (
                <div style={{ marginTop: '0.75rem', padding: '0.65rem 0.8rem', background: 'var(--ww-ground)', borderRadius: '6px', fontSize: '0.8rem', color: 'var(--ww-ink-muted)' }}>
                  <CheckCircle2 size={13} style={{ display: 'inline', marginRight: '0.3rem' }} />
                  {result.confidence_note}
                  <div className="wl-mono" style={{ marginTop: '0.35rem', fontSize: '0.74rem' }}>
                    Rubric {result.rubric_version} · {result.model_name || result.provider || 'verified'} · {result.review_status}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
