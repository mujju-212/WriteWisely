import React, { useState, useEffect } from 'react';
import { Download, RefreshCw, CheckCircle2, AlertTriangle, BookOpen, Sliders } from 'lucide-react';
import {
  getCohortSummary,
  getCohortInterventions,
  getUnscoredQueue,
  overrideSubmissionScore,
  getCalibrationSamples,
  downloadCohortCsv,
} from '../services/api';

const DIMS = ['purpose', 'accuracy', 'clarity', 'tone', 'next_action'];

export default function InstructorConsole() {
  const [tab, setTab] = useState('interventions');
  const [summary, setSummary] = useState(null);
  const [interventions, setInterventions] = useState([]);
  const [queue, setQueue] = useState([]);
  const [includeScored, setIncludeScored] = useState(false);
  const [samples, setSamples] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [toast, setToast] = useState('');

  // Override modal state
  const [selected, setSelected] = useState(null);
  const [overrideOverall, setOverrideOverall] = useState('7.0');
  const [overrideDims, setOverrideDims] = useState({
    purpose: '7.0',
    accuracy: '7.0',
    clarity: '7.0',
    tone: '7.0',
    next_action: '7.0',
  });
  const [overrideReason, setOverrideReason] = useState('');
  const [overrideComment, setOverrideComment] = useState('');
  const [saving, setSaving] = useState(false);

  const loadAll = async (incScored = includeScored) => {
    setLoading(true);
    setError('');
    try {
      const [sumRes, intRes, qRes, calRes] = await Promise.all([
        getCohortSummary(),
        getCohortInterventions(),
        getUnscoredQueue(incScored),
        getCalibrationSamples(),
      ]);
      setSummary(sumRes);
      setInterventions(intRes.interventions || []);
      setQueue(qRes.queue || []);
      setSamples(calRes.samples || []);
    } catch (err) {
      setError(err.message || 'Unable to load Instructor Console. Verify instructor permissions.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const openOverride = (item) => {
    setSelected(item);
    setOverrideOverall(item.overall_score != null ? String(item.overall_score) : '7.0');
    const rs = item.rubric_scores || {};
    setOverrideDims({
      purpose: rs.purpose != null ? String(rs.purpose) : '7.0',
      accuracy: rs.accuracy != null ? String(rs.accuracy) : '7.0',
      clarity: rs.clarity != null ? String(rs.clarity) : '7.0',
      tone: rs.tone != null ? String(rs.tone) : '7.0',
      next_action: rs.next_action != null ? String(rs.next_action) : '7.0',
    });
    setOverrideReason(item.override_reason || '');
    setOverrideComment(item.instructor_comment || '');
  };

  const handleSaveOverride = async (e) => {
    e.preventDefault();
    if (!selected) return;
    setSaving(true);
    setError('');
    try {
      const rubric_scores = {};
      for (const d of DIMS) {
        rubric_scores[d] = parseFloat(overrideDims[d]) || 0;
      }
      await overrideSubmissionScore(selected.submission_id, {
        overall_score: parseFloat(overrideOverall) || 0,
        rubric_scores,
        override_reason: overrideReason,
        instructor_comment: overrideComment,
      });
      setSelected(null);
      setToast('Score override saved and marked instructor verified.');
      setTimeout(() => setToast(''), 3500);
      await loadAll();
    } catch (err) {
      setError(err.message || 'Could not save override.');
    } finally {
      setSaving(false);
    }
  };

  const computeRubricMean = (dimsObj) => {
    const vals = DIMS.map((d) => parseFloat(dimsObj[d])).filter((n) => !Number.isNaN(n));
    if (vals.length === 0) return '';
    return (Math.round((vals.reduce((a, b) => a + b, 0) / vals.length) * 10) / 10).toFixed(1);
  };

  const computedOverallMean = computeRubricMean(overrideDims);
  const overallDelta =
    computedOverallMean !== '' && !Number.isNaN(parseFloat(overrideOverall))
      ? Math.abs(parseFloat(overrideOverall) - parseFloat(computedOverallMean))
      : 0;

  const handleExportCsv = async (blind = false) => {
    try {
      await downloadCohortCsv('', blind);
    } catch (err) {
      setError(err.message || 'CSV export failed.');
    }
  };

  return (
    <div className="wl-page">
      <div className="wl-hero">
        <div className="wl-hero-copy">
          <div className="wl-eyebrow">
            <span className="wl-eyebrow-dot" />
            Instructor Cohort Console · RBAC Protected
          </div>
          <h1 className="wl-title">Cohort Telemetry &amp; Calibration</h1>
          <p className="wl-subtitle">
            Monitor unaided Baseline → Transfer gains, resolve unscored evaluations with human overrides, and export verified cohort CSVs.
          </p>
        </div>
        <div className="wl-hero-aside">
          <button type="button" className="wl-btn wl-btn-secondary" onClick={() => loadAll()}>
            <RefreshCw size={15} /> Refresh
          </button>
          <button type="button" className="wl-btn wl-btn-secondary" onClick={() => handleExportCsv(true)}>
            <Download size={15} /> Blind CSV
          </button>
          <button type="button" className="wl-btn wl-btn-primary" onClick={() => handleExportCsv(false)}>
            <Download size={15} /> Export CSV
          </button>
        </div>
      </div>

      {toast && (
        <div className="wl-banner wl-banner-info">
          <CheckCircle2 size={15} style={{ display: 'inline', marginRight: '0.4rem' }} />
          {toast}
        </div>
      )}
      {error && <div className="wl-banner wl-banner-warn">{error}</div>}

      {/* Cohort KPI Strip */}
      {summary && (
        <div className="ic-kpis">
          <div className="ic-kpi">
            <div className="ic-kpi-head">
              <span className="ic-kpi-label">Active starters</span>
              <span className="ic-kpi-icon ok"><CheckCircle2 size={16} /></span>
            </div>
            <div className="ic-kpi-val">
              {summary.active_starters}/{summary.enrolled_learners}{' '}
              <span style={{ fontSize: '0.88rem', color: 'var(--ww-ok)' }}>({summary.starters_pct}%)</span>
            </div>
            <div className="ic-kpi-bar">
              <div className="ic-kpi-bar-fill" style={{ width: `${Math.min(100, summary.starters_pct || 0)}%`, background: 'var(--ww-ok)' }} />
            </div>
          </div>
          <div className="ic-kpi">
            <div className="ic-kpi-head">
              <span className="ic-kpi-label">2-loop revision rate</span>
              <span className="ic-kpi-icon"><Sliders size={16} /></span>
            </div>
            <div className="ic-kpi-val">{summary.revision_completion_pct}%</div>
            <div className="ic-kpi-bar">
              <div className="ic-kpi-bar-fill" style={{ width: `${Math.min(100, summary.revision_completion_pct || 0)}%` }} />
            </div>
          </div>
          <div className="ic-kpi">
            <div className="ic-kpi-head">
              <span className="ic-kpi-label">Unaided Baseline → Transfer</span>
              <span className="ic-kpi-icon"><BookOpen size={16} /></span>
            </div>
            <div className="ic-kpi-val">
              {summary.baseline_unaided_avg ?? '—'} <span style={{ color: 'var(--ww-accent-bright)' }}>→</span> {summary.transfer_unaided_avg ?? '—'}
            </div>
            <div className="ic-kpi-bar">
              <div className="ic-kpi-bar-fill" style={{ width: summary.transfer_unaided_avg ? `${Math.min(100, summary.transfer_unaided_avg * 10)}%` : '18%' }} />
            </div>
          </div>
          <div className="ic-kpi">
            <div className="ic-kpi-head">
              <span className="ic-kpi-label">Unscored queue</span>
              <span className={`ic-kpi-icon ${summary.unscored_queue_count > 0 ? 'warn' : 'ok'}`}>
                <AlertTriangle size={16} />
              </span>
            </div>
            <div className="ic-kpi-val" style={{ color: summary.unscored_queue_count > 0 ? 'var(--ww-warn)' : 'var(--ww-ok)' }}>
              {summary.unscored_queue_count}
            </div>
            <div className="ic-kpi-bar">
              <div
                className="ic-kpi-bar-fill"
                style={{
                  width: summary.unscored_queue_count > 0 ? '65%' : '100%',
                  background: summary.unscored_queue_count > 0 ? 'var(--ww-warn)' : 'var(--ww-ok)',
                }}
              />
            </div>
          </div>
        </div>
      )}

      <div className="wl-toolbar"><div className="wl-filters">
        <button
          type="button"
          className={`wl-filter-btn ${tab === 'interventions' ? 'active' : ''}`}
          onClick={() => setTab('interventions')}
        >
          Intervention list ({interventions.filter((i) => i.needs_attention).length})
        </button>
        <button
          type="button"
          className={`wl-filter-btn ${tab === 'queue' ? 'active' : ''}`}
          onClick={() => setTab('queue')}
        >
          Review & override queue ({queue.length})
        </button>
        <button
          type="button"
          className={`wl-filter-btn ${tab === 'calibration' ? 'active' : ''}`}
          onClick={() => setTab('calibration')}
        >
          Calibration samples ({samples.length})
        </button>
      </div></div>

      {loading ? (
        <div className="wl-panel">Loading cohort data...</div>
      ) : tab === 'interventions' ? (
        <div className="ic-table-wrap">
          <table className="ic-table">
            <thead>
              <tr>
                <th>Learner</th>
                <th>Submissions</th>
                <th>Revisions</th>
                <th>Verified Avg</th>
                <th>Attention Flags</th>
              </tr>
            </thead>
            <tbody>
              {interventions.length === 0 ? (
                <tr>
                  <td colSpan={5} style={{ color: 'var(--ww-ink-muted)' }}>
                    No learners enrolled in this cohort yet.
                  </td>
                </tr>
              ) : (
                interventions.map((row) => (
                  <tr key={row.learner_id}>
                    <td>
                      <div className="ic-learner-cell">
                        <span className="ic-avatar">
                          {(row.name || '?').split(' ').map((w) => w[0]).join('').slice(0, 2).toUpperCase()}
                        </span>
                        <div>
                          <div style={{ fontWeight: 600, color: 'var(--ww-ink)' }}>{row.name}</div>
                          <div style={{ fontSize: '0.76rem', color: 'var(--ww-ink-muted)' }}>{row.email}</div>
                        </div>
                      </div>
                    </td>
                    <td className="wl-meta-mono">{row.total_submissions}</td>
                    <td className="wl-meta-mono">{row.revision_count}</td>
                    <td className="wl-meta-mono">{row.avg_score != null ? `${row.avg_score}/10` : '—'}</td>
                    <td>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem' }}>
                        {row.flags.map((f, i) => (
                          <span
                            key={i}
                            className={`wl-badge ${row.needs_attention ? 'wl-badge-warn' : 'wl-badge-ok'}`}
                          >
                            {f}
                          </span>
                        ))}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      ) : tab === 'queue' ? (
        <div>
          <div style={{ marginBottom: '0.85rem', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <input
              id="inc-scored"
              type="checkbox"
              checked={includeScored}
              onChange={(e) => {
                const next = e.target.checked;
                setIncludeScored(next);
                loadAll(next);
              }}
            />
            <label htmlFor="inc-scored" style={{ fontSize: '0.875rem', color: 'var(--ww-ink-secondary)' }}>
              Include already-scored submissions for QA override
            </label>
          </div>
          <div className="ic-table-wrap">
            <table className="ic-table">
              <thead>
                <tr>
                  <th>Learner</th>
                  <th>Task & Stage</th>
                  <th>Status</th>
                  <th>Score</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {queue.length === 0 ? (
                  <tr>
                    <td colSpan={5} style={{ color: 'var(--ww-ink-muted)' }}>
                      No submissions waiting in the review queue.
                    </td>
                  </tr>
                ) : (
                  queue.map((item) => (
                    <tr key={item.submission_id}>
                      <td>
                        <div style={{ fontWeight: 600 }}>{item.learner_name}</div>
                        <div style={{ fontSize: '0.78rem', color: 'var(--ww-ink-muted)' }}>{item.learner_email}</div>
                      </td>
                      <td>
                        <div className="wl-meta-mono">{item.task_id}</div>
                        <div style={{ fontSize: '0.78rem', color: 'var(--ww-ink-muted)' }}>
                          {item.attempt_stage} #{item.attempt_number} · {item.word_count} words
                        </div>
                      </td>
                      <td>
                        <span className={`wl-badge ${item.review_status === 'unscored' ? 'wl-badge-warn' : 'wl-badge-ok'}`}>
                          {item.review_status}
                        </span>
                      </td>
                      <td className="wl-meta-mono">{item.overall_score != null ? `${item.overall_score}/10` : 'Unscored'}</td>
                      <td>
                        <button type="button" className="wl-btn wl-btn-secondary" onClick={() => openOverride(item)}>
                          <Sliders size={14} /> Review / Override
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
        <div className="wl-grid">
          {samples.map((s, idx) => (
            <div key={idx} className="wl-card">
              <div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.6rem' }}>
                  <span className="wl-badge wl-badge-hints">{s.band}</span>
                  <span className="wl-meta-mono">{s.task_id} · {s.rubric_version}</span>
                </div>
                <h3 className="wl-card-title" style={{ fontSize: '1.05rem', marginBottom: '0.5rem' }}>
                  <BookOpen size={15} style={{ display: 'inline', marginRight: '0.4rem' }} />
                  {s.task_title}
                </h3>
                <blockquote className="wl-quote" style={{ fontStyle: 'normal', fontSize: '0.88rem' }}>
                  {s.sample_text}
                </blockquote>
                <p style={{ fontSize: '0.84rem', color: 'var(--ww-ink-secondary)', marginTop: '0.6rem', lineHeight: 1.55 }}>
                  <strong>Rater rationale:</strong> {s.rater_notes}
                </p>
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem', paddingTop: '0.65rem', borderTop: '1px solid var(--ww-border)' }}>
                {DIMS.map((d) => (
                  <span key={d} className="wl-badge wl-badge-neutral wl-mono">
                    {d}: {s.rubric_scores?.[d]}
                  </span>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Instructor Override Modal */}
      {selected && (
        <div className="wl-modal-backdrop" onClick={() => setSelected(null)}>
          <div className="wl-modal" onClick={(e) => e.stopPropagation()}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
              <h2 style={{ fontFamily: 'var(--ww-font-display)', fontSize: '1.35rem', fontWeight: 600 }}>
                Instructor Review & Override — {selected.learner_name}
              </h2>
              <span className="wl-meta-mono">{selected.task_id}</span>
            </div>

            <div className="wl-prompt-box" style={{ marginBottom: '0.85rem' }}>
              <div style={{ fontSize: '0.78rem', fontWeight: 600, color: 'var(--ww-ink-muted)', marginBottom: '0.25rem' }}>
                Learner Submission ({selected.word_count} words)
              </div>
              <p style={{ fontSize: '0.92rem', lineHeight: 1.65, whiteSpace: 'pre-wrap' }}>
                {selected.submitted_text}
              </p>
            </div>

            {selected.evaluation_error && (
              <div className="wl-banner wl-banner-warn" style={{ marginBottom: '0.85rem' }}>
                <AlertTriangle size={14} style={{ display: 'inline', marginRight: '0.35rem' }} />
                Automated evaluation note: {selected.evaluation_error}
              </div>
            )}

            <form onSubmit={handleSaveOverride} style={{ display: 'grid', gap: '0.85rem' }}>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(110px, 1fr))', gap: '0.6rem' }}>
                {DIMS.map((d) => (
                  <label key={d} style={{ display: 'grid', gap: '0.25rem', fontSize: '0.8rem', fontWeight: 600 }}>
                    {d}
                    <input
                      type="number"
                      step="0.5"
                      min="0"
                      max="10"
                      value={overrideDims[d]}
                      onChange={(e) => {
                        const nextDims = { ...overrideDims, [d]: e.target.value };
                        setOverrideDims(nextDims);
                        const mean = computeRubricMean(nextDims);
                        if (mean !== '') setOverrideOverall(mean);
                      }}
                      style={{ padding: '0.45rem', border: '1px solid var(--ww-border-strong)', borderRadius: '5px' }}
                    />
                  </label>
                ))}
                <label style={{ display: 'grid', gap: '0.25rem', fontSize: '0.8rem', fontWeight: 700, color: 'var(--ww-accent)' }}>
                  Overall (0–10)
                  <input
                    type="number"
                    step="0.1"
                    min="0"
                    max="10"
                    required
                    value={overrideOverall}
                    onChange={(e) => setOverrideOverall(e.target.value)}
                    style={{ padding: '0.45rem', border: '1px solid var(--ww-accent)', borderRadius: '5px' }}
                  />
                </label>
              </div>

              {overallDelta > 0.5 && (
                <div className="wl-banner wl-banner-warn" style={{ fontSize: '0.82rem', padding: '0.45rem 0.7rem' }}>
                  <AlertTriangle size={14} style={{ display: 'inline', marginRight: '0.35rem' }} />
                  Manual overall ({overrideOverall}) differs from the 5-dimension mean ({computedOverallMean}) by {overallDelta.toFixed(1)} points.
                </div>
              )}

              <label style={{ display: 'grid', gap: '0.3rem', fontSize: '0.85rem', fontWeight: 600 }}>
                Override reason (required for audit trail)
                <input
                  type="text"
                  required
                  minLength={5}
                  placeholder="e.g., Manual marking after LLM timeout; verified factual accuracy and owner."
                  value={overrideReason}
                  onChange={(e) => setOverrideReason(e.target.value)}
                  style={{ padding: '0.55rem 0.7rem', border: '1px solid var(--ww-border-strong)', borderRadius: '5px' }}
                />
              </label>

              <label style={{ display: 'grid', gap: '0.3rem', fontSize: '0.85rem', fontWeight: 600 }}>
                Feedback note for learner (optional)
                <textarea
                  rows={3}
                  value={overrideComment}
                  onChange={(e) => setOverrideComment(e.target.value)}
                  style={{ padding: '0.55rem 0.7rem', border: '1px solid var(--ww-border-strong)', borderRadius: '5px' }}
                />
              </label>

              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.6rem' }}>
                <button type="button" className="wl-btn wl-btn-secondary" onClick={() => setSelected(null)}>
                  Cancel
                </button>
                <button type="submit" className="wl-btn wl-btn-primary" disabled={saving}>
                  {saving ? 'Saving...' : 'Save override'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
