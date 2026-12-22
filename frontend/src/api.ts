export type View = "review" | "sent" | "skipped" | "discarded";
export type Config = { demo: boolean; google: boolean; microsoft: boolean; ai: boolean };
export type Mailbox = { id: number; provider: "gmail" | "outlook" | "demo"; address: string; status: string; error: string; last_synced_at: string | null };
export type Me = { email: string; name: string; tone: string; signature: string; ai: boolean; rewrite: boolean; documents: number; mailboxes: Mailbox[] };
export type Row = { id: number; from_name: string; from_addr: string; subject: string; status: string; category: string; summary: string; grounded: boolean; received_at: string };
export type List = { counts: Record<View, number>; emails: Row[] };
export type Email = Row & {
  reply_to: string; body: string; draft: string; concerns: string[]; sources: { title: string; text: string }[];
  steps: string[]; error: string; sent_at: string | null; mailbox: string;
};
export type Doc = { id: number; title: string; created_at: string; passages: number };

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export async function api<T = unknown>(path: string, method = "GET", body?: unknown): Promise<T> {
  const file = body instanceof FormData;
  let r: Response;
  try {
    r = await fetch(path, {
      method,
      headers: body && !file ? { "Content-Type": "application/json" } : undefined,
      body: file ? body : body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(0, "Can't reach the server. Check that it is running.");
  }
  if (!r.ok) {
    const detail = (await r.json().catch(() => null))?.detail;
    throw new ApiError(r.status, typeof detail === "string" ? detail : "That didn't work. Check what you entered and try again.");
  }
  return r.json();
}

/** The server stores UTC. SQLite drops the time zone, so add it back when it is missing. */
export const at = (iso: string) => new Date(/Z$|[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`);

export function when(iso: string): string {
  const d = at(iso);
  const today = d.toDateString() === new Date().toDateString();
  return today ? d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : d.toLocaleDateString([], { day: "numeric", month: "short" });
}
