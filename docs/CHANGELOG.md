# Changelog

All notable changes to CLEANROOM are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
semantic versioning.

## [1.2.1] — 2026-12-20

### Fixed

- **Inspection message HTML**: `report.exposure` was HTML-escaped even though the
  translation contains `<b>` tags, so Telegram displayed literal
  `&lt;b&gt;100/100&lt;/b&gt;` markup instead of bold text.
- **Telegram-compressed photos**: sending an image as a “photo” makes Telegram
  recompress it and strip EXIF/GPS before the bot receives it. The bot now shows
  a prominent banner explaining that 0/100 does not mean the original file is
  clean, tells the user to send the image as a **File**, and no longer uses
  “Already clean” / “CLEAN FILE” wording for stripped photos in the message, the
  report card status strip, empty state and caption.

### Added

- English and Hindi strings for the compressed-photo banner and stripped-photo
  card states; two regression tests (165 total).

## [1.2.0] — 2026-12-20

### Added

- **Policy and compliance documents** in `docs/`: Privacy Policy, Terms of
  Service, Acceptable Use Policy, Data Processing, Telegram Platform Compliance,
  BotFather Setup, documentation index, plus root `SECURITY.md` and this
  changelog.
- **`/terms` command** with full terms summary in English and Hindi, linked from
  `/help`; registered in the handler table.
- **`SUPPORT_CONTACT` setting**: optional support address shown in `/about`
  (HTML-escaped, validated, max 120 chars), referenced by the legal documents.
- **`scripts/configure_bot.py`**: idempotent Bot API setup for commands (EN/HI),
  long/short descriptions (EN/HI) and the command menu button; supports
  `--dry-run` and `--delete-webhook`, never prints the token.
- **Non-affiliation notice** in `/about` ("Not affiliated with Telegram").
- **File-permission hardening**: database file is chmodded to `0600` on connect
  and the process uses umask `077`.
- **Tests** for `/terms`, support contact validation/rendering, database file
  permissions and the bot profile script (163 tests total).

### Changed

- Version bumped to 1.2.0 across package metadata, Docker image tags, demo
  assets and documentation.
- `docs/README.md` documents the pre-launch operator checklist.

### Documentation

- README links to the documentation set and lists `/terms` and the new tests.

## [1.1.0] — 2026-12-20

### Added

- **Webhook transport**: `WEBHOOK_URL`, `WEBHOOK_LISTEN`, `WEBHOOK_PORT`,
  `WEBHOOK_PATH`, `WEBHOOK_SECRET`; HTTPS-only validation, optional secret-token
  header, automatic polling fallback when unset.
- **`/forget` command** with confirmation keyboard; transactional deletion of
  usage events, settings and user row.
- **Test suite expanded from 102 to 156 tests**: database repository, access
  guard, album buffer, pipeline, batch/ZIP engine, report renderers, HTML
  escaping and CSP, CLI scripts, polling vs webhook startup, `/forget` flows.
- Strict `Content-Security-Policy` meta tag in batch HTML reports.

### Changed

- Version bumped to 1.1.0; demo cards, batch archive and HTML report
  regenerated.

## [1.0.0] — 2026-12-20

### Added

- Initial release: byte-level JPEG/PNG/WebP container scanner, EXIF/GPS/XMP/
  IPTC/ICC/thumbnail inspection, 0–100 exposure score and grades, Standard /
  Strict / Location cleaning modes, orientation-safe pixel rebuild, byte-level
  post-clean verification, visual report cards with vector icons, album and ZIP
  batches with manifest and HTML report, SQLite storage for users/settings/
  counters, daily quota, cooldown, maintenance mode, admin commands, English and
  Hindi, Docker packaging and 102 tests.
