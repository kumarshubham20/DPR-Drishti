# DPR Drishti – presentation website

A static, single-page site (`index.html`, `site.css`, `assets/`). No JavaScript, no web fonts and no
external requests, so it works offline. Open `index.html` from inside the submission folder; the links to
the PDFs use relative paths (`../01_Concept_Note/…`).

**Status: not published.** The site has not been hosted anywhere, and no public URL exists.

Checked on 6 December 2026 in the Claude desktop app's built-in browser (Chromium): desktop and 375 px mobile
widths, light and dark themes, all 14 local links and images return 200, and nothing overflows horizontally
on mobile. It has not been checked in Firefox or Safari.

Before any **public** hosting, for example GitHub Pages:
- The screenshots in `assets/` show the NHAI sample package (NH-753B). Replace them with screenshots of a
  synthetic project, or get NHAI's permission first.
- Remove the `noindex` meta tag only if search indexing is wanted.
- Links into `../01_…` to `../08_…` only work if those folders are hosted alongside the site.
