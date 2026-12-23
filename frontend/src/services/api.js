/**
 * services/api.js — WriteWisely API Client (Hardened)
 * - Forces logout strictly on 401 Unauthorized (never on 403 RBAC denials)
 * - Consistent 401 handling across JSON, FormData uploads, and CSV downloads
 * - Clears all ww_* session & UI keys on logout
 */

import { clearAllLocalAuthState } from '../utils/authRedirect';

const BASE = '/api';
const AUTH_LOGOUT_EVENT = 'ww:auth:logout';

function getToken() {
  return localStorage.getItem('ww_token') || '';
}

function notifyAuthLogout(status) {
  if (typeof window === 'undefined') return;
  window.dispatchEvent(new CustomEvent(AUTH_LOGOUT_EVENT, { detail: { status } }));
}

async function api(path, opts = {}) {
  const token = getToken();
  const res = await fetch(`${BASE}${path}`, {
    ...opts,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(opts.headers || {}),
    },
  });

  if (res.status === 401) {
    clearAllLocalAuthState();
    notifyAuthLogout(res.status);
  }

  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Request failed' }));
    throw new Error(err.detail || `HTTP ${res.status}`);
  }

  return res.json();
}

// ─── Auth ─────────────────────────────────────────────────
export const login = (email, password, nextUrl = null) =>
  api('/auth/login', { method: 'POST', body: JSON.stringify({ email, password, next_url: nextUrl }) });

export const register = (data) =>
  api('/auth/signup', { method: 'POST', body: JSON.stringify(data) });

export const getMe = () => api('/auth/profile');
export const fetchUserProfile = () => api('/auth/profile');
export const updateUserProfile = (data) =>
  api('/auth/profile', { method: 'PUT', body: JSON.stringify(data) });
export const changeUserPassword = (currentPassword, newPassword) =>
  api('/auth/change-password', {
    method: 'PUT',
    body: JSON.stringify({
      current_password: currentPassword,
      new_password: newPassword,
    }),
  });
export const deleteUserAccount = (password) =>
  api('/auth/delete-account', {
    method: 'DELETE',
    body: JSON.stringify({ password }),
  });

export const confirmPilotConsent = (payload) =>
  api('/auth/confirm-consent', {
    method: 'POST',
    body: JSON.stringify(payload),
  });

// ─── Analytics ────────────────────────────────────────────
export const fetchDashboard = () => api('/analytics/dashboard');
export const fetchAnalytics = (period = 'weekly') =>
  api(`/analytics/overview?period=${period}`);
export const fetchAnalyticsOverview = (period = 'weekly') =>
  api(`/analytics/overview?period=${period}`);

// ─── Learning ─────────────────────────────────────────────
export const fetchLevels = () => api('/learning/levels');
export const fetchLesson = (levelId) => api(`/learning/levels/${levelId}`);
export const markLessonComplete = (levelId) =>
  api(`/learning/lesson/${levelId}/complete`, { method: 'POST', body: JSON.stringify({}) });
export const submitQuiz = (levelId, answers) =>
  api(`/learning/quiz/${levelId}`, { method: 'POST', body: JSON.stringify({ answers }) });
export const submitAssignment = (levelId, text) =>
  api(`/learning/assignment/${levelId}`, { method: 'POST', body: JSON.stringify({ text }) });

export const getRecommendedDrills = (limit = 5) =>
  api(`/learning/recommended-drills?limit=${encodeURIComponent(limit)}`);

// ─── Practice & Placement Writing Lab ─────────────────────
export const fetchPracticeTemplates = () => api('/practice/templates');
export const getPlacementTemplates = () => api('/practice/templates?track=placement_lab');
export const getPracticeTask = (taskId) => api(`/practice/templates/${taskId}`);
export const getPracticeTemplate = (taskId) => api(`/practice/templates/${taskId}`);
export const checkLiveText = (text, taskType, taskId = null) =>
  api('/practice/check', {
    method: 'POST',
    body: JSON.stringify({ text, task_type: taskType, task_id: taskId, hints_only: true }),
  });
export const checkPracticeLive = checkLiveText;
export const submitPractice = (data) =>
  api('/practice/submit', { method: 'POST', body: JSON.stringify(data) });
export const submitPracticeLab = submitPractice;
export const fetchPracticeHistory = () => api('/practice/history');

// ─── Instructor Cohort Console ────────────────────────────
export const getCohortSummary = (cohortId = '') =>
  api(`/instructor/cohort-summary${cohortId ? `?cohort_id=${encodeURIComponent(cohortId)}` : ''}`);

export const getCohortInterventions = (cohortId = '') =>
  api(`/instructor/interventions${cohortId ? `?cohort_id=${encodeURIComponent(cohortId)}` : ''}`);

