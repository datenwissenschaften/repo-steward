import { html, nothing, type TemplateResult } from "lit";
import type { SurfaceModel } from "@a2ui/web_core";
import { newestFirst, slotOf, type Slot } from "./layout";

export interface Page {
  surfaces: readonly SurfaceModel[];
  thread: string | null;
  noticed: boolean;
  pushable: boolean;
  enablePush: () => void;
  logout: () => void;
}

function shown(page: Page, slot: Slot): SurfaceModel[] {
  return page.surfaces.filter((surface) => slotOf(surface.id) === slot);
}

function rendered(list: SurfaceModel[]): TemplateResult[] {
  return list.map((surface) => html`<a2ui-surface .surface=${surface}></a2ui-surface>`);
}

function board(page: Page): TemplateResult {
  const cards = newestFirst(shown(page, "cards"));
  return html`<section class="side">${rendered(shown(page, "compose"))}</section>
    <section class="feed" aria-label="Cards">
      ${cards.length === 0 ? html`<p class="empty">Nothing waits for you.</p>` : rendered(cards)}
    </section>
    <section class="side lower">
      ${rendered([...shown(page, "plans"), ...shown(page, "backlog")])}
    </section>`;
}

function thread(page: Page): TemplateResult {
  return html`<a class="back" href="#/">← All cards</a>
    <section class="feed">${rendered(shown(page, "cards"))}</section>`;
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
    <main class=${page.thread === null ? "board" : "thread"}>
      ${page.thread === null ? board(page) : thread(page)}
    </main>
    <div class="toast" role="status" aria-live="polite">
      ${rendered(page.noticed ? shown(page, "notice") : [])}
    </div>`;
}
