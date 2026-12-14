# Eternal Library - File Guide

This is a working copy of the Eternal Library repository. The visible name is
Eternal Library, while the Python package, command name and data paths stay
`lncrawl` so existing installs and databases keep working.

The guide explains every hand-edited file and groups generated output (fonts,
hashed bundles and downloaded data) where one explanation covers the whole
group.

## Top-level files

| File | Purpose |
| --- | --- |
| `.dockerignore` | Keeps local data, environments and build output out of Docker build context. |
| `.editorconfig` | Shared indentation, line-ending and whitespace rules for editors. |
| `.gitattributes` | Git line-ending and binary-file rules. |
| `.gitignore` | Ignores databases, `.env` files, virtual environments, build output and other local state. |
| `.python-version` | Python version used by `uv` and CI. |
| `AGENTS.md` | Instructions for coding agents and contributors working in this repository. |
| `CHANGELOG.md` | Release history of the app and crawler. |
| `CLAUDE.md` | Claude-specific repository guidance; points to the same conventions as `AGENTS.md`. |
| `CODE_OF_CONDUCT.md` | Community behaviour rules for contributors. |
| `Dockerfile` | Builds the application image, including the built web UI. |
| `FILE_GUIDE.md` | This explanation of the repository layout. |
| `LICENSE` | GNU GPL v3 license. |
| `Makefile` | Developer shortcuts for install, lint, server, builds, Docker and releases. |
| `README.md` | Main setup guide and feature overview. |
| `SECURITY.md` | How to report a security problem privately. |
| `SOURCES.md` | Generated catalogue of supported novel sources. |
| `compose.yml` | Docker Compose service for running the server with persistent data. |
| `pyproject.toml` | Package metadata, dependencies, optional extras and tool configuration. |
| `run-local.sh` | Starts the server from this folder with a local `.venv`; keeps data in `.data/` by default. |
| `setup_pyi.py` | PyInstaller build script for the desktop executable. |
| `start-app.ps1` | Windows: starts the server from this folder with the local `.venv`, keeps data in `.data/`, and opens the browser named in `browser.txt` (or the first one it finds). |
| `stop-app.ps1` | Windows: stops the server on port 8181 and any server started from this folder. |
| `uv.lock` | Exact, reproducible Python dependency lock. |

## `.github/`

The GitHub automation and contribution files.

| File or folder | Purpose |
| --- | --- |
| `workflows/lint.yml` | Runs Python and web checks on pull requests. |
| `workflows/web.yml` | Builds the UI and verifies the built web output. |
| `workflows/build-docker.yml` | Builds and publishes the container image. |
| `workflows/release.yml` | Creates releases and platform builds when a version tag is pushed. |
| `workflows/index-gen.yml` | Regenerates source indexes and `SOURCES.md`. |
| `ISSUE_TEMPLATE/*` | Bug, source, new-source and feature request forms. |
| `PULL_REQUEST_TEMPLATE.md` | Checklist shown when a pull request is opened. |
| `CONTRIBUTING.md` | Development and pull-request instructions. |
| `FORKING.md` | Notes for people running their own copy. |
| `SUPPORT.md` | Where to get help. |
| `FUNDING.yml` | Sponsorship links. |
| `dependabot.yml` | Dependency update schedule. |
| `contribs.json` | Contributor metadata used by project tooling. |

## `colab/`

The Colab notebook that runs the app in Google Colab and keeps the data in Google Drive.

| File | Purpose |
| --- | --- |
| `colab/Eternal_Library.ipynb` | Installs, restores, starts, links and backs up the app in Colab; Cell 2 chooses between a GitHub clone and a repository ZIP from Drive. |
| `colab/README.md` | How to use the notebook: the `SOURCE` switch, the `My Drive/Eternal Library/app/` ZIP folder and what a bundle holds. |

## `res/` and `installer/`

