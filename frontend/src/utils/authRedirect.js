/**
 * utils/authRedirect.js — Safe post-auth redirect & complete local session cleanup
 */

const AUTH_STORAGE_KEYS = [
  'ww_token',
  'ww_user',
  'ww_active_tab',
  'ww_learning_level_id',
  'ww_practice_task_id',
];

/**
 * Prevent open-redirect vulnerabilities by permitting only same-origin
 * relative paths starting with a single '/'.
 */
export function sanitizeNextPath(rawPath, fallback = '/lab') {
  if (!rawPath || typeof rawPath !== 'string') return fallback;
  const trimmed = rawPath.trim();
  if (!trimmed || trimmed.length > 512) return fallback;
  if (trimmed.includes('\\') || trimmed.includes('\r') || trimmed.includes('\n')) return fallback;
  if (!trimmed.startsWith('/') || trimmed.startsWith('//')) return fallback;
  const lower = trimmed.toLowerCase();
  if (lower.startsWith('/http:') || lower.startsWith('/https:') || lower.includes('javascript:')) {
    return fallback;
  }
  return trimmed;
}

export function clearAllLocalAuthState() {
  for (const key of AUTH_STORAGE_KEYS) {
    try {
      localStorage.removeItem(key);
    } catch {
      // ignore storage errors
    }
  }
}

export function getStoredUser() {
  try {
    const raw = localStorage.getItem('ww_user');
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function isInstructorUser(user) {
  const role = (user?.app_role || '').toLowerCase();
  return role === 'instructor' || role === 'admin';
}
