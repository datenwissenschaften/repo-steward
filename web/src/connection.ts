import {
  MessageProcessor,
  type ActionPayload,
  type ProcessableMessage,
  type SurfaceModel,
} from "@a2ui/web_core";
import { basicCatalog } from "@a2ui/web_core/catalogs/basic/v1";
import { NOTICE, touches, type Index } from "./layout";

export type Surfaces = readonly SurfaceModel[];

export interface Listener {
  changed(surfaces: Surfaces): void;
  placed(index: Index): void;
  told(): void;
  act(action: ActionPayload): void;
}

// one A2UI stream from the steward; every (re)connect starts a fresh renderer, since the stream sends every surface anew
export class Connection {
  private source: EventSource | null = null;
  private processor: MessageProcessor | null = null;
  private surfaces: Surfaces = [];

  constructor(private readonly listener: Listener) {}

  open(path: string): void {
    this.close();
    const source = new EventSource(path);
    source.onopen = () => this.reset();
    source.onmessage = (event: MessageEvent<string>) => this.receive(event.data);
    // the steward's layout: where each message sits and the side list of threads
    source.addEventListener("index", (event: MessageEvent<string>) =>
      this.listener.placed(JSON.parse(event.data) as Index),
    );
    this.source = source;
  }

  close(): void {
    if (this.source !== null) {
      this.source.close();
    }
    this.reset();
  }

  surface(id: string): SurfaceModel | null {
    return this.processor === null ? null : (this.processor.getSurface(id) ?? null);
  }

  private reset(): void {
    if (this.processor !== null) {
      this.processor.dispose();
    }
    const processor = new MessageProcessor([basicCatalog], (action) => this.listener.act(action));
    processor.onSurfaceCreated((surface) => this.show([...this.surfaces, surface]));
    processor.onSurfaceDeleted((id) => this.show(this.surfaces.filter((kept) => kept.id !== id)));
    this.processor = processor;
    this.show([]);
  }

  private receive(data: string): void {
    const message = JSON.parse(data) as ProcessableMessage & Record<string, { surfaceId?: string }>;
    if (this.processor === null) {
      return;
    }
    this.processor.processMessages(message);
    if (touches(message, NOTICE)) {
      this.listener.told();
    }
  }

  private show(surfaces: Surfaces): void {
    this.surfaces = surfaces;
    this.listener.changed(surfaces);
  }
}
