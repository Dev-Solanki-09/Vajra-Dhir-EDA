/**
 * Unified transaction Undo/Redo stack enforcing 1-drag = 1-undo batching (S4.02).
 */

export interface UndoEntry<T> {
  label: string;
  before: T;
  after: T;
  txId: string;
}

export class UndoStack<T> {
  private readonly maxDepth: number;
  private past: UndoEntry<T>[] = [];
  private future: UndoEntry<T>[] = [];
  private activeBatch: { label: string; before: T; last: T; txId: string; count: number } | null = null;
  private seq = 0;

  constructor(maxDepth = 200) {
    if (!Number.isInteger(maxDepth) || maxDepth < 1) {
      throw new Error('maxDepth must be a positive integer');
    }
    this.maxDepth = maxDepth;
  }

  private nextTxId(): string {
    this.seq += 1;
    if (typeof globalThis.crypto !== 'undefined' && typeof globalThis.crypto.randomUUID === 'function') {
      return `tx-${globalThis.crypto.randomUUID().slice(0, 12)}`;
    }
    return `tx-${Date.now()}-${this.seq}`;
  }

  beginBatch(label: string, initialSnapshot: T): string {
    if (this.activeBatch !== null) {
      throw new Error('UNDO_BATCH_ALREADY_ACTIVE');
    }
    const txId = this.nextTxId();
    this.activeBatch = {
      label: label.trim() || 'edit',
      before: structuredClone(initialSnapshot),
      last: structuredClone(initialSnapshot),
      txId,
      count: 0,
    };
    return txId;
  }

  recordInBatch(nextSnapshot: T): void {
    if (this.activeBatch === null) {
      throw new Error('NO_ACTIVE_UNDO_BATCH');
    }
    this.activeBatch.last = structuredClone(nextSnapshot);
    this.activeBatch.count += 1;
  }

  commitBatch(): UndoEntry<T> | null {
    if (this.activeBatch === null) {
      throw new Error('NO_ACTIVE_UNDO_BATCH');
    }
    const batch = this.activeBatch;
    this.activeBatch = null;
    if (batch.count === 0) {
      return null;
    }
    const entry: UndoEntry<T> = {
      label: batch.label,
      before: batch.before,
      after: batch.last,
      txId: batch.txId,
    };
    this.pushEntry(entry);
    return entry;
  }

  abortBatch(): T {
    if (this.activeBatch === null) {
      throw new Error('NO_ACTIVE_UNDO_BATCH');
    }
    const restored = this.activeBatch.before;
    this.activeBatch = null;
    return structuredClone(restored);
  }

  push(label: string, before: T, after: T): UndoEntry<T> {
    if (this.activeBatch !== null) {
      throw new Error('CANNOT_PUSH_DURING_ACTIVE_BATCH');
    }
    const entry: UndoEntry<T> = {
      label: label.trim() || 'edit',
      before: structuredClone(before),
      after: structuredClone(after),
      txId: this.nextTxId(),
    };
    this.pushEntry(entry);
    return entry;
  }

  private pushEntry(entry: UndoEntry<T>): void {
    this.past.push(entry);
    if (this.past.length > this.maxDepth) {
      this.past.shift();
    }
    this.future = [];
  }

  undo(): T | null {
    if (this.activeBatch !== null) {
      throw new Error('CANNOT_UNDO_DURING_ACTIVE_BATCH');
    }
    const entry = this.past.pop();
    if (!entry) {
      return null;
    }
    this.future.push(entry);
    return structuredClone(entry.before);
  }

  redo(): T | null {
    if (this.activeBatch !== null) {
      throw new Error('CANNOT_REDO_DURING_ACTIVE_BATCH');
    }
    const entry = this.future.pop();
    if (!entry) {
      return null;
    }
    this.past.push(entry);
    return structuredClone(entry.after);
  }

  counts(): { undo: number; redo: number; inBatch: boolean } {
    return {
      undo: this.past.length,
      redo: this.future.length,
      inBatch: this.activeBatch !== null,
    };
  }
}
