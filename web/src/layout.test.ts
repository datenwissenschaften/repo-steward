import { describe, expect, it } from "vitest";
import type { ActionPayload } from "@a2ui/web_core";
import {
  actionMessage,
  decidedOf,
  isLocal,
  listedGroups,
  listedThread,
  placed,
  streamPath,
  threadHash,
  threadOf,
  touches,
  type Index,
} from "./layout";

const INDEX: Index = {
  messages: [
    { surface: "item-a1", section: "needs", author: "maintainer" },
    { surface: "item-b2", section: "working", author: "maintainer" },
    { surface: "producer-article-12", section: "needs", author: "service" },
    { surface: "said-0", section: "replies", author: "maintainer" },
    { surface: "item-gone", section: "done", author: "maintainer" },
  ],
  threads: [
    {
      thread: "a1",
      title: "Check the uptime",
      headline: "🧑 Add it",
      section: "needs",
      ago: "2 h ago",
    },
    {
      thread: "b2",
      title: "Bigger clock",
      headline: "🔧 Working on it",
      section: "working",
      ago: "now",
    },
  ],
};
const SURFACES = ["said-0", "producer-article-12", "item-b2", "item-a1"].map((id) => ({ id }));

describe("Feature: the console places what the steward streams", () => {
  it("Scenario: each section shows its messages in the steward's order", () => {
    const needs = placed(SURFACES, INDEX, "needs").map((found) => found.surface.id);
    expect(needs).toEqual(["item-a1", "producer-article-12"]);
    expect(placed(SURFACES, INDEX, "replies").map((found) => found.entry.author)).toEqual([
      "maintainer",
    ]);
  });

  it("Scenario: a message whose surface has not arrived yet is left out", () => {
    expect(placed(SURFACES, INDEX, "done")).toEqual([]);
  });

  it("Scenario: the side list groups the threads and leaves empty sections out", () => {
    expect(listedGroups(INDEX).map((group) => [group.title, group.items.length])).toEqual([
      ["Needs you", 1],
      ["Working on it", 1],
    ]);
    expect(listedThread(INDEX, "b2")?.title).toBe("Bigger clock");
    expect(listedThread(INDEX, "ffff")).toBeNull();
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
  it("Scenario: opening a thread or a menu stays in the page", () => {
    expect([isLocal("open"), isLocal("modal"), isLocal("work")]).toEqual([true, true, false]);
  });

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
