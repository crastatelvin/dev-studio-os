export interface DiffFileSummary {
  readonly path: string;
  readonly added: number;
  readonly removed: number;
}

export interface DiffSummary {
  readonly files: ReadonlyArray<DiffFileSummary>;
  readonly added: number;
  readonly removed: number;
  readonly totalLines: number;
}

export function slugForPath(path: string): string {
  return path.replace(/[^a-zA-Z0-9_-]+/g, "-").replace(/^-+|-+$/g, "") || "file";
}

export function fileFromDiffLine(line: string): string | null {
  const plus = /^\+\+\+ b\/(.+)$/.exec(line);
  if (plus?.[1]) return plus[1];
  const git = /^diff --git a\/.+ b\/(.+)$/.exec(line);
  if (git?.[1]) return git[1];
  return null;
}

export function parseDiffSummary(diffText: string): DiffSummary {
  const files = new Map<string, { added: number; removed: number }>();
  let current: string | null = null;
  let added = 0;
  let removed = 0;
  let totalLines = 0;
  for (const line of diffText.split("\n")) {
    const file = fileFromDiffLine(line);
    if (file !== null) {
      current = file;
      if (!files.has(file)) files.set(file, { added: 0, removed: 0 });
      continue;
    }
    if (line.startsWith("@@")) {
      totalLines += 1;
      continue;
    }
    if (line.startsWith("+") && !line.startsWith("+++")) {
      added += 1;
      totalLines += 1;
      if (current !== null) {
        const entry = files.get(current);
        if (entry) entry.added += 1;
      }
      continue;
    }
    if (line.startsWith("-") && !line.startsWith("---")) {
      removed += 1;
      totalLines += 1;
      if (current !== null) {
        const entry = files.get(current);
        if (entry) entry.removed += 1;
      }
    }
  }
  return {
    files: Array.from(files.entries()).map(([path, counts]) => ({ path, ...counts })),
    added,
    removed,
    totalLines,
  };
}

export function tamperPaths(lines: ReadonlyArray<string>): string[] {
  const paths = new Set<string>();
  for (const line of lines) {
    const match = /^([^:]+?)(?::|$)/.exec(line.trim());
    if (match?.[1]) paths.add(match[1]);
  }
  return Array.from(paths);
}

export function tamperSealPair(context: Record<string, unknown>): { expected: string | null; actual: string | null } {
  const expected = context["expected_seal"] ?? context["expected_seal_sha"] ?? context["expected"];
  const actual = context["actual_seal"] ?? context["actual_seal_sha"] ?? context["actual"];
  return {
    expected: typeof expected === "string" ? expected : null,
    actual: typeof actual === "string" ? actual : null,
  };
}


export type DiffLineKind = "add" | "del" | "context" | "meta";

export interface DiffLine {
  readonly kind: DiffLineKind;
  readonly text: string;
  readonly oldLine: number | null;
  readonly newLine: number | null;
}

export interface DiffHunk {
  readonly header: string;
  readonly oldStart: number;
  readonly oldCount: number;
  readonly newStart: number;
  readonly newCount: number;
  lines: DiffLine[];
}

export interface DiffFile {
  readonly path: string;
  added: number;
  removed: number;
  readonly hunks: DiffHunk[];
}

/** Parse a unified diff into files, hunks, and old/new line numbers. */
export function parseDiff(diffText: string): DiffFile[] {
  const files: DiffFile[] = [];
  let currentFile: DiffFile | null = null;
  let currentHunk: DiffHunk | null = null;
  let oldLine = 1;
  let newLine = 1;

  for (const raw of diffText.split("\n")) {
    if (raw === "") continue;
    if (raw.startsWith("diff --git ")) {
      const match = /^diff --git a\/.+ b\/(.+)$/.exec(raw);
      if (match?.[1]) {
        currentFile = { path: match[1], added: 0, removed: 0, hunks: [] };
        files.push(currentFile);
        currentHunk = null;
      }
      continue;
    }
    if (raw.startsWith("+++ ")) {
      const match = /^\+\+\+ b\/(.+)$/.exec(raw);
      if (match?.[1] && (!currentFile || currentFile.path !== match[1])) {
        currentFile = { path: match[1], added: 0, removed: 0, hunks: [] };
        files.push(currentFile);
        currentHunk = null;
      }
      continue;
    }
    if (raw.startsWith("--- ")) continue;
    if (raw.startsWith("@@")) {
      const match = /^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@/.exec(raw);
      if (currentFile) {
        oldLine = Number(match?.[1] ?? 1);
        newLine = Number(match?.[3] ?? 1);
        currentHunk = {
          header: raw,
          oldStart: oldLine,
          oldCount: Number(match?.[2] ?? 1),
          newStart: newLine,
          newCount: Number(match?.[4] ?? 1),
          lines: [],
        };
        currentFile.hunks.push(currentHunk);
      }
      continue;
    }
    if (!currentFile || !currentHunk) continue;
    if (raw.startsWith("+")) {
      currentHunk.lines.push({ kind: "add", text: raw.slice(1), oldLine: null, newLine: newLine++ });
      currentFile.added += 1;
    } else if (raw.startsWith("-")) {
      currentHunk.lines.push({ kind: "del", text: raw.slice(1), oldLine: oldLine++, newLine: null });
      currentFile.removed += 1;
    } else if (raw.startsWith(" ")) {
      currentHunk.lines.push({ kind: "context", text: raw.slice(1), oldLine: oldLine++, newLine: newLine++ });
    } else if (raw.startsWith("\\")) {
      currentHunk.lines.push({ kind: "meta", text: raw, oldLine: null, newLine: null });
    }
  }
  return files;
}
