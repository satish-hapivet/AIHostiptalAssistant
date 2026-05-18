// Thin client around the FastAPI backend. Vite proxies /api → :8001 in dev.

async function postJSON(path, body) {
  const res = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(`${path} → ${res.status}`);
  return res.json();
}

export function sendIntent(text, language) {
  return postJSON('/api/intent', { text, language });
}

export function sendCard(cardId, language) {
  return postJSON('/api/card', { card_id: cardId, language });
}

export function sendStaffAlert(detail) {
  return postJSON('/api/staff-alert', { detail });
}

export async function fetchHealth() {
  try {
    const res = await fetch('/api/health');
    if (!res.ok) return null;
    return res.json();
  } catch {
    return null;
  }
}

export async function fetchHospitalName() {
  try {
    const res = await fetch('/api/hospital-info?category=general');
    if (!res.ok) return null;
    const rows = await res.json();
    const row = rows.find((r) => r.info_key === 'name');
    return row?.info_value ?? null;
  } catch {
    return null;
  }
}