| Path | Purpose |
| --- | --- |
| `res/lncrawl.svg` | Vector icon used by the web UI and PWA. |
| `res/lncrawl-icon.png` | Raster app icon used by the README and desktop packaging. |
| `res/lncrawl.ico` | Windows executable and installer icon. |
| `installer/installer.iss` | Inno Setup script for the Windows installer. |

## `scripts/`

| File | Purpose |
| --- | --- |
| `bitanon.sh` | Release helper that updates the project's short download links. |
| `bump.py` | Bumps the version in `lncrawl/VERSION`. |
| `changelog_gen.py` | Generates changelog sections from git history. |
| `check_sources.py` | Checks crawler source files for common errors. |
| `data_bundle.py` | Creates and restores portable data archives. |
| `entry_point.sh` | Container entry point: prepares paths and starts the server. |
| `index_gen.py` | Generates the source index, `SOURCES.md` and source metadata. |
| `map_hosts.py` | Maps source hostnames to crawlers for diagnosis and routing. |
| `rebrandly.sh` | Alternative release helper for short download links. |
| `review_inventory.py` | Reports source, route and translation inventory. |
| `server-compose.yml` | Compose override used by the server packaging flow. |

## `sources/`

Each Python file in `sources/en/` or `sources/zh/` is one website crawler. A
crawler declares its domains, search support, selectors and chapter parsing.
The `sources/__init__.py` and language packages load those crawlers into the
registry. `SOURCES.md` is the generated public list.

## `tests/`

| File group | Purpose |
| --- | --- |
| `test_admin_config_bulk_save.py` | Admin configuration bulk-save behavior. |
| `test_assist_estimate.py` | Estimate/assistant calculation endpoint. |
| `test_coverage_stale.py` | Stale chapter/translation coverage handling. |
| `test_crawler_junk_cleanup.py` | Cleaner removes ads and junk from chapter text. |
| `test_data_bundle.py` | Portable data bundle creation and restore. |
| `test_data_path_isolation.py` | `LNCRAWL_DATA_PATH` isolates test data. |
| `test_glossary_*.py` | Glossary extraction, merge, review, revision, translation, resume and route behavior. |
| `test_glossary_impact_cache.py` | Stored stale rows: a save, a delete and the startup backfill. |
| `test_glossary_impact_scan.py` | The source-term scan helpers for one chapter. |
| `test_glossary_progress.py` | Glossary job progress, batch writes and the retry rule. |
| `test_image_job_cleanup.py` | Temporary image/job cleanup. |
| `test_job_replay_cleanup.py` | A replay reuses the cached batches, and a delete leaves no orphan rows. |
| `test_llm_keys.py` | LLM key handling and redaction. |
| `test_llm_pool_limits.py` | LLM pool and concurrency limits. |
| `test_novel_artifacts_access.py` | Token-gated artifact downloads. |
| `test_novel_list_metadata.py` | Novel list metadata and filters. |
| `test_novel_metadata_translation.py` | Translated metadata handling. |
| `test_secrets.py` | Secret storage and encryption helpers. |
| `test_source_metadata.py` | Source metadata generation. |
| `test_source_rate_limits.py` | Per-source rate limits. |
| `test_staticfiles_guard.py` | Static-file route safety. |
| `test_summary_phase_three.py` | Summary pipeline phase-three behavior. |

## `lncrawl/` - the Python application

### Entry points and top-level modules

| File | Purpose |
| --- | --- |
| `lncrawl/VERSION` | Current release version. |
| `lncrawl/__init__.py` | Package exports and version metadata. |
| `lncrawl/__main__.py` | Allows `python -m lncrawl`; dispatches CLI commands. |
| `lncrawl/app.py` | Wires the FastAPI server, UI static files, database and routes. |
| `lncrawl/_server_errors.py` | Converts server errors into consistent API responses. |
| `lncrawl/config.py` | Runtime settings, data paths and environment handling. |
| `lncrawl/context.py` | Shared application context and dependency access. |
| `lncrawl/enums.py` | Shared enums for roles, jobs and source states. |
| `lncrawl/exceptions.py` | Application exception types. |

