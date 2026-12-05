import { LitElement, type TemplateResult } from "lit";
import type { ActionPayload } from "@a2ui/web_core";
import { post, sessionInfo, type SessionInfo } from "./api";
import { Connection, type Surfaces } from "./connection";
import {
  EMPTY_INDEX,
  OPEN,
  SENT_FIELDS,
  actionMessage,
  decidedOf,
  isLocal,
  streamPath,
  threadHash,
  threadOf,
  type Index,
} from "./layout";
import { knownSubscription, pushSupported, subscribe } from "./push";
import { view } from "./view";

const NOTICE_SECONDS = 8;

export class StewardConsole extends LitElement {
  static override properties = {
    surfaces: { state: true },
    index: { state: true },
    thread: { state: true },
    noticed: { state: true },
    pushable: { state: true },
    doneOpen: { state: true },
  };

  surfaces: Surfaces = [];
  index: Index = EMPTY_INDEX;
  thread: string | null = threadOf(window.location.hash);
  noticed = false;
  pushable = false;
  doneOpen = false;
  private session: SessionInfo | null = null;
  private hiding = 0;
  private readonly connection = new Connection({
    changed: (surfaces) => (this.surfaces = surfaces),
    placed: (index) => (this.index = index),
    told: () => this.tell(),
    act: (action) => void this.act(action),
  });

  // the surfaces are light DOM, so the page's stylesheet reaches every component
  protected override createRenderRoot(): HTMLElement {
    return this;
  }

  override async connectedCallback(): Promise<void> {
    super.connectedCallback();
    window.addEventListener("hashchange", () => this.route());
    this.session = await sessionInfo();
    this.connection.open(streamPath(this.thread));
    await this.decided(this.session);
    this.pushable = pushSupported() && !(await knownSubscription(this.session.csrf));
  }

  private route(): void {
    this.thread = threadOf(window.location.hash);
    this.connection.open(streamPath(this.thread));
    window.scrollTo(0, 0);
  }

  private async decided(session: SessionInfo): Promise<void> {
    const component = decidedOf(window.location.search);
    if (component === null) {
      return;
    }
    window.history.replaceState(null, "", `/${window.location.hash}`);
    await post("/decisions", { component }, session.csrf);
  }

  private async act(action: ActionPayload): Promise<void> {
    if (action.name === OPEN) {
      window.location.hash = threadHash(String(action.context["thread"]));
    }
    if (isLocal(action.name) || this.session === null) {
      return;
    }
    // a pressed button in a menu or under More closes it
    this.querySelectorAll("dialog[open]").forEach((dialog) =>
      (dialog as HTMLDialogElement).close(),
    );
    await post("/actions", actionMessage(action), this.session.csrf);
    const field = SENT_FIELDS[action.name];
    const surface = this.connection.surface(action.surfaceId);
    if (field !== undefined && surface !== null) {
      surface.dataModel.set(field, "");
    }
  }

  private tell(): void {
    this.noticed = true;
    window.clearTimeout(this.hiding);
    this.hiding = window.setTimeout(() => (this.noticed = false), NOTICE_SECONDS * 1000);
  }

  private async enablePush(): Promise<void> {
    if (this.session === null) {
      return;
    }
    await subscribe(this.session.vapid, this.session.csrf);
    this.pushable = false;
  }

  private async logout(): Promise<void> {
    if (this.session !== null) {
      await post("/logout", {}, this.session.csrf);
    }
    window.location.assign("/login");
  }

  override render(): TemplateResult {
    return view({
      surfaces: this.surfaces,
      index: this.index,
      thread: this.thread,
      noticed: this.noticed,
      pushable: this.pushable,
      doneOpen: this.doneOpen,
      toggleDone: () => (this.doneOpen = !this.doneOpen),
      enablePush: () => void this.enablePush(),
      logout: () => void this.logout(),
    });
  }
}
