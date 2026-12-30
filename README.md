# web-lint

Zero-dependency Python (>=3.11) HTML and CSS linter.

## Opt-in hook

The `hook` command lints only where a `.web-lint` marker file exists in the edited file's directory or an ancestor (nearest wins):

- Empty marker (blank lines and `#` comments ignored): every `.html`, `.htm`, `.css` file below it.
- Otherwise: each line is an fnmatch glob on the file's posix path relative to the marker directory.
- No marker: the hook exits 0 silently.

`check` ignores markers.

## Usage

```bash
web-lint check [paths...] [--root PATH] [--diff REF] [--format text|json|github]
web-lint hook --target auto|claude|agy
```

Exit codes for `check`: 0 clean, 1 findings, 2 error.

## Rules

All findings are severity `error`. Colour checks use WCAG 2.1 contrast and OKLab L and C. Colours with alpha below 1, or in unsupported syntax, are skipped.

Mode bases are rules whose selector has `data-mode="dark"` or `data-mode="light"` with no descendant part. Tokens fall back to `:root`, except in CLR009.

| Rule | Checks |
|---|---|
| CLR005 | Contrast of `--ink` and `--muted` on `--bg` and `--surface`, `--primary-ink` on `--primary`, `--secondary-ink` on `--secondary`, each at least 4.5 in each mode base. Reported at the foreground token. |
| CLR009 | With both bases present, colour-valued custom properties declared in one base are declared in the other. Dark `--bg` lightness is below light `--bg` lightness. |
| CLR010 | `--bg` and `--surface` OKLCH chroma is at most 0.015 in each base. |
| CLR011 | Dark base declares `color-scheme: dark`; light base declares `color-scheme: light`. |
| CLR012 | No `gradient(` in any value, inline included. Dark `--primary` and `--accent` chroma is at most 0.10. |
| CTA001 | Each base and variant defining `--cta-bg`: chroma at least 0.09; lightness differs from `--surface` by at least 0.35; `--cta-ink` on it at least 4.5; it on `--surface` at least 3. Reported at the `--cta-bg` declaration. |
| CTA002 | (a) `background` or `background-color` using `var(--cta-bg)` only where every selector has `data-cta="primary"`. (b) A button selector without `data-cta="primary"` must not set those properties to exactly `var(--primary)`, `var(--accent)` or `var(--secondary)`. |
| CTA003 | At most one `data-cta="primary"` per HTML document. Each extra is reported. |
| SPC001 | Each px or rem length in `gap`, `row-gap`, `column-gap`, `margin*`, `padding*` has absolute px value in {0, 4, 8, 16, 24, 32, 48}. `var()` contents are skipped. |
| SPC002 | In `:root`: `--space-default` at least 2 x `--space-tight`; `--space-section` at least 2 x `--space-default`. |
| SPC003 | Per first class or id of the first selector (`[inline]` and id-less selectors skipped): at most 3 distinct non-zero absolute spacing values. Reported once, at the declaration introducing the 4th. |
| SPC004 | In one rule: `font-size` at least 20px with non-zero `margin-bottom` (longhand, or bottom part of `margin`) must have margin at least 0.75 x font-size. |
| SPC005 | `height`, `min-height`, `max-height` px literals of 16 or more are multiples of 4. |
