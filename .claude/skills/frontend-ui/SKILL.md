---
name: frontend-ui
description: Project UI/UX and React conventions. Use when creating or changing any screen, component, style, form, chart, or the video and PDF players.
---

# Frontend and UI/UX conventions

## Design

- Reuse `src/styles/tokens.css` and the components `Page`, `Button`, `Field`, `Message` and `useForm`. One accent color; the highlighter tint marks what is selected.
- Content comes first: thumbnails, titles and progress stand out; decoration does not.
- Use design tokens (CSS variables) for color, spacing, type and radius. No one-off values in components.
- Light and dark themes. Build mobile first, then check at 375, 768 and 1280 px.
- One primary action per screen. Button labels say what happens ("Publish version 4", not "OK").
- Learner screens are calm and visual; dashboard screens are dense and easy to scan.

## Every screen

- Handles loading (skeleton), empty, error with retry, and success.
- Confirms destructive actions, or offers undo.
- Shows form errors next to the field and keeps what the user typed.

## Accessibility

- Everything works with the keyboard, with a visible focus ring.
- Text contrast is at least 4.5:1. Never use color alone to carry meaning: verdicts also have a label.
- Semantic HTML, labelled inputs, `prefers-reduced-motion` respected.

## Code

- Strict TypeScript, no `any`. API types are generated from the OpenAPI schema.
- Call the API through `src/api/client.ts` (CSRF token, errors, expired session).
- A page limited to a role needs `RequireRole` in `App.tsx` and an entry in `NAVIGATION`.
- PDF.js is used only through `src/content/pdf.ts`, imported with `import()`. Never add its sandbox: scripts inside
  PDFs must not run. Its data files are published by a plugin in `vite.config.ts`.
- Record an action with `track()` from `src/tracking/tracker.ts`: it does nothing without consent. A new event type
  also needs its schema in `backend/app/schemas/events.py` and a migration for the check on `events.type`.
- Server data goes through a query library; avoid copying it into local state.
- Lists of suggestions use `content/Suggestions.tsx`, which records what was seen and opened. After a change that
  affects them, call `suggestionsChanged` or `forgetSuggestions` (`content/suggestionCache.ts`).
- Algorithm settings forms are generated from `params_model`; never hard-code one.
- Load the `dataviz` skill before writing any chart.

## Checks

In a Playwright test, wait for the new page's title after following a link, before typing: the old page stays for a
moment and can have a field with the same name (BUG-005).

Component tests for logic (`src/**/*.test.tsx`), Playwright for main journeys (`e2e/tests/`). Every screen is in `e2e/tests/screens.spec.ts`, which checks overflow and axe rules at 3 widths and 2 themes: add new screens there. Look at the real screen before reporting it as done.
