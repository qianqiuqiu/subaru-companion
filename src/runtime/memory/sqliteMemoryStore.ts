import { DatabaseSync } from "node:sqlite";

import type { AffectTag, MemorySnapshot, MemoryTurn } from "../../shared/contracts";
import type { MemoryStore } from "../providers/interfaces";

const RECENT_TURN_LIMIT = 6;

const createSummary = (recentTurns: MemoryTurn[], summaryNote?: string): string => {
  const highlights = recentTurns
    .slice(-3)
    .map((turn) => `${turn.userText} -> ${turn.replyText}`)
    .join("；");

  const pieces = [summaryNote, highlights].filter((value): value is string => Boolean(value));
  return pieces.join(" ").slice(0, 280);
};

export class SqliteMemoryStore implements MemoryStore {
  private readonly database: DatabaseSync;

  public constructor(databasePath: string) {
    this.database = new DatabaseSync(databasePath);
    this.database.exec(`
      CREATE TABLE IF NOT EXISTS turns (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id TEXT NOT NULL,
        user_text TEXT NOT NULL,
        reply_text TEXT NOT NULL,
        affect_tag TEXT NOT NULL,
        created_at INTEGER NOT NULL
      );

      CREATE TABLE IF NOT EXISTS facts (
        session_id TEXT NOT NULL,
        fact_key TEXT NOT NULL,
        fact_value TEXT NOT NULL,
        updated_at INTEGER NOT NULL,
        PRIMARY KEY (session_id, fact_key)
      );

      CREATE TABLE IF NOT EXISTS summaries (
        session_id TEXT PRIMARY KEY,
        summary TEXT NOT NULL,
        updated_at INTEGER NOT NULL
      );
    `);
  }

  public static inMemory(): SqliteMemoryStore {
    return new SqliteMemoryStore(":memory:");
  }

  public close(): void {
    this.database.close();
  }

  public async buildContext(sessionId: string): Promise<MemorySnapshot> {
    const recentTurnsDescending = this.database
      .prepare(
        `
          SELECT user_text, reply_text, affect_tag, created_at
          FROM turns
          WHERE session_id = ?
          ORDER BY created_at DESC, id DESC
          LIMIT ?
        `
      )
      .all(sessionId, RECENT_TURN_LIMIT) as Array<{
      user_text: string;
      reply_text: string;
      affect_tag: AffectTag;
      created_at: number;
    }>;

    const recentTurns = recentTurnsDescending
      .reverse()
      .map((row) => ({
        userText: row.user_text,
        replyText: row.reply_text,
        affectTag: row.affect_tag,
        createdAt: row.created_at
      }));

    const factsRows = this.database
      .prepare(
        `
          SELECT fact_key, fact_value
          FROM facts
          WHERE session_id = ?
        `
      )
      .all(sessionId) as Array<{ fact_key: string; fact_value: string }>;

    const summaryRow = this.database
      .prepare(
        `
          SELECT summary
          FROM summaries
          WHERE session_id = ?
        `
      )
      .get(sessionId) as { summary: string } | undefined;

    const userFacts = Object.fromEntries(
      factsRows.map((row) => [row.fact_key, row.fact_value])
    );

    return {
      recentTurns,
      summary: summaryRow?.summary ?? "",
      userFacts
    };
  }

  public async commitTurn(turn: {
    sessionId: string;
    userText: string;
    replyText: string;
    affectTag: AffectTag;
    memoryWrites: {
      userFacts?: Record<string, string>;
      summaryNote?: string;
    };
  }): Promise<void> {
    const createdAt = Date.now();
    this.database
      .prepare(
        `
          INSERT INTO turns (session_id, user_text, reply_text, affect_tag, created_at)
          VALUES (?, ?, ?, ?, ?)
        `
      )
      .run(turn.sessionId, turn.userText, turn.replyText, turn.affectTag, createdAt);

    for (const [factKey, factValue] of Object.entries(turn.memoryWrites.userFacts ?? {})) {
      this.database
        .prepare(
          `
            INSERT INTO facts (session_id, fact_key, fact_value, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(session_id, fact_key) DO UPDATE SET
              fact_value = excluded.fact_value,
              updated_at = excluded.updated_at
          `
        )
        .run(turn.sessionId, factKey, factValue, createdAt);
    }

    const snapshot = await this.buildContext(turn.sessionId);
    const summary = createSummary(snapshot.recentTurns, turn.memoryWrites.summaryNote);

    this.database
      .prepare(
        `
          INSERT INTO summaries (session_id, summary, updated_at)
          VALUES (?, ?, ?)
          ON CONFLICT(session_id) DO UPDATE SET
            summary = excluded.summary,
            updated_at = excluded.updated_at
        `
      )
      .run(turn.sessionId, summary, createdAt);
  }
}
