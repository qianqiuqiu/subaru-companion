import { mkdtempSync, rmSync } from "node:fs";
import { join } from "node:path";
import { tmpdir } from "node:os";

import { afterEach, describe, expect, it } from "vitest";

import { SqliteMemoryStore } from "../../src/runtime/memory/sqliteMemoryStore";

describe("SqliteMemoryStore", () => {
  const tempRoots: string[] = [];

  afterEach(() => {
    for (const root of tempRoots.splice(0)) {
      rmSync(root, { force: true, recursive: true });
    }
  });

  it("builds recent turns, summary and user facts from committed turns", async () => {
    const root = mkdtempSync(join(tmpdir(), "awa-subaru-memory-"));
    tempRoots.push(root);
    const databasePath = join(root, "memory.sqlite");
    const store = new SqliteMemoryStore(databasePath);

    await store.commitTurn({
      sessionId: "session-a",
      userText: "以后叫我小林就好。",
      replyText: "好呀，那我就记住你喜欢被叫作小林。",
      affectTag: "warm",
      memoryWrites: {
        userFacts: {
          preferredName: "小林"
        }
      }
    });

    await store.commitTurn({
      sessionId: "session-a",
      userText: "我最近总是熬夜。",
      replyText: "那我会多提醒你早点休息，不许把自己累坏了。",
      affectTag: "caring",
      memoryWrites: {
        summaryNote: "用户最近熬夜，需要温柔提醒休息。"
      }
    });

    const snapshot = await store.buildContext("session-a");

    expect(snapshot.recentTurns).toHaveLength(2);
    expect(snapshot.userFacts.preferredName).toBe("小林");
    expect(snapshot.summary).toContain("熬夜");
    expect(snapshot.summary).toContain("休息");

    store.close();
  });
});
