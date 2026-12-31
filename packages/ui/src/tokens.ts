/** Dev Studio OS — typed design tokens matching theme.css (D-3.2). */

export const palette = {
  obsidian950: "#07090c",
  obsidian900: "#0b0f14",
  obsidian850: "#11161d",
  obsidian800: "#161c25",
  obsidian700: "#222b37",
  obsidian600: "#344152",
  ink100: "#e9eef5",
  ink300: "#a9b4c2",
  ink500: "#6e7a8a",
  accent: "#6aa9ff",
  accentStrong: "#3f86f0",
  pass: "#3ddc97",
  warn: "#f2c14e",
  danger: "#ff5d73",
  tamper: "#c084fc",
} as const;

export const fonts = {
  sans: '"Geist", ui-sans-serif, system-ui, sans-serif',
  mono: '"Geist Mono", ui-monospace, SFMono-Regular, Menlo, monospace',
} as const;

export const motion = {
  fast: "120ms",
  base: "200ms",
  slow: "320ms",
} as const;

export type PaletteToken = keyof typeof palette;
