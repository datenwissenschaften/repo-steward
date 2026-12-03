import type { ActionPayload } from "@a2ui/web_core";

export type Slot = "compose" | "plans" | "backlog" | "notice" | "cards";

const FIXED: ReadonlySet<string> = new Set(["compose", "plans", "backlog", "notice"]);
const THREAD = /^#\/thread\/([0-9a-f]+)$/;
// actions the page handles itself; every other one goes to the steward
export const OPEN = "open";
// the field an action sends, emptied once the steward has it
export const SENT_FIELDS: Readonly<Record<string, string>> = { ask: "/draft", reply: "/reply" };

export interface ActionMessage {
  version: "1.0";
  action: {
    name: string;
    surfaceId: string;
    sourceComponentId: string;
    timestamp: string;
    context: Record<string, unknown>;
  };
}

export function slotOf(surfaceId: string): Slot {
  return FIXED.has(surfaceId) ? (surfaceId as Slot) : "cards";
}

export function threadOf(hash: string): string | null {
  const found = THREAD.exec(hash);
  return found === null ? null : (found[1] ?? null);
}

export function streamPath(thread: string | null): string {
  return thread === null ? "/stream" : `/stream/${thread}`;
}

export function threadHash(thread: string): string {
  return `#/thread/${thread}`;
}

export function actionMessage(payload: ActionPayload): ActionMessage {
  const { name, surfaceId, sourceComponentId, timestamp, context } = payload;
  return { version: "1.0", action: { name, surfaceId, sourceComponentId, timestamp, context } };
}

// the backend sends the owner back with the decision it signed or recorded
export function decidedOf(search: string): string | null {
  return new URLSearchParams(search).get("decided");
}

export function newestFirst<T>(surfaces: readonly T[]): T[] {
  return [...surfaces].reverse();
}

// whether an A2UI message creates or changes the given surface
export function touches(
  message: Record<string, { surfaceId?: string }>,
  surfaceId: string,
): boolean {
  return Object.values(message).some(
    (body) => typeof body === "object" && body !== null && body.surfaceId === surfaceId,
  );
}
