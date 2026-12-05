import { html, nothing, type TemplateResult } from "lit";
import type { SurfaceModel } from "@a2ui/web_core";
import {
  COMPOSE,
  NOTICE,
  TITLES,
  listedGroups,
  listedThread,
  placed,
  type Entry,
  type Index,
  type Section,
} from "./layout";

export interface Page {
  surfaces: readonly SurfaceModel[];
  index: Index;
  thread: string | null;
  noticed: boolean;
  pushable: boolean;
  doneOpen: boolean;
  toggleDone: () => void;
  enablePush: () => void;
  logout: () => void;
}

function rendered(surface: SurfaceModel): TemplateResult {
  return html`<a2ui-surface .surface=${surface}></a2ui-surface>`;
}

function fixed(page: Page, id: string): TemplateResult | typeof nothing {
  const surface = page.surfaces.find((found) => found.id === id);
  return surface === undefined ? nothing : rendered(surface);
}

function messages(page: Page, section: Section): TemplateResult[] {
  return placed(page.surfaces, page.index, section).map(
    ({ entry, surface }: { entry: Entry; surface: SurfaceModel }) =>
      html`<article class="message in-${entry.section} from-${entry.author}">
        ${rendered(surface)}
      </article>`,
  );
}

function titled(section: Section, count: number): TemplateResult {
  return html`<span>${TITLES[section]}</span><span class="count">${count}</span>`;
}

function group(page: Page, section: Section): TemplateResult | typeof nothing {
  const shown = messages(page, section);
  if (shown.length === 0) {
    return nothing;
  }
  if (section !== "done") {
    return html`<section class="section ${section}">
      <h2 class="label">${titled(section, shown.length)}</h2>
      ${shown}
    </section>`;
  }
  return html`<section class="section done">
    <h2 class="label">
      <button class="fold" aria-expanded=${page.doneOpen} @click=${page.toggleDone}>
        ${titled(section, shown.length)}<span class="chevron" aria-hidden="true">›</span>
      </button>
    </h2>
    ${page.doneOpen ? shown : nothing}
  </section>`;
}

function board(page: Page): TemplateResult {
  const replies = messages(page, "replies");
  const empty = page.index.messages.length === 0;
  return html`${group(page, "needs")} ${group(page, "working")} ${group(page, "done")}
  ${empty ? html`<p class="empty">Nothing waits for you.</p>` : nothing}
  ${
    replies.length === 0
      ? nothing
      : html`<section class="section replies">
          <h2 class="label"><span>${TITLES.replies}</span></h2>
          ${replies}
        </section>`
  }`;
}

function thread(page: Page, id: string): TemplateResult {
  const listed = listedThread(page.index, id);
  return html`<header class="thread-head">
      <a class="back" href="#/" aria-label="Back to the conversation">‹</a>
      <div>
        <h1>${listed === null ? "Thread" : listed.title}</h1>
        <p>${listed === null ? "" : listed.ago}</p>
      </div>
    </header>
    <section class="notes">${messages(page, "notes")}</section>
    ${messages(page, "state")}`;
}

function side(page: Page): TemplateResult {
  return html`<nav class="side" aria-label="Threads">
    <a class="listed home ${page.thread === null ? "active" : ""}" href="#/">Conversation</a>
    ${listedGroups(page.index).map(
      (found) =>
        html`<h2 class="label">${titled(found.section, found.items.length)}</h2>
          ${found.items.map(
            (listed) =>
              html`<a
                class="listed ${listed.section} ${listed.thread === page.thread ? "active" : ""}"
                href="#/thread/${listed.thread}"
              >
                <span class="title">${listed.title}</span>
                <span class="headline">${listed.headline}</span>
                <span class="ago">${listed.ago}</span>
              </a>`,
          )}`,
    )}
  </nav>`;
}

export function view(page: Page): TemplateResult {
  const push = page.pushable
    ? html`<button class="quiet" @click=${page.enablePush}>Notify me</button>`
    : nothing;
  return html`<header class="bar">
      <a class="brand" href="#/">Steward</a>
      <span class="spacer"></span>
      ${push}
      <button class="quiet" @click=${page.logout}>Sign out</button>
    </header>
    <div class="shell">
      ${side(page)}
      <main class="conversation ${page.thread === null ? "board" : "thread"}">
        <div class="feed">${page.thread === null ? board(page) : thread(page, page.thread)}</div>
        <footer class="composer">${fixed(page, COMPOSE)}</footer>
      </main>
    </div>
    <div class="toast" role="status" aria-live="polite">
      ${page.noticed ? fixed(page, NOTICE) : nothing}
    </div>`;
}
