import { describe, expect, it } from "vitest";
import type { ActionPayload } from "@a2ui/web_core";
import {
  actionMessage,
  decidedOf,
  newestFirst,
  slotOf,
  streamPath,
  threadHash,
  threadOf,
  touches,
} from "./layout";

describe("Feature: the console places what the steward streams", () => {
  it("Scenario: the fixed surfaces keep their places and every other surface is a card", () => {
    expect(["compose", "plans", "backlog", "notice"].map(slotOf)).toEqual([
      "compose",
      "plans",
      "backlog",
      "notice",
    ]);
    expect(slotOf("item-1a2b3c4d")).toBe("cards");
    expect(slotOf("producer-article-12")).toBe("cards");
  });

  it("Scenario: the newest card comes first", () => {
    expect(newestFirst(["old", "new"])).toEqual(["new", "old"]);
  });

  it("Scenario: a thread has its own address and stream", () => {
    expect(threadOf(threadHash("1a2b3c4d"))).toBe("1a2b3c4d");
    expect(threadOf("#/")).toBeNull();
    expect(threadOf("#/thread/../x")).toBeNull();
    expect(streamPath("1a2b3c4d")).toBe("/stream/1a2b3c4d");
    expect(streamPath(null)).toBe("/stream");
  });

  it("Scenario: the backend's decision comes back in the address", () => {
    expect(decidedOf("?decided=approve_1a2b3c4d")).toBe("approve_1a2b3c4d");
    expect(decidedOf("")).toBeNull();
  });

  it("Scenario: a notice is recognised in any message that touches it", () => {
    expect(touches({ updateComponents: { surfaceId: "notice" } }, "notice")).toBe(true);
    expect(touches({ createSurface: { surfaceId: "compose" } }, "notice")).toBe(false);
  });
});

describe("Feature: the owner's action reaches the steward as an A2UI v1.0 action", () => {
  it("Scenario: only the fields of the protocol are sent", () => {
    const payload: ActionPayload = {
      name: "work",
      surfaceId: "item-1a2b3c4d",
      sourceComponentId: "work",
      timestamp: "2026-12-03T09:10:00Z",
      context: { thread: "1a2b3c4d" },
      catalogId: "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json",
    };
    expect(actionMessage(payload)).toEqual({
      version: "1.0",
      action: {
        name: "work",
        surfaceId: "item-1a2b3c4d",
        sourceComponentId: "work",
        timestamp: "2026-12-03T09:10:00Z",
        context: { thread: "1a2b3c4d" },
      },
    });
  });
});