### `lncrawl/core/`

| File | Purpose |
| --- | --- |
| `crawler.py` | Base crawler contract and shared crawl flow. |
| `cleaner.py` | Removes ads, navigation and unwanted HTML from chapter text. |
| `diagnosis.py` | Explains why a source request was blocked or failed. |
| `legacy.py` | Compatibility helpers for older crawler APIs. |
| `models.py` | Core crawl-time data models. |
| `taskman.py` | Background task management. |
| `template.py` | Cookiecutter-style template for creating a new source. |
| `tiers.py` | Source and feature access tiers. |

### `lncrawl/commands/`

| Path | Purpose |
| --- | --- |
| `server.py` | CLI command that starts the web server. |
| `version.py` | Prints the version. |
| `config/` | Read and edit saved configuration. |
| `crawl/` | Crawl one or more novels from the command line. |
| `search/` | Search supported sources from the command line. |
| `sources/` | List and inspect source crawlers. |
| `dev/` | Development helpers and local scaffolding. |

### `lncrawl/server/`

| File or folder | Purpose |
| --- | --- |
| `app.py` | FastAPI application factory and route registration. |
| `security.py` | Authentication, tokens, password hashing and request guards. |
| `webview.py` | Serves the built React app and its static files. |
| `api/` | One route module per feature: auth, novels, reader, jobs, libraries, LLM, glossary, admin and so on. |
| `middleware/` | Request logging, error handling and security middleware. |
| `models/` | Pydantic request and response schemas. |
| `web/` | Built UI that the server serves in production. Do not edit by hand; build from `ui/`. |

### `lncrawl/services/`

The business logic behind the API and CLI.

| File | Purpose |
| --- | --- |
| `access.py` | Tier and permission checks. |
| `activity.py` | Recent activity and audit events. |
| `artifacts.py` | EPUB/JSON/TXT artifact creation and delivery. |
| `calculator.py` | Token, cost and progress calculations. |
| `chapters.py` | Chapter storage and ordering. |
| `coverage.py` | Translation and storage coverage calculations. |
| `crawler.py` | Runs crawler jobs and saves their results. |
| `db.py` | Database engine and session setup. |
| `exporter.py` | Builds downloadable novel exports. |
| `fetch.py` | Shared HTTP fetching and retry behavior. |
| `file.py` | Safe file paths and file operations. |
| `github.py` | GitHub-related metadata helpers. |
| `glossary.py` | Glossary extraction, merging and translation consistency. |
| `health.py` | Health and readiness checks. |
| `history.py` | Reading progress and history. |
| `libraries.py` | User libraries and memberships. |
| `logger.py` | Application logging. |
| `mail.py` | Outgoing email notifications. |
| `narration.py` | Text-to-speech narration and audio jobs. |
| `novels.py` | Novel metadata, search and update flows. |
| `recommendations.py` | Similar-novel recommendations. |
| `scraper.py` | Source fetching and parsing helpers. |
| `secrets.py` | Encrypted API keys and secrets. |
| `slugs.py` | Stable, safe public identifiers. |
| `summarizer.py` | Chapter and novel summaries. |
| `tags.py` | Tag extraction and filtering. |
| `translators.py` | Translation providers, failover and glossary use. |
| `users.py` | Accounts, roles and profiles. |
| `volumes.py` | Volume grouping and volume-level jobs. |

Subfolders:

- `admin/`: admin settings and diagnostics.
- `binder/`: EPUB/volume binding.
- `jobs/`: job records, runners, cancellation and the glossary batch cache.
- `llm/`: LLM providers, routing and prompt handling.
- `notifications/`: in-app and email notifications.
- `scheduler/`: timed update and maintenance jobs.
- `sources/`: source registry and per-source settings.

### Other application folders

