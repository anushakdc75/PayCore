const API = "/backend";
export type User = { id: string; email: string; role: string };
export type Payment = { id: string; customer_id?: string | null; amount: string | number; currency: string; status: string; capture_method: string; description?: string | null; version: number; created_at?: string };
export type Customer = { id: string; external_id?: string | null; email?: string | null; name?: string | null; metadata?: Record<string, unknown> };
export type Payout = { id: string; amount: string; currency: string; status: string; destination_reference: string; failure_code?: string | null; paid_at?: string | null };
export type WebhookEndpoint = { id: string; url: string; enabled: boolean; subscribed_events: string[] };
export type ApiKey = { id: string; name: string; key_prefix: string; created_at: string; last_used_at?: string | null; expires_at?: string | null; revoked: boolean };

export class ApiError extends Error { constructor(public status: number, message: string) { super(message); } }
export function getToken() { if (typeof window === "undefined") return null; return sessionStorage.getItem("paycore_token"); }
export function setToken(token: string | null) { if (typeof window === "undefined") return; if (token) sessionStorage.setItem("paycore_token", token); else sessionStorage.removeItem("paycore_token"); }
export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  headers.set("Accept", "application/json");
  if (options.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const token = getToken(); if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`${API}${path}`, { ...options, headers, cache: "no-store" });
  if (response.status === 204) return undefined as T;
  const raw = await response.text(); let body: any = null;
  try { body = raw ? JSON.parse(raw) : null; } catch { body = raw; }
  if (!response.ok) throw new ApiError(response.status, body?.detail || body?.message || `Request failed (${response.status})`);
  return body as T;
}
export const money = (amount: string | number, currency = "INR") => new Intl.NumberFormat("en-IN", { style: "currency", currency, maximumFractionDigits: 2 }).format(Number(amount || 0));
export const shortId = (id: string) => `${id.slice(0, 8)}…${id.slice(-4)}`;
export const dateTime = (value?: string | null) => value ? new Date(value).toLocaleString("en-IN", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "—";
