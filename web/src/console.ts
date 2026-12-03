import { LitElement, type TemplateResult } from "lit";
import type { ActionPayload } from "@a2ui/web_core";
import { post, sessionInfo, type SessionInfo } from "./api";
import { Connection, type Surfaces } from "./connection";
import {
  OPEN,
  SENT_FIELDS,
  actionMessage,
  decidedOf,
  streamPath,
  threadHash,
  threadOf,
} from "./layout";
import { knownSubscription, pushSupported, subscribe } from "./push";
import { view } from "./view";

const NOTICE_SECONDS = 8;

export class StewardConsole extends LitElement {
  static override properties = {
    surfaces: { state: true },
    thread: { state: true },
    noticed: { state: true },
    pushable: { state: true },
  };

  surfaces: Surfaces = [];
  thread: string | null = threadOf(window.location.hash);
  noticed = false;
  pushable = false;
  private session: SessionInfo | null = null;
  private hiding = 0;
  private readonly connection = new Connection({
    changed: (surfaces) => (this.surfaces = surfaces),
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
      return;
    }
    if (this.session === null) {
      return;
    }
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
      thread: this.thread,
      noticed: this.noticed,
      pushable: this.pushable,
      enablePush: () => void this.enablePush(),
      logout: () => void this.logout(),
    });
  }
}