| Path | Purpose |
| --- | --- |
| `lncrawl/dao/` | Database access objects and queries, including the glossary tables in `chapter_glossary.py` and `glossary_batch.py`. |
| `lncrawl/migrations/` | Alembic migration environment and versioned schema changes. |
| `lncrawl/assets/` | Email templates, EPUB assets and other packaged files. |
| `lncrawl/templates/` | HTML and email templates. |
| `lncrawl/utils/` | Small shared helpers for text, dates, URLs and files. |

## `ui/` - the React app

### Root and build files

| File | Purpose |
| --- | --- |
| `index.html` | HTML shell; sets the theme before paint and handles desktop tokens. |
| `package.json` | UI dependencies and scripts (`dev`, `build`, `sync`). |
| `package-lock.json` | Exact npm dependency lock. |
| `tsconfig.json` | TypeScript compiler settings. |
| `vite.config.ts` | Vite build configuration and dev proxy. |
| `.gitignore` | Ignores UI build output and local caches. |

### `ui/public/`

| File | Purpose |
| --- | --- |
| `lncrawl.svg` | App favicon and PWA icon. |
| `icons/icon-192.png`, `icons/icon-512.png` | Installed-app icons. |
| `manifest.webmanifest` | PWA name, icons and light splash/browser colors. |
| `sw.js` | Service worker for offline caching. |
| `source-card.html` | Standalone source-card preview page. |
| `format-icons.svg` | SVG symbol sheet for export formats. |
| `PRIVACY_POLICY.html`, `TERMS_OF_SERVICE.html` | Static legal pages. |

### `ui/scripts/`

| File | Purpose |
| --- | --- |
| `sync-web.mjs` | Copies a successful UI build into `lncrawl/server/web`. |
| `gen-api-types.mjs` | Generates TypeScript types from the server API schema. |

### `ui/src/` top-level

| File | Purpose |
| --- | --- |
| `main.tsx` | Mounts React and loads global CSS. |
| `App.tsx` | Router, auth guard and page layout. |
| `index.css` | Tailwind layers, design tokens, app themes and reader themes. |
| `vite-env.d.ts` | Vite TypeScript declarations. |

### `ui/src/api/`

| File | Purpose |
| --- | --- |
| `client.ts` | Shared fetch client, auth header and error handling. |
| `auth.ts` | Login, logout and session endpoints. |
| `admin.ts` | Admin settings and diagnostics endpoints. |
| `history.ts` | Reading history and progress endpoints. |
| `jobs.ts` | Job list, detail and cancel/retry endpoints. |
| `libraries.ts` | Library CRUD and membership endpoints. |
| `llm.ts` | LLM keys, models and usage endpoints. |
| `novelWorkspace.ts` | Novel workspace tabs and actions. |
| `novels.ts` | Novel list, detail, search and metadata endpoints. |
| `profile.ts` | User profile and account endpoints. |
| `reader.ts` | Chapters, translations and narration. |
| `sources.ts` | Source list, expansion and status. |
| `sourceLimits.ts` | Per-source rate-limit settings. |
| `volumes.ts` | Volume endpoints. |
| `schema.d.ts` | Generated API types; do not hand-edit. |

### `ui/src/auth/`

| File | Purpose |
| --- | --- |
| `store.tsx` | Auth state provider and session refresh. |
| `guard.tsx` | Redirects unauthenticated users to the login screen. |
| `token.ts` | Stores and reads the desktop/browser token safely. |

### `ui/src/components/`

- `shell/`: `AppShell.tsx` (navigation/layout) and `ThemeToggle.tsx` (Light/Paper/Dark app theme switch).
- `reader/`: reader controls, `DisplaySettings.tsx` (White/Paper/Sepia/Night), `ChapterList.tsx`, `AudioBar.tsx`, summary and terms panels, and `useReadingProgress.ts`.
- `novels/`: `NovelCard.tsx`, `ContinueReading.tsx` and `AddToLibraryDialog.tsx`.
- `libraries/`: library cards, forms and the novel picker.
- `jobs/`: job cards, details, progress, status badges and search results.
- `glossary/`: glossary build, terms, review, jobs, impact and data panels.
- `exports/`: `ExportBuilder.tsx` for range exports.
- `settings/`: `SourceRateLimitsPanel.tsx`.
- `sources/`: source expansion and status badges.
- `admin/`: admin gate and LLM summary card.
- `llm/`: token calculator.
- `ui/`: shared button, dialog, input, select, textarea, spinner, pager and icon primitives.

