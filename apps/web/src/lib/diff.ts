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
