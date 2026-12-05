import type { ActionPayload } from "@a2ui/web_core";

// where the steward places a message: the board's sections and replies, a thread's notes and state
export type Section = "needs" | "working" | "done" | "replies" | "notes" | "state";
type Author = "maintainer" | "owner" | "service";

export interface Entry {
  surface: string;
  section: Section;
  author: Author;
}

export interface Listed {
  thread: string;
  title: string;
  headline: string;
  section: Section;
  ago: string;
}

export interface Index {
  messages: readonly Entry[];
  threads: readonly Listed[];
}

export interface Group<T> {
  section: Section;
  title: string;
  items: T[];
}

export const EMPTY_INDEX: Index = { messages: [], threads: [] };
// the surfaces with a place of their own: the input at the bottom and the toast
export const COMPOSE = "compose";
export const NOTICE = "notice";
// the board's sections in the order the owner reads them
const BOARD: readonly Section[] = ["needs", "working", "done"];
export const TITLES: Readonly<Record<Section, string>> = {
  needs: "Needs you",
  working: "Working on it",
  done: "Done",
  replies: "Replies",
  notes: "Notes",
  state: "Now",
};
const THREAD = /^#\/thread\/([0-9a-f]+)$/;
// actions the page handles itself; every other one goes to the steward
export const OPEN = "open";
const MODAL = "modal";
const LOCAL: ReadonlySet<string> = new Set([OPEN, MODAL]);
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

export function isLocal(name: string): boolean {
  return LOCAL.has(name);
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

// the messages of one section in the steward's order, each with the surface it shows
export function placed<T extends { id: string }>(
  surfaces: readonly T[],
  index: Index,
  section: Section,
): { entry: Entry; surface: T }[] {
  const byId = new Map(surfaces.map((surface) => [surface.id, surface]));
  return index.messages
    .filter((entry) => entry.section === section)
    .flatMap((entry) => {
      const surface = byId.get(entry.surface);
      return surface === undefined ? [] : [{ entry, surface }];
    });
}

// the side list: the threads by section, with the empty sections left out
export function listedGroups(index: Index): Group<Listed>[] {
  return BOARD.map((section) => ({
    section,
    title: TITLES[section],
    items: index.threads.filter((listed) => listed.section === section),
  })).filter((group) => group.items.length > 0);
}

export function listedThread(index: Index, thread: string): Listed | null {
  return index.threads.find((listed) => listed.thread === thread) ?? null;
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
