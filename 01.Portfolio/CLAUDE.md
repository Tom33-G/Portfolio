# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

Tom Gral's personal portfolio (Data Analyst / Data Engineer): a static, single-page site in plain HTML, CSS and JavaScript. There is no build step, package manager, linter or test suite.

To preview, run `python3 -m http.server 8000` from this folder, or open `index.html` directly. Internet access is required: Tailwind 3.4.17, Ionicons 5.5.2 and the Poppins font load from CDNs.

The git root is the parent folder, which also holds separate project work (e.g. `Projet Analyse Sportive/`). Paths in `git status` and commits are therefore relative to the parent, and the parent's untidied files (including tracked `.DS_Store` files) can show up as changes.

## Architecture

**Pages.** The three "pages" (`a-propos`, `cv`, `portfolio`) are all `<article data-page="...">` elements in `index.html`. Each menu button's `data-nav` must match a `data-page`. `showPage()` in `script.js` toggles `is-active`, and CSS hides every other page. Navigation doesn't change the URL. Page content is written directly in `index.html`, except for the projects.

**Projects.** `assets/js/projects.js` contains only data (the global `PROJECTS` array). `script.js` renders the cards and derives the filter buttons from the distinct `category` values, so adding a project means editing only `projects.js`. These are classic scripts sharing globals, so `projects.js` must load before `script.js`. Values are inserted into HTML unescaped.

**JS hooks and state.** JS finds elements through `data-*` attributes, never through styling classes. State is expressed with `is-active` (pages, nav, filters) and `is-open` (mobile sidebar); their visual effect lives in `style.css`.

**Styling.** It is split in two:
- Tailwind utility classes in `index.html`, and in the card template in `script.js`, handle layout and typography. The inline `tailwind.config` defines the color palette and custom breakpoints.
- `assets/css/style.css` is plain CSS (no `@apply`) for what Tailwind doesn't do simply: gradient-border `.card`, `.panel`, `.timeline`, sidebar and page states.

Breakpoints (580 / 768 / 1024 / 1250px) are defined in both places and must stay in sync. They differ from Tailwind's defaults; `xl` (1250px) is where the sidebar sits beside the content. Palette colors are also repeated as raw HSL in `style.css` (e.g. `accent` is `hsl(45, 100%, 72%)`). The collapsed sidebar relies on fixed `max-height` values, so adding content to it may require raising them.

## Conventions

- Site text and code comments are in French. Comments are deliberately explanatory, saying why something works and what to edit; keep that style.
- `index.txt` is leftover placeholder text from the original "vCard" template, not site content.
