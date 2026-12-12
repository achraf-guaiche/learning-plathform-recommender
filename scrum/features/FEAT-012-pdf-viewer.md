# FEAT-012: PDF viewer

**Status:** Review · **Sprint:** 2 · **Points:** 3 · **Branch:** `feature/FEAT-012-pdf-viewer`
**Specification section:** Learner requirement 4 (read PDFs in the browser)

## User story

As a learner, I want to read a PDF on its page, so that I don't have to download it.

## Acceptance criteria

- [x] A PDF opens, and every page can be reached with the keyboard
- [x] A PDF containing a script does not run it
- [x] A damaged file shows an error, not a blank area
- [x] Readable at 375, 768 and 1280 px in both themes
- [x] All checks pass

## Result

- Previous, next, direct page entry and zoom (50 to 300%, 100% fits the width); the bar stays in view on long pages
- The text can be selected and is available to screen readers; page changes are announced
- Clear messages for a damaged, protected, missing or unreachable document, with "Try again". One damaged page does
  not prevent reading the others
- A link that expires while a large file loads is replaced once, on the same page

## Decisions

- **PDF.js 6.5.438** (Apache-2.0, pinned) instead of the browser's own viewer: the same on every browser and phone,
  no scripts, and it knows the current page, which FEAT-017 needs.
- **Loaded only when a PDF is opened** (a 444 kB module and a 1.3 MB worker, outside the main bundle).
- **Its script engine (QuickJS) is not published.** Fonts, character maps and image decoders are, from our own
  address: nothing is fetched from another site.
- Pages stay white in the dark theme, as their author drew them.

## Limits

- Links and form fields inside a PDF are drawn but do nothing.
- A scanned PDF without text cannot be selected or read aloud.
- The last page is not remembered: the specification asks for resume on videos only.

## Tests

- 6 frontend tests, with PDF.js replaced: pages, zoom, messages, expired link, one damaged page
- 2 Playwright tests with real files: keyboard journey on a PDF that contains a script (recognised by PDF.js, checked
  apart), and a damaged file; the PDF screen joined the sweep for overflow and accessibility
- By hand: the 8 demo PDFs opened to their last page in Chrome
- Not tried with a real file: a password-protected PDF, and a link expiring during a slow download (both are covered
  by the frontend tests only)

**Commit message:** `feat(viewer): add PDF viewer (FEAT-012)`