### `ui/src/lib/`

| File | Purpose |
| --- | --- |
| `theme.ts` | App themes and the Light default. |
| `readerPreferences.ts` | Reader themes, font, size and width; White is the default and Paper remains an option. |
| `reader.ts` | Reader formatting and chapter helpers. |
| `glossary.ts`, `glossaryReviewPrompt.ts` | Glossary display and review prompt logic. |
| `artifacts.ts` | Artifact download helpers. |
| `errors.ts` | Friendly API error messages. |
| `files.ts` | File naming and download helpers. |
| `format.ts` | Numbers, dates and labels. |
| `jobs.ts` | Job status and progress formatting. |
| `languages.ts` | Language names and codes. |
| `legacy.ts` | Compatibility with older saved UI state. |
| `libraries.ts` | Library labels and helpers. |
| `metadataLanguage.ts` | Metadata language selection. |
| `novels.ts` | Novel filtering and display helpers. |
| `user.ts` | User display and role helpers. |
| `cn.ts` | Class-name merge helper. |

### `ui/src/pages/`

| File | Purpose |
| --- | --- |
| `LoginPage.tsx` | First screen for signed-out users. |
| `HomePage.tsx` | Overview dashboard. |
| `RequestsPage.tsx` | Add and monitor crawl requests. |
| `NovelsPage.tsx` | Browse and filter the catalogue. |
| `NovelPage.tsx` | Novel overview, chapters, glossary, jobs and artifacts. |
| `ReaderPage.tsx` | Full reader with themes, settings and progress. |
| `LibrariesPage.tsx`, `LibraryDetailPage.tsx` | Saved libraries and their contents. |
| `ProfilePage.tsx` | Account details and preferences. |
| `SourcesPage.tsx`, `SourceCodePage.tsx` | Source list and source inspection. |
| `LlmPage.tsx` | LLM keys, models and usage. |
| `GlossaryPage.tsx` | Glossary workspace. |
| `JobDetailPage.tsx` | One background job and its log. |
| `AdminSettingsPage.tsx` | Admin configuration. |
| `NotFoundPage.tsx` | Unknown-route screen. |

## Generated and local-only files

- `lncrawl/server/web/assets/*.js` and `*.css`: hashed Vite output. Rebuild from `ui/`; do not edit.
- `lncrawl/server/web/assets/*.woff2`: reader/serif fonts packaged by Vite.
- `lncrawl/server/web/icons/*`: copied PWA icons.
- `.data/`, `.venv/`, `node_modules/`, `dist/`, `build/`, `logs/`, `__pycache__/`, `.env` and database files: local state, intentionally excluded from this copy.
- `browser.txt`, `app-icon.ico` and `app-stop-icon.ico`: your own browser choice and shortcut icons; git ignores them.
- `ui/src/api/schema.d.ts`: generated API types; regenerate with the UI script.

## Defaults that matter

- The app shell starts in **Light** (`ui/src/lib/theme.ts`, `ui/index.html`).
- The reader starts in **White** (`readerPreferences.ts`), and **Paper** is still selectable with Sepia and Night.
- The app shell and installed-app splash use white (`#ffffff`).
- The Python package, command and data paths remain `lncrawl`; only the visible brand is Eternal Library.

## Run this copy

```bash
cd "Eternal Library"
uv sync --all-extras --all-groups
./run-local.sh
```

`run-local.sh` uses the local `.venv` and `./.data`. For verification in this
workspace, the existing project virtual environment was used with a copied data
folder, so this clean copy did not need a second environment.

On Windows, `start-app.ps1` starts the same server from this folder and opens the
browser named in `browser.txt`; `stop-app.ps1` stops it. Both work without an
administrator account.