export const getUnscoredQueue = (includeScored = false, cohortId = '', blind = false) => {
  const params = new URLSearchParams();
  if (includeScored) params.set('include_scored', 'true');
  if (cohortId) params.set('cohort_id', cohortId);
  if (blind) params.set('blind', 'true');
  const qs = params.toString();
  return api(`/instructor/unscored-queue${qs ? `?${qs}` : ''}`);
};

export const overrideSubmissionScore = (submissionId, payload) =>
  api(`/instructor/submissions/${encodeURIComponent(submissionId)}/override`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });

export const getCalibrationSamples = (taskId = '') => {
  const qs = taskId ? `?task_id=${encodeURIComponent(taskId)}` : '';
  return api(`/instructor/calibration-samples${qs}`);
};

export const importCohortRoster = (payload) =>
  api('/instructor/roster/import', {
    method: 'POST',
    body: JSON.stringify(payload),
  });

export const nudgeCohortLearner = (learnerId, payload = {}) =>
  api(`/instructor/interventions/${encodeURIComponent(learnerId)}/nudge`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });

export const updateTransferRelease = (payload) =>
  api('/instructor/transfer-release', {
    method: 'POST',
    body: JSON.stringify(payload),
  });

export const resendLearnerInvite = (learnerId) =>
  api(`/instructor/learners/${encodeURIComponent(learnerId)}/resend-invite`, {
    method: 'POST',
  });

export async function downloadCohortCsv(cohortId = '', blind = false, minimal = false) {
  const token = getToken();
  const params = new URLSearchParams();
  if (cohortId) params.set('cohort_id', cohortId);
  if (blind) params.set('blind', 'true');
  if (minimal) params.set('minimal', 'true');
  const qs = params.toString() ? `?${params.toString()}` : '';
  const res = await fetch(`${BASE}/instructor/export.csv${qs}`, {
    headers: { ...(token ? { Authorization: `Bearer ${token}` } : {}) },
  });
  if (res.status === 401) {
    clearAllLocalAuthState();
    notifyAuthLogout(res.status);
  }
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Export failed' }));
    throw new Error(err.detail || `HTTP ${res.status}`);
  }
  const blob = await res.blob();
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `writewisely-cohort${cohortId ? `-${cohortId}` : ''}${blind ? '-blind' : ''}.csv`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.URL.revokeObjectURL(url);
}

export async function downloadCohortPdf(cohortId = '', blind = false) {
  const token = getToken();
  const params = new URLSearchParams();
  if (cohortId) params.set('cohort_id', cohortId);
  if (blind) params.set('blind', 'true');
  const qs = params.toString() ? `?${params.toString()}` : '';
  const res = await fetch(`${BASE}/instructor/export.pdf${qs}`, {
    headers: { ...(token ? { Authorization: `Bearer ${token}` } : {}) },
  });
  if (res.status === 401) {
    clearAllLocalAuthState();
    notifyAuthLogout(res.status);
  }
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'PDF export failed' }));
    throw new Error(err.detail || `HTTP ${res.status}`);
  }
  const blob = await res.blob();
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `writewisely-outcome${cohortId ? `-${cohortId}` : ''}${blind ? '-blind' : ''}.pdf`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.URL.revokeObjectURL(url);
}

// ─── Checker ──────────────────────────────────────────────
export const checkText = (text, mode, context) =>
  api('/checker/check', { method: 'POST', body: JSON.stringify({ text, mode, context }) });

// ─── Projects ─────────────────────────────────────────────
export const fetchProjects = () => api('/project/list');
export const getProject = (id) => api(`/project/${id}`);
export const createProject = (data) =>
  api('/project/create', { method: 'POST', body: JSON.stringify(data) });
export const updateProject = (id, data) =>
  api(`/project/${id}`, { method: 'PUT', body: JSON.stringify(data) });
export const deleteProject = (id) =>
  api(`/project/${id}`, { method: 'DELETE' });

// ─── Chat ─────────────────────────────────────────────────
export const fetchChatConversations = () => api('/chat/conversations');
export const createChatConversation = (data = {}) =>
  api('/chat/conversations', { method: 'POST', body: JSON.stringify(data) });
export const updateChatConversation = (conversationId, data = {}) =>
  api(`/chat/conversations/${conversationId}`, { method: 'PATCH', body: JSON.stringify(data) });
export const deleteChatConversation = (conversationId) =>
  api(`/chat/conversations/${conversationId}`, { method: 'DELETE' });

export const fetchChatHistory = (conversationId = null) => {
  if (!conversationId) return api('/chat/history');
  return api(`/chat/history?conversation_id=${encodeURIComponent(conversationId)}`);
};

export const sendChatMessage = (
  message,
  documentIds = [],
  conversationId = null,
  referenceConversationIds = []
) =>
  api('/chat/send', {
    method: 'POST',
    body: JSON.stringify({
      message,
      document_ids: documentIds,
      conversation_id: conversationId,
      reference_conversation_ids: referenceConversationIds,
    }),
  });
