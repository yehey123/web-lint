# web-lint

Zero-dependency Python (>=3.11) HTML and CSS linter.

## Opt-in marker

Both `check` and `hook` lint only where a `.web-lint` marker file exists in the target file's directory or an ancestor (nearest wins):

- Empty marker (blank lines and `#` comments ignored): every `.html`, `.htm`, `.astro`, `.css` file below it.
- Otherwise: each line is an fnmatch glob on the file's posix path relative to the marker directory.
- No marker: `check` skips unmarked files and `hook` exits 0 silently.
- `dist/` is excluded during recursive scans of parent directories, but linted when `dist` or a path inside `dist/` is passed explicitly.

## Usage

```bash
web-lint check [paths...] [--root PATH] [--diff REF] [--format text|json|github]
web-lint hook --target auto|claude|agy
```

Exit codes for `check`: 0 clean, 1 findings, 2 error.

## Rules

All findings are severity `error`. Colour checks support `#rgb`, `#rrggbb`, `rgb()`, `rgba()`, `hsl()`, `hsla()`, and `oklch()` using WCAG 2.1 contrast and OKLab L and C. Colours with alpha below 1, or in unsupported syntax, are skipped. `SPC001` and `SPC005` resolve `:root` `var(--*)` custom properties before checking lengths.

Inline suppressions use `<!-- web-lint: ignore[RULE1,RULE2] -- reason -->` or `/* web-lint: ignore[RULE1,RULE2] -- reason */` on the same line or the line above; malformed directives emit `SUPP001`.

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

### Phase 3 Rule Families & `web-lint.toml`

Optional `web-lint.toml` (loaded up to `.web-lint`) supports `mode` (`"auto"`/`"dist"`), `nav_priority`, `forbidden_phrases`, `max_js_bytes`, `max_css_bytes`, `max_image_bytes`, and `allow_noindex`.

- **Extended Colour (`CLR001`–`CLR004`, `CLR006`–`CLR008`)**: Hue harmony (`<= 3` clusters), chromatic sparsity (`<= 6`), chroma ceiling (`<= 0.28`), neutral undertone cohesion (`<= 90` deg), mode lightness bounds, CTA/accent distinction, and raw chromatic literal guard.
- **Layout (`LAY001`–`LAY003`)**: Primary scroll-region overflow/overscroll, no nested scroll regions, and viewport height cap.
- **Icons & Nav (`ICO001`–`ICO006`, `NAV001`–`NAV004`)**: `24x24` UI SVG viewBox, `1.75` stroke-width, `currentColor`, icon-only labels, rail tooltips, no nav/CTA emojis, brand mark, `aria-expanded`, active nav item, and `>= 40px` primary CTA height.
- **Typography & Flow (`TYP001`–`TYP006`, `FLW001`–`FLW006`)**: Prose measure (`45ch..75ch`), body size/line-height, heading scale, no trailing period on headings/CTA, ISO `<time>`, dark font-weight `>= 400`, no external Google Fonts in `dist/`/`.astro`, primary CTA presence, panel progression, `data-flow-next`, `mailto:` subject, lazy Giscus, and `data-priority` order.
- **Dist & Audit (`SEO001`–`SEO006`, `A11Y001`–`A11Y005`, `SEC001`–`SEC003`, `SLP101`–`SLP105`, `PRF001`, `LNK001`, `AST001`–`AST003`)**: Title/meta/canonical/OG/robots+sitemap/JSON-LD, `lang`/landmarks/headings/`alt`/labels, CV/phone/`noopener`/CSP guards, cliché/skill-bar/emoji/placeholder/TODO guards, project-card proof, link resolution, and JS/CSS/image byte budgets.
