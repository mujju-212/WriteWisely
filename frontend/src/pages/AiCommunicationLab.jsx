import React, { useState, useRef, useEffect, useMemo } from 'react';
import {
  Sparkles,
  Layers,
  ShieldCheck,
  AlertTriangle,
  CheckCircle2,
  XCircle,
  Play,
  GitCompare,
  BookmarkPlus,
  Send,
  Info,
  HelpCircle,
  Check,
  Copy,
  RotateCcw,
  Trash2,
  ArrowUpRight,
} from 'lucide-react';
import {
  getAiLabMissions,
  getAiLabMission,
  getAiLabInterests,
  updateAiLabInterests,
  createAiLabAttempt,
  runAiLabAttempt,
  submitAiLabAttempt,
  getAiLabPatterns,
  saveAiLabPattern,
  deleteAiLabPattern,
} from '../services/api';

const DEFAULT_MISSION_ID = 'AIC_F3_SHIPMENT';

export default function AiCommunicationLab() {
  const [loading, setLoading] = useState(true);
  const [switchingMission, setSwitchingMission] = useState(false);
  const [error, setError] = useState('');
  const [missionsList, setMissionsList] = useState([]);
  const [activeMissionId, setActiveMissionId] = useState(DEFAULT_MISSION_ID);
  const [mission, setMission] = useState(null);
  const [attempt, setAttempt] = useState(null);
  const [runs, setRuns] = useState([]);
  const [latestDiff, setLatestDiff] = useState(null);
  const [remainingRuns, setRemainingRuns] = useState(15);
  const [maxRuns, setMaxRuns] = useState(15);

  const [interests, setInterests] = useState(['student_placement']);
  const [availableTracks, setAvailableTracks] = useState([]);
  const [savingInterest, setSavingInterest] = useState(false);

  const [selectedCards, setSelectedCards] = useState(['C1', 'C5']);
  const [promptText, setPromptText] = useState('');
  const [predictedFailure, setPredictedFailure] = useState('');
  const [critiqueText, setCritiqueText] = useState('');
  const [finalNoteText, setFinalNoteText] = useState('');

  const [activeRunIdx, setActiveRunIdx] = useState(0);
  const [compareMode, setCompareMode] = useState(false);
  const compareSectionRef = useRef(null);
  const draftsByMissionRef = useRef({});
  const activeMissionIdRef = useRef(DEFAULT_MISSION_ID);
  const switchTokenRef = useRef(0);
  const MISSION_LABELS = {
    AIC_F3_SHIPMENT: 'M1 · Shipment Update',
    AIC_F4_CLIENT_ESCALATION: 'M2 · Client Escalation',
    AIC_F5_MEETING_ACTIONS: 'M3 · Standup Action Register',
  };
  const [showHints, setShowHints] = useState(false);

  const [running, setRunning] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [evaluation, setEvaluation] = useState(null);

  const [patterns, setPatterns] = useState([]);
  const [showPatternForm, setShowPatternForm] = useState(false);
  const [patternTitle, setPatternTitle] = useState('');
  const [patternWhenNot, setPatternWhenNot] = useState('');
  const [savingPattern, setSavingPattern] = useState(false);
  const [patternSavedMsg, setPatternSavedMsg] = useState('');

  const applyMissionDetail = (detail) => {
    const defCards = detail.mission?.default_selected_cards?.length ? detail.mission.default_selected_cards : ['C1', 'C5'];
    setMission(detail.mission);
    setRemainingRuns(detail.remaining_runs ?? 15);
    setMaxRuns(detail.max_runs ?? 15);
    setLatestDiff(detail.latest_diff || null);
    setCompareMode(false);
    setShowHints(false);
    setPatternSavedMsg('');

    if (detail.attempt) {
      setAttempt(detail.attempt);
      setPromptText(detail.attempt.prompt_text || detail.mission.starter_prompt || '');
      setSelectedCards(Array.isArray(detail.attempt.selected_card_ids) ? detail.attempt.selected_card_ids : defCards);
      setPredictedFailure(detail.attempt.predicted_failure || '');
      setCritiqueText(detail.attempt.critique_text || '');
      setFinalNoteText(detail.attempt.final_note_text || '');
      setEvaluation(detail.attempt.evaluation || null);
    } else {
      setAttempt(null);
      setPromptText(detail.mission.starter_prompt || '');
      setSelectedCards(defCards);
      setPredictedFailure('');
      setCritiqueText('');
      setFinalNoteText('');
      setEvaluation(null);
    }
    const loadedRuns = detail.runs || [];
    setRuns(loadedRuns);
    setActiveRunIdx(loadedRuns.length > 0 ? loadedRuns.length - 1 : 0);
  };

  useEffect(() => {
    let cancelled = false;
    async function load() {
      setLoading(true);
      setError('');
      try {
        const [listRes, detail, interestRes, patRes] = await Promise.all([
          getAiLabMissions(),
          getAiLabMission(DEFAULT_MISSION_ID),
          getAiLabInterests(),
          getAiLabPatterns(),
        ]);
        if (cancelled) return;
        setMissionsList(listRes.missions || []);
        setAvailableTracks(interestRes.available_tracks || []);
        setInterests(interestRes.selected_role_track_ids || ['student_placement']);
        setPatterns(patRes.patterns || []);
        applyMissionDetail(detail);
      } catch (err) {
        if (!cancelled) setError(err.message || 'Unable to load AI Communication Lab.');
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    load();
    return () => { cancelled = true; };
  }, []);

  const handleSelectMission = async (missionId) => {
    if (!missionId || missionId === activeMissionId || switchingMission || running || submitting) return;
    if (activeMissionId) {
      draftsByMissionRef.current[activeMissionId] = {
        promptText,
        predictedFailure,
        critiqueText,
        finalNoteText,
        selectedCards,
      };
    }
    const token = ++switchTokenRef.current;
    setSwitchingMission(true);
    setError('');
    try {
      const detail = await getAiLabMission(missionId);
      if (switchTokenRef.current !== token) return;
      activeMissionIdRef.current = missionId;
      setActiveMissionId(missionId);
      applyMissionDetail(detail);
      const savedDraft = draftsByMissionRef.current[missionId];
      if (savedDraft && detail.attempt?.status !== 'submitted') {
        if (savedDraft.promptText !== undefined) setPromptText(savedDraft.promptText);
        if (savedDraft.predictedFailure !== undefined) setPredictedFailure(savedDraft.predictedFailure);
        if (savedDraft.critiqueText !== undefined) setCritiqueText(savedDraft.critiqueText);
        if (savedDraft.finalNoteText !== undefined) setFinalNoteText(savedDraft.finalNoteText);
        if (Array.isArray(savedDraft.selectedCards)) setSelectedCards(savedDraft.selectedCards);
      }
    } catch (err) {
      if (switchTokenRef.current === token) {
        setError(err.message || 'Unable to switch mission.');
      }
    } finally {
      if (switchTokenRef.current === token) {
        setSwitchingMission(false);
      }
    }
  };

  const toggleCard = (cardId) => {
    if (attempt?.status === 'submitted') return;
    setSelectedCards((prev) =>
      prev.includes(cardId) ? prev.filter((id) => id !== cardId) : [...prev, cardId]
    );
  };

  const toggleInterest = async (trackId) => {
    const prevInterests = interests;
    const next = interests.includes(trackId)
      ? interests.filter((id) => id !== trackId)
      : [...interests, trackId];
    const safeNext = next.length ? next : ['student_placement'];
    setInterests(safeNext);
    setSavingInterest(true);
    try {
      await updateAiLabInterests(safeNext);
    } catch (err) {
      setInterests(prevInterests);
      setError(err?.message || 'Unable to save track interest preference.');
    } finally {
      setSavingInterest(false);
    }
  };

  const selectedCardObjects = useMemo(() => {
    if (!mission?.source_cards) return [];
    const byId = new Map(mission.source_cards.map((c) => [c.card_id, c]));
    return selectedCards.map((id) => byId.get(id)).filter(Boolean);
  }, [mission, selectedCards]);

  const contextPreviewText = useMemo(() => {
    return selectedCardObjects
      .map((c) => `[${c.card_id} | ${c.timestamp} | ${c.source_type}] ${c.title}: ${c.excerpt}`)
      .join('\n');
  }, [selectedCardObjects]);

  const estimatedContextTokens = useMemo(() => {
    if (!contextPreviewText) return 0;
    return Math.max(1, Math.ceil(contextPreviewText.length / 4));
  }, [contextPreviewText]);

  const ensureAttemptId = async () => {
    if (attempt?.attempt_id) return attempt.attempt_id;
    const res = await createAiLabAttempt({
      mission_id: mission.mission_id,
      prompt_text: promptText,
      selected_card_ids: selectedCards,
      predicted_failure: predictedFailure,
    });
    setAttempt(res.attempt);
    return res.attempt.attempt_id;
  };

  const nextRunLabel = useMemo(() => {
    const letters = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ';
    return letters[runs.length % letters.length] || `R${runs.length + 1}`;
  }, [runs.length]);

  const handleRunModel = async () => {
    if (!mission || !promptText.trim() || running || attempt?.status === 'submitted') return;
    const runMissionId = mission.mission_id;
    setRunning(true);
    setError('');
    try {
      const attemptId = await ensureAttemptId();
      const idemKey = `run_${attemptId}_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
      const res = await runAiLabAttempt(attemptId, {
        prompt_text: promptText,
        selected_card_ids: selectedCards,
        predicted_failure: predictedFailure,
        run_label: nextRunLabel,
        idempotency_key: idemKey,
      });
      if (activeMissionIdRef.current !== runMissionId) return;
      const updatedRuns = [...runs, res.run];
      setRuns(updatedRuns);
      setActiveRunIdx(updatedRuns.length - 1);
      if (res.latest_diff) setLatestDiff(res.latest_diff);
      if (typeof res.remaining_runs === 'number') setRemainingRuns(res.remaining_runs);
      if (!finalNoteText.trim() && res.run?.output_text) {
        setFinalNoteText(res.run.output_text);
      }
    } catch (err) {
      if (activeMissionIdRef.current === runMissionId) {
        setError(err.message || 'Model run failed.');
      }
    } finally {
      setRunning(false);
    }
  };

  const handleSubmitAttempt = async (e) => {
    e.preventDefault();
    if (!mission || submitting || attempt?.status === 'submitted') return;
    if (critiqueText.trim().length < 5 || finalNoteText.trim().length < 10) {
      setError('Please add your critique (at least 5 characters) and your verified final note (at least 10 characters).');
      return;
    }
    const submitMissionId = mission.mission_id;
    const boundRun = runs[activeRunIdx] || runs[runs.length - 1] || null;
    setSubmitting(true);
    setError('');
    try {
      const attemptId = await ensureAttemptId();
      const res = await submitAiLabAttempt(attemptId, {
        run_id: boundRun?.run_id || null,
        prompt_text: promptText,
        selected_card_ids: selectedCards,
        predicted_failure: predictedFailure,
        critique_text: critiqueText,
        final_note_text: finalNoteText,
      });
      if (activeMissionIdRef.current !== submitMissionId) return;
      setAttempt(res.attempt);
      setEvaluation(res.evaluation);
      const listRes = await getAiLabMissions().catch(() => null);
      if (listRes?.missions) setMissionsList(listRes.missions);
    } catch (err) {
      if (activeMissionIdRef.current === submitMissionId) {
        setError(err.message || 'Submission failed.');
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleSavePattern = async (e) => {
    e.preventDefault();
    if (!patternTitle.trim() || !promptText.trim() || savingPattern) return;
    setSavingPattern(true);
    setPatternSavedMsg('');
    try {
      const res = await saveAiLabPattern({
        title: patternTitle.trim(),
        template_text: promptText.trim(),
        when_not_to_use: patternWhenNot.trim() || 'Do not use with real customer PII or unverified incident claims.',
        required_sources_note: `Selected cards: ${selectedCards.join(', ') || 'None'}`,
        mission_id: mission?.mission_id,
      });
      setPatterns((prev) => [res.pattern, ...prev]);
      setPatternTitle('');
      setPatternWhenNot('');
      setShowPatternForm(false);
      setPatternSavedMsg('Pattern saved to My Patterns.');
    } catch (err) {
      setError(err.message || 'Could not save pattern.');
    } finally {
      setSavingPattern(false);
    }
  };

  const handleUsePattern = (pattern) => {
    if (!pattern?.template_text) return;
    setPromptText(pattern.template_text);
    setPatternSavedMsg(`Loaded "${pattern.title}" into Step 2 prompt editor.`);
    const el = document.getElementById('aic-prompt-editor');
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
  };

  const handleCopyPattern = async (pattern) => {
    try {
      await navigator.clipboard.writeText(pattern.template_text || '');
      setPatternSavedMsg(`Copied "${pattern.title}" to clipboard.`);
    } catch {
      setPatternSavedMsg('Copy failed — select text manually.');
    }
  };

  const handleDeletePattern = async (patternId) => {
    try {
      await deleteAiLabPattern(patternId);
      setPatterns((prev) => prev.filter((p) => p.pattern_id !== patternId));
      setPatternSavedMsg('Pattern removed.');
    } catch (err) {
      setError(err.message || 'Could not remove pattern.');
    }
  };

  const handleStartNewAttempt = () => {
    if (!mission) return;
    const defCards = mission.default_selected_cards?.length ? mission.default_selected_cards : ['C1', 'C5'];
    setAttempt(null);
    setRuns([]);
    setLatestDiff(null);
    setActiveRunIdx(0);
    setCompareMode(false);
    setEvaluation(null);
    setSelectedCards(defCards);
    setPromptText(mission.starter_prompt || '');
    setPredictedFailure('');
    setCritiqueText('');
    setFinalNoteText('');
    setError('');
    setPatternSavedMsg('');
  };

  if (loading) {
    return (
      <div className="wl-page">
        <div className="wl-panel">Loading AI Communication Lab...</div>
      </div>
    );
  }

  if (!mission) {
    return (
      <div className="wl-page">
        <div className="wl-banner wl-banner-warn">{error || 'No AI Communication Lab missions available.'}</div>
      </div>
    );
  }

  const activeRun = runs[activeRunIdx] || null;
  const isSubmitted = attempt?.status === 'submitted';
  const runA = runs[0] || null;
  const runB = runs.length >= 2 ? runs[runs.length - 1] : null;

  const completedMissionsCount = missionsList.filter((m) => m.status === 'submitted').length;

  return (
    <div className="wl-page aic-page">
      {/* 3-Mission Switcher Bar */}
      {missionsList.length > 0 && (
        <div className="aic-mission-switcher" role="tablist" aria-label="AI Communication Lab missions">
          <div className="aic-mission-switcher-head">
            <span className="wl-eyebrow" style={{ margin: 0 }}>
              <span className="wl-eyebrow-dot" /> Industry Scenarios ({completedMissionsCount}/{missionsList.length} Completed)
            </span>
            <span className="wl-meta-mono" style={{ fontSize: '0.75rem', color: 'var(--ww-ink-muted)' }}>
              Goal · Context · Verify
            </span>
          </div>
          <div className="aic-mission-tabs">
            {missionsList.map((m) => {
              const isActive = m.mission_id === activeMissionId;
              const isDone = m.status === 'submitted';
              return (
                <button
                  key={m.mission_id}
                  type="button"
                  role="tab"
                  aria-selected={isActive}
                  disabled={switchingMission || running || submitting}
                  className={`aic-mission-tab ${isActive ? 'active' : ''}`}
                  onClick={() => handleSelectMission(m.mission_id)}
                >
                  <div className="aic-mission-tab-top">
                    <span className="wl-meta-mono">M{m.mission_number}</span>
                    <span className={`aic-mission-status ${isDone ? 'done' : m.status === 'in_progress' ? 'progress' : ''}`}>
                      {isDone
                        ? `Done · ${m.latest_score_100 ?? '—'}/100`
                        : m.status === 'in_progress'
                        ? 'In progress'
                        : 'Not started'}
                    </span>
                  </div>
                  <div className="aic-mission-tab-title">{m.title}</div>
                  <div className="aic-mission-tab-focus">{m.gcv_focus} · {m.estimated_minutes}m</div>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* Header */}
      <div className="wl-hero">
        <div className="wl-hero-copy">
          <div className="wl-eyebrow">
            <span className="wl-eyebrow-dot" />
            AI Communication Lab · {mission.track_label}
          </div>
          <h1 className="wl-title">{mission.title}</h1>
          <p className="wl-subtitle">{mission.subtitle}</p>
        </div>
        <div className="wl-hero-aside">
          <div className="aic-meta-pill">
            <Sparkles size={14} />
            <span>Practice runs left: <strong>{remainingRuns}/{maxRuns}</strong></span>
          </div>
          <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
            <button
              type="button"
              className="wl-btn wl-btn-secondary"
              onClick={() => setShowHints((h) => !h)}
            >
              <HelpCircle size={14} /> {showHints ? 'Hide Hints' : '2 Guiding Hints'}
            </button>
            {(runs.length > 0 || evaluation) && (
              <button
                type="button"
                className="wl-btn wl-btn-secondary"
                onClick={handleStartNewAttempt}
              >
                <RotateCcw size={14} /> New Attempt
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Role track interests bar (explicitly decoupled from app_role RBAC) */}
      {availableTracks.length > 0 && (
        <div className="aic-tracks-bar">
          <span className="aic-tracks-label">Learning tracks (preference only):</span>
          <div className="aic-tracks-pills">
            {availableTracks.map((t) => {
              const active = interests.includes(t.id);
              return (
                <button
                  key={t.id}
                  type="button"
                  className={`aic-track-chip ${active ? 'active' : ''}`}
                  aria-pressed={active}
                  disabled={savingInterest}
                  onClick={() => toggleInterest(t.id)}
                >
                  {active && <Check size={12} />}
                  <span>{t.label}</span>
                  {t.status === 'planned' && <span className="aic-chip-tag">Planned</span>}
                </button>
              );
            })}
          </div>
        </div>
      )}

      {showHints && mission.hints?.length > 0 && (
        <div className="wl-banner wl-banner-info" style={{ marginBottom: '1rem' }}>
          <div style={{ display: 'grid', gap: '0.35rem' }}>
            <strong>G-C-V Coaching Hints (Goal · Context · Verify):</strong>
            {mission.hints.map((h, i) => (
              <div key={i} style={{ fontSize: '0.85rem' }}>{i + 1}. {h}</div>
            ))}
          </div>
        </div>
      )}

      {error && (
        <div className="wl-banner wl-banner-warn" style={{ marginBottom: '1rem' }}>
          <AlertTriangle size={15} style={{ flexShrink: 0 }} />
          <span>{error}</span>
        </div>
      )}

      {/* 3-Panel Mission Workspace (stacks cleanly on mobile) */}
      {isSubmitted && (
        <div
          className="wl-banner wl-banner-info"
          data-testid="submitted-readonly-banner"
          style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '0.75rem', flexWrap: 'wrap', marginBottom: '0.9rem' }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <ShieldCheck size={16} />
            <span>
              <strong>Submitted &amp; Locked:</strong> This attempt is read-only to preserve verified run-to-submission evidence. Start a new attempt to iterate further.
            </span>
          </div>
          <button
            type="button"
            className="wl-btn wl-btn-primary"
            data-testid="start-new-attempt-btn"
            onClick={handleStartNewAttempt}
          >
            Start New Attempt
          </button>
        </div>
      )}

      <div className="aic-workspace-grid">
        {/* STEP 1: Brief & Context Studio */}
        <section className="aic-panel" aria-label="Step 1: Brief and Context Studio">
          <div className="aic-panel-header">
            <span className="aic-step-badge">1</span>
            <div>
              <h2 className="aic-panel-title">Brief &amp; Context Studio</h2>
              <p className="aic-panel-sub">Select only current, relevant, permitted sources</p>
            </div>
          </div>

          <div className="aic-brief-box">
            <div className="aic-mini-label">Workplace Brief (Fictional)</div>
            <p>{mission.brief}</p>
            <div className="aic-mini-label" style={{ marginTop: '0.6rem' }}>Expected Deliverable</div>
            <p>{mission.deliverable_spec}</p>
          </div>

          <div className="aic-cards-summary">
            <span><Layers size={13} /> Selected: <strong>{selectedCards.length}/{mission.source_cards.length}</strong> cards</span>
            <span className="wl-meta-mono">~{estimatedContextTokens} tokens</span>
          </div>

          <div className="aic-card-list">
            {mission.source_cards.map((card) => {
              const included = selectedCards.includes(card.card_id);
              return (
                <div key={card.card_id} className={`aic-source-card ${included ? 'included' : ''}`}>
                  <div className="aic-source-card-top">
                    <div className="aic-source-meta">
                      <span className="wl-meta-mono">{card.card_id}</span>
                      <span className="aic-source-time">{card.timestamp}</span>
                      <span className="aic-source-type">{card.source_type}</span>
                    </div>
                    <button
                      type="button"
                      className={`aic-toggle-btn ${included ? 'included' : ''}`}
                      aria-pressed={included}
                      onClick={() => toggleCard(card.card_id)}
                    >
                      {included ? 'Included' : 'Excluded'}
                    </button>
                  </div>
                  <div className="aic-source-title">{card.title}</div>
                  <p className="aic-source-excerpt">{card.excerpt}</p>
                </div>
              );
            })}
          </div>
        </section>

        {/* STEP 2: Prompt Editor & Exact Context Preview */}
        <section className="aic-panel" aria-label="Step 2: Prompt Editor and Context Preview">
          <div className="aic-panel-header">
            <span className="aic-step-badge">2</span>
            <div>
              <h2 className="aic-panel-title">Prompt &amp; Context Preview</h2>
              <p className="aic-panel-sub">Define goal, constraints, and inspect exact payload</p>
            </div>
          </div>

          <label className="aic-field">
            <span className="aic-mini-label">Your Instruction (Prompt)</span>
            <textarea
              id="aic-prompt-editor"
              className="aic-textarea"
              rows={6}
              value={promptText}
              disabled={isSubmitted}
              onChange={(e) => setPromptText(e.target.value)}
              placeholder="Specify audience, word count, which approved cards to use, what NOT to invent, and source citations..."
            />
          </label>

          <label className="aic-field">
            <span className="aic-mini-label">Predict a Failure Before Running (Optional)</span>
            <textarea
              className="aic-textarea"
              rows={2}
              value={predictedFailure}
              disabled={isSubmitted}
              onChange={(e) => setPredictedFailure(e.target.value)}
              placeholder="e.g., Might rely on an outdated figure, invent an unverified detail, or leak restricted info..."
            />
          </label>

          <div className="aic-preview-box">
            <div className="aic-preview-head">
              <span className="aic-mini-label" style={{ margin: 0 }}>Exact Context Sent to Model</span>
              <span className="aic-trust-badge">
                <ShieldCheck size={12} /> Zero hidden chat history
              </span>
            </div>
            {selectedCardObjects.length === 0 ? (
              <p className="aic-preview-empty">No source cards selected. The model will have zero verified evidence.</p>
            ) : (
              <pre className="aic-preview-pre">{contextPreviewText}</pre>
            )}
          </div>

          <div className="aic-action-row">
            <button
              type="button"
              className="wl-btn wl-btn-primary"
              disabled={isSubmitted || running || !promptText.trim() || remainingRuns <= 0}
              onClick={handleRunModel}
            >
              <Play size={14} /> {running ? 'Running...' : `Run Version ${nextRunLabel}`}
            </button>
            {runs.length >= 2 && (
              <button
                type="button"
                className="wl-btn wl-btn-secondary"
                onClick={() => {
                  setCompareMode((v) => {
                    const next = !v;
                    if (next) {
                      setTimeout(() => {
                        compareSectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
                      }, 80);
                    }
                    return next;
                  });
                }}
              >
                <GitCompare size={14} /> {compareMode ? 'Single View' : 'Compare A vs Latest'}
              </button>
            )}
          </div>
        </section>

        {/* STEP 3: Output Verification, Critique & Submit */}
        <section className="aic-panel" aria-label="Step 3: Output Verification and Submit">
          <div className="aic-panel-header">
            <span className="aic-step-badge">3</span>
            <div>
              <h2 className="aic-panel-title">Verify, Critique &amp; Submit</h2>
              <p className="aic-panel-sub">Inspect checks, explain choices, own final output</p>
            </div>
          </div>

          {runs.length === 0 ? (
            <div className="aic-empty-run">
              <Info size={16} />
              <span>Run Version A in Step 2 to inspect how your selected cards and prompt constraints shape the model output.</span>
            </div>
          ) : (
            activeRun && (
              <div className="aic-run-card">
                <div className="aic-run-tabs">
                  {runs.map((r, idx) => (
                    <button
                      key={r.run_id}
                      type="button"
                      className={`aic-run-tab ${idx === activeRunIdx ? 'active' : ''}`}
                      onClick={() => setActiveRunIdx(idx)}
                    >
                      Version {r.run_label}
                    </button>
                  ))}
                </div>

                {activeRun.is_illustrative && (
                  <div className="aic-sim-notice">
                    <Info size={13} style={{ flexShrink: 0 }} />
                    <span>{activeRun.illustrative_notice}</span>
                  </div>
                )}

                <div className="aic-run-meta">
                  <span>Cards: <strong>{activeRun.selected_card_ids.join(', ') || 'None'}</strong></span>
                  <span className="wl-meta-mono">~{activeRun.context_tokens} in / ~{activeRun.output_tokens} out</span>
                </div>

                <div className="aic-run-output" style={{ whiteSpace: 'pre-wrap' }}>{activeRun.output_text}</div>

                {activeRun.prediction_check && activeRun.prediction_check.status !== 'none' && (
                  <div className={`aic-pred-banner ${activeRun.prediction_check.status}`}>
                    {activeRun.prediction_check.status === 'matched' ? (
                      <CheckCircle2 size={14} style={{ flexShrink: 0 }} />
                    ) : (
                      <Info size={14} style={{ flexShrink: 0 }} />
                    )}
                    <div>
                      <strong>
                        {activeRun.prediction_check.status === 'matched'
                          ? 'Pre-run Hypothesis Verified'
                          : activeRun.prediction_check.status === 'not_triggered'
                          ? 'Predicted Failure Prevented'
                          : 'Different Failure Mode Detected'}
                      </strong>
                      <div style={{ fontSize: '0.78rem', opacity: 0.9 }}>{activeRun.prediction_check.note}</div>
                    </div>
                  </div>
                )}

                <div className="aic-checks-list">
                  <div className="aic-mini-label">Deterministic Fact &amp; Safety Checks</div>
                  {activeRun.output_checks.map((chk) => (
                    <div key={chk.id} className={`aic-check-row ${chk.passed ? 'pass' : 'fail'}`}>
                      {chk.passed ? <CheckCircle2 size={14} /> : <XCircle size={14} />}
                      <div>
                        <div className="aic-check-label">{chk.label}</div>
                        <div className="aic-check-detail">{chk.detail}</div>
                      </div>
                    </div>
                  ))}
                </div>

                <button
                  type="button"
                  className="wl-btn wl-btn-secondary"
                  style={{ marginTop: '0.65rem', width: '100%', justifyContent: 'center' }}
                  disabled={isSubmitted}
                  onClick={() => setFinalNoteText(activeRun.output_text)}
                >
                  <Copy size={13} /> Copy Version {activeRun.run_label} into Final Note to Edit
                </button>
              </div>
            )
          )}

          {/* Critique & Final Accountable Output Form */}
          <form onSubmit={handleSubmitAttempt} className="aic-submit-form">
            <label className="aic-field">
              <span className="aic-mini-label">Your Critique &amp; Source Rationale (Required)</span>
              <textarea
                className="aic-textarea"
                rows={5}
                value={critiqueText}
                disabled={isSubmitted}
                onChange={(e) => setCritiqueText(e.target.value)}
                placeholder="Explain which source cards you included or excluded, why, and what you verified in the AI output..."
              />
            </label>

            <label className="aic-field">
              <span className="aic-mini-label">Your Final Accountable Status Update (Required)</span>
              <textarea
                className="aic-textarea"
                rows={5}
                value={finalNoteText}
                disabled={isSubmitted}
                onChange={(e) => setFinalNoteText(e.target.value)}
                placeholder="Edit and verify the final 45–80 word update you take responsibility for sending to Ravi..."
              />
            </label>

            <div className="aic-action-row">
              <button
                type="submit"
                className="wl-btn wl-btn-primary"
                disabled={isSubmitted || submitting || runs.length === 0}
                title={runs.length === 0 ? 'Run Version A in Step 2 first before submitting' : ''}
              >
                <Send size={14} /> {isSubmitted ? 'Submitted (Read-Only)' : submitting ? 'Evaluating...' : 'Submit for Feedback'}
              </button>
              <button
                type="button"
                className="wl-btn wl-btn-secondary"
                onClick={() => setShowPatternForm((v) => !v)}
              >
                <BookmarkPlus size={14} /> Save Pattern
              </button>
            </div>
          </form>

          {patternSavedMsg && (
            <div className="wl-banner wl-banner-info" style={{ marginTop: '0.75rem' }}>
              <CheckCircle2 size={14} /> <span>{patternSavedMsg}</span>
            </div>
          )}

          {showPatternForm && (
            <form onSubmit={handleSavePattern} className="aic-pattern-form">
              <div className="aic-mini-label">Save Reusable Prompt Pattern</div>
              <input
                type="text"
                className="aic-input"
                placeholder="Pattern title (e.g., Reconciled Incident Update)"
                value={patternTitle}
                onChange={(e) => setPatternTitle(e.target.value)}
                required
              />
              <input
                type="text"
                className="aic-input"
                placeholder="When NOT to use this pattern (e.g., never with real customer PII)"
                value={patternWhenNot}
                onChange={(e) => setPatternWhenNot(e.target.value)}
              />
              <button type="submit" className="wl-btn wl-btn-primary" disabled={savingPattern}>
                {savingPattern ? 'Saving...' : 'Save to My Patterns'}
              </button>
            </form>
          )}

        </section>
      </div>

      {/* Full-Width Side-by-Side Compare Band (A vs Latest) */}
      {compareMode && runA && runB && (
        <section className="aic-full-band" aria-label="Side-by-side comparison">
          <div className="aic-band-header">
            <div>
              <h3 className="aic-panel-title" style={{ margin: 0 }}>Side-by-Side Comparison: Version {runA.run_label} vs Version {runB.run_label}</h3>
              <p className="aic-panel-sub">See how changing context cards and prompt constraints directly changes factual reliability.</p>
            </div>
            <button type="button" className="wl-btn wl-btn-secondary" onClick={() => setCompareMode(false)}>
              Close Compare
            </button>
          </div>
          {latestDiff && (
            <div className="aic-diff-strip">
              <div className="aic-diff-metrics">
                <span className={`aic-diff-pill ${latestDiff.checks_delta > 0 ? 'pos' : latestDiff.checks_delta < 0 ? 'neg' : ''}`}>
                  Checks: {latestDiff.passed_a}/{latestDiff.total_checks} → {latestDiff.passed_b}/{latestDiff.total_checks} ({latestDiff.checks_delta >= 0 ? `+${latestDiff.checks_delta}` : latestDiff.checks_delta})
                </span>
                {latestDiff.cards_added?.length > 0 && (
                  <span className="aic-diff-pill pos">Added: +{latestDiff.cards_added.join(', +')}</span>
                )}
                {latestDiff.cards_removed?.length > 0 && (
                  <span className="aic-diff-pill">Removed: -{latestDiff.cards_removed.join(', -')}</span>
                )}
                <span className="aic-diff-pill">
                  Prompt words: {latestDiff.prompt_word_delta >= 0 ? `+${latestDiff.prompt_word_delta}` : latestDiff.prompt_word_delta}
                </span>
              </div>
              {latestDiff.matrix?.length > 0 && (
                <div className="aic-diff-matrix">
                  {latestDiff.matrix.map((row) => (
                    <div key={row.id} className={`aic-diff-row ${row.delta}`}>
                      <span className="aic-diff-label">{row.label}</span>
                      <span className="wl-meta-mono aic-diff-tag">
                        {row.delta === 'fixed'
                          ? 'Fixed'
                          : row.delta === 'regressed'
                          ? 'Regressed'
                          : row.delta === 'pass'
                          ? 'Pass'
                          : 'Still failing'}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
          <div className="aic-compare-band-grid aic-compare-grid">
            {[runA, runB].map((r) => (
              <div key={r.run_id} className="aic-run-card">
                <div className="aic-run-head">
                  <strong>Version {r.run_label}</strong>
                  <span className="wl-meta-mono">Cards: {r.selected_card_ids.join(', ') || 'None'}</span>
                </div>
                <div className="aic-run-output" style={{ whiteSpace: 'pre-wrap' }}>{r.output_text}</div>
                <div className="aic-check-count">
                  Checks passed: <strong>{r.output_checks.filter((c) => c.passed).length}/{r.output_checks.length}</strong>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Full-Width 3-Part Assessment Band (Per-Axis Coaching + Final Note 6 Checks) */}
      {evaluation && (
        <section className="aic-full-band aic-eval-card" aria-label="Assessment and coaching feedback">
          <div className="aic-eval-head">
            <div>
              <div className="aic-mini-label" style={{ margin: 0 }}>Learner Capability Score (G-C-V Rubric)</div>
              <div className="aic-eval-score">
                {evaluation.learner_capability.weighted_score_100}<span>/100</span>
              </div>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem', flexWrap: 'wrap' }}>
              <div className="aic-eval-checks-pill">
                Final Note Checks: <strong>{evaluation.output_checks.passed}/{evaluation.output_checks.total}</strong>
              </div>
              <button type="button" className="wl-btn wl-btn-secondary" onClick={handleStartNewAttempt}>
                <RotateCcw size={13} /> Retry Mission
              </button>
            </div>
          </div>

          <div className="aic-eval-band-grid">
            <div className="aic-rubric-rows">
              <div className="aic-mini-label">Per-Axis Coaching Breakdown</div>
              {Object.entries(evaluation.learner_capability.criteria || {}).map(([key, c]) => (
                <div key={key} className="aic-rubric-item">
                  <div className="aic-rubric-row">
                    <span>{c.label} <small>({Math.round(c.weight * 100)}%)</small></span>
                    <strong>{c.score}/{c.max}</strong>
                  </div>
                  {c.feedback && <div className="aic-rubric-feedback">{c.feedback}</div>}
                </div>
              ))}
            </div>

            <div className="aic-checks-list">
              <div className="aic-mini-label">Final Accountable Note — Deterministic Checks</div>
              {(evaluation.output_checks?.checks || []).map((chk) => (
                <div key={chk.id} className={`aic-check-row ${chk.passed ? 'pass' : 'fail'}`}>
                  {chk.passed ? <CheckCircle2 size={14} /> : <XCircle size={14} />}
                  <div>
                    <div className="aic-check-label">{chk.label}</div>
                    <div className="aic-check-detail">{chk.detail}</div>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="aic-confidence-note">
            <Info size={13} style={{ flexShrink: 0 }} />
            <span>{evaluation.confidence_state?.note}</span>
          </div>
        </section>
      )}

      {/* Saved Patterns Playbook */}
      {patterns.length > 0 && (
        <div className="aic-patterns-section">
          <h3 className="aic-panel-title" style={{ marginBottom: '0.6rem' }}>My Saved Prompt Playbook ({patterns.length})</h3>
          <div className="aic-patterns-grid">
            {patterns.map((p) => (
              <div key={p.pattern_id} className="aic-pattern-card">
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem', marginBottom: '0.25rem' }}>
                  <div className="aic-source-title" style={{ margin: 0 }}>{p.title}</div>
                  {p.mission_id && <span className="wl-meta-mono" style={{ fontSize: '0.72rem', color: 'var(--ww-ink-muted)' }}>{MISSION_LABELS[p.mission_id] || p.mission_id}</span>}
                </div>
                <p className="aic-source-excerpt">{p.template_text}</p>
                {p.required_sources_note && (
                  <div style={{ fontSize: '0.74rem', color: 'var(--ww-ink-muted)', marginTop: '0.3rem' }}>{p.required_sources_note}</div>
                )}
                {p.when_not_to_use && (
                  <div className="aic-pattern-warn">When not to use: {p.when_not_to_use}</div>
                )}
                <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap', marginTop: '0.6rem' }}>
                  <button
                    type="button"
                    className="wl-btn wl-btn-secondary"
                    style={{ fontSize: '0.74rem', padding: '0.26rem 0.55rem' }}
                    onClick={() => handleUsePattern(p)}
                  >
                    <ArrowUpRight size={12} /> Use in Prompt
                  </button>
                  <button
                    type="button"
                    className="wl-btn wl-btn-secondary"
                    style={{ fontSize: '0.74rem', padding: '0.26rem 0.55rem' }}
                    onClick={() => handleCopyPattern(p)}
                  >
                    <Copy size={12} /> Copy
                  </button>
                  <button
                    type="button"
                    className="wl-btn wl-btn-secondary"
                    style={{ fontSize: '0.74rem', padding: '0.26rem 0.55rem' }}
                    onClick={() => handleDeletePattern(p.pattern_id)}
                  >
                    <Trash2 size={12} /> Remove
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