export const fetchChatDocuments = () => api('/chat/documents');
export const deleteChatDocument = (documentId) =>
  api(`/chat/documents/${documentId}`, { method: 'DELETE' });
export const clearChat = (conversationId = null) => {
  if (!conversationId) return api('/chat/clear', { method: 'DELETE' });
  return api(`/chat/clear?conversation_id=${encodeURIComponent(conversationId)}`, { method: 'DELETE' });
};
export async function uploadChatDocument(file, title = '') {
  const token = getToken();
  const form = new FormData();
  form.append('file', file);
  if (title) form.append('title', title);

  const res = await fetch(`${BASE}/chat/upload-document`, {
    method: 'POST',
    headers: { ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: form,
  });

  if (res.status === 401) {
    clearAllLocalAuthState();
    notifyAuthLogout(res.status);
  }

  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Upload failed' }));
    throw new Error(err.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

// ─── Notifications ────────────────────────────────────────
export const fetchNotifications = () => api('/notifications');
export const markNotificationsRead = (notificationIds = []) =>
  api('/notifications/mark-read', {
    method: 'PATCH',
    body: JSON.stringify({ notification_ids: notificationIds }),
  });
export const markAllNotificationsRead = () =>
  api('/notifications/mark-all-read', { method: 'PATCH', body: JSON.stringify({}) });

// ─── Settings ─────────────────────────────────────────────
export const updateSettings = (data) =>
  api('/analytics/settings', { method: 'PUT', body: JSON.stringify(data) });
export const exportUserData = () => api('/analytics/export');

// ─── AI Communication Lab (Context Studio) ────────────────
export const getAiLabMissions = () => api('/ai-learning/missions');
export const getAiLabMission = (missionId) => api(`/ai-learning/missions/${encodeURIComponent(missionId)}`);
export const getAiLabInterests = () => api('/ai-learning/interests');
export const updateAiLabInterests = (selectedRoleTrackIds, goalNote = '') =>
  api('/ai-learning/interests', {
    method: 'PUT',
    body: JSON.stringify({ selected_role_track_ids: selectedRoleTrackIds, goal_note: goalNote }),
  });
export const createAiLabAttempt = (payload) =>
  api('/ai-learning/attempts', { method: 'POST', body: JSON.stringify(payload) });
export const runAiLabAttempt = (attemptId, payload) =>
  api(`/ai-learning/attempts/${encodeURIComponent(attemptId)}/runs`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
export const submitAiLabAttempt = (attemptId, payload) =>
  api(`/ai-learning/attempts/${encodeURIComponent(attemptId)}/submit`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
export const getAiLabPatterns = () => api('/ai-learning/patterns');
export const saveAiLabPattern = (payload) =>
  api('/ai-learning/patterns', { method: 'POST', body: JSON.stringify(payload) });
export const deleteAiLabPattern = (patternId) =>
  api(`/ai-learning/patterns/${encodeURIComponent(patternId)}`, { method: 'DELETE' });
export const getAiLabReadinessSummary = () => api('/ai-learning/readiness-summary');

export default api;

export async function getInstructorAiLabEvidence(cohortId = '', blind = false, missionId = '') {
  const params = new URLSearchParams();
  if (cohortId) params.set('cohort_id', cohortId);
  if (blind) params.set('blind', 'true');
  if (missionId) params.set('mission_id', missionId);
  const qs = params.toString() ? `?${params.toString()}` : '';
  return api(`/instructor/ai-lab-evidence${qs}`);
}

export async function downloadAiLabEvidenceCsv(cohortId = '', blind = false, missionId = '') {
  const token = getToken();
  const params = new URLSearchParams();
  if (cohortId) params.set('cohort_id', cohortId);
  if (blind) params.set('blind', 'true');
  if (missionId) params.set('mission_id', missionId);
  const qs = params.toString() ? `?${params.toString()}` : '';
  const res = await fetch(`${BASE}/instructor/ai-lab-evidence/export.csv${qs}`, {
    headers: { ...(token ? { Authorization: `Bearer ${token}` } : {}) },
  });
  if (res.status === 401) {
    clearAllLocalAuthState();
    notifyAuthLogout(res.status);
  }
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Export failed' }));
    throw new Error(err.detail || `HTTP ${res.status}`);
  }
  const blob = await res.blob();
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `writewisely-ai-lab${cohortId ? `-${cohortId}` : ''}${missionId ? `-${missionId}` : ''}${blind ? '-blind' : ''}.csv`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.URL.revokeObjectURL(url);
}

export async function reviewInstructorAiLabAttempt(attemptId, payload, cohortId = '') {
  const qs = cohortId ? `?cohort_id=${encodeURIComponent(cohortId)}` : '';
  return api(`/instructor/ai-lab-evidence/${encodeURIComponent(attemptId)}/review${qs}`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}
