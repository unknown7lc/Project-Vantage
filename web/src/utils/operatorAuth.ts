const OPERATOR_TOKEN_KEY = 'vantage_operator_token';
const DEMO_PASSPHRASE = import.meta.env.VITE_DEMO_OPERATOR_PASS || 'vantage-admin';

export function getOperatorToken(): string | null {
  if (typeof window === 'undefined') return null;
  try {
    return sessionStorage.getItem(OPERATOR_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setOperatorToken(token: string): void {
  if (typeof window === 'undefined') return;
  try {
    sessionStorage.setItem(OPERATOR_TOKEN_KEY, token);
  } catch {
    // Ignore storage errors
  }
}

export function clearOperatorToken(): void {
  if (typeof window === 'undefined') return;
  try {
    sessionStorage.removeItem(OPERATOR_TOKEN_KEY);
  } catch {
    // Ignore storage errors
  }
}

export function isMockApiMode(): boolean {
  const apiBase = import.meta.env.VITE_API_BASE || 'http://localhost:3000';
  return apiBase.includes('localhost') || apiBase === 'mock';
}

export function verifyDemoPassphrase(passphrase: string): boolean {
  return passphrase.trim() === DEMO_PASSPHRASE;
}
