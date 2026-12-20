# CLEANROOM

### Metadata Remover · Telegram Bot · Privacy Report Engine

**CLEANROOM** is a production-grade Telegram bot that removes EXIF, GPS, camera serials,
timestamps, XMP, IPTC, embedded thumbnails, ICC profiles and hidden container blocks from
images — then proves the result with a byte-level re-scan and a visual before/after report card.

Built with Python 3.11, `python-telegram-bot` 22, Pillow, `piexif`, `exifread` and SQLite.
No emoji anywhere: every icon on the report card and HTML report is hand-drawn vector geometry.

---

## Preview

| Inspection report | Cleaned & verified report |
| --- | --- |
| ![Inspection card](demo/card_inspect.png) | ![Cleaned card](demo/card_clean.png) |

| Batch report | Already clean |
| --- | --- |
| ![Batch card](demo/card_batch.png) | ![Empty card](demo/card_empty.png) |

The batch archive in [`demo/batch_album.zip`](demo/batch_album.zip) contains `cleaned/`,
`report/manifest.json` and a self-contained dark `report/report.html` (open it in any browser).

---

## Highlights

| Area | What it does |
| --- | --- |
| **Byte-level scanner** | Walks real JPEG segments, PNG chunks and WebP RIFF chunks instead of trusting Pillow. Reports every metadata block, trailing bytes, truncation and animation flags. |
| **Deep EXIF analysis** | Device make/model, lens, serials (masked), owner, artist, hostname, software, timestamps with offset, MakerNote, UserComment, unique ID, embedded thumbnail and 25+ GPS fields (coordinates, altitude, speed, direction, accuracy, destination, area). |
| **Sidecar metadata** | XMP packets (with XMP GPS), IPTC/Photoshop blocks (with location fields), JPEG comments, PNG `tEXt`/`zTXt`/`iTXt`/`tIME`, WebP `EXIF`/`XMP`/`ICCP` chunks and ICC profiles. |
| **Exposure score** | Weighted 0–100 privacy score, grades `A+` to `F`, risk levels `CRITICAL` → `INFO`, per-category grouping and risk counters. |
| **Three cleaning modes** | `standard` (strip personal data, keep ICC), `strict` (strip everything), `location` (remove GPS, thumbnails, MakerNote and sidecars, keep camera EXIF). |
| **Rebuild, not patch** | Decodes pixels, bakes orientation into the image, re-encodes fresh data with no metadata segments, then re-scans byte-by-byte. If verification fails, the file is never delivered. |
| **Format control** | Keep original format or convert to JPEG / PNG / WebP; quality 85 / 92 / 100; output size guard. |
| **Report cards** | 1280×860 Pillow-rendered cards at 2× supersampling with custom vector icons, dark glass panels, score bars and risk badges. |
| **Albums & ZIP batches** | Telegram albums are debounced and merged; ZIP archives are validated against zip-bomb limits. Output ZIP ships cleaned files, `manifest.json` and a dark HTML report. |
| **Telegram UX** | Inline keyboards, settings menu, language switch (English / हिन्दी), reply-to-file commands, progress captions, graceful errors and callback expiry handling. |
| **Access control** | Per-user daily quota, cooldown, maintenance mode, admin bypass, admin `/stats`, `/broadcast` and runtime `/maintenance on|off`. |
| **Zero retention** | Images are downloaded into RAM, processed in memory and discarded. SQLite stores only user IDs, preferences and usage counters. |
| **Webhook or polling** | Long polling by default; set `WEBHOOK_URL` to run an HTTPS webhook listener with secret-token verification and a configurable path/port. |
| **Data erasure** | `/forget` shows a confirmation keyboard and erases the user's settings, language and usage counters from SQLite on demand. |
| **Policy pack** | Privacy Policy, Terms of Service, Acceptable Use, Data Processing, Telegram Platform Compliance, BotFather setup and Security Policy in [`docs/`](docs/) and [`SECURITY.md`](SECURITY.md); `/privacy` and `/terms` in chat. |
| **Bot profile automation** | `scripts/configure_bot.py` publishes English/Hindi commands, descriptions and the menu button through the Bot API; idempotent, with `--dry-run` and `--delete-webhook`. |
| **Tested** | 165 automated tests, including a local fake Telegram Bot API server that exercises real `python-telegram-bot` uploads, albums, ZIPs, callbacks, admin and erasure flows. |

---

---

## Documentation

| Document | Contents |
| --- | --- |
| [`docs/PRIVACY_POLICY.md`](docs/PRIVACY_POLICY.md) | What is processed, what is stored, retention, deletion, user rights |
| [`docs/TERMS_OF_SERVICE.md`](docs/TERMS_OF_SERVICE.md) | Eligibility, service scope, warranties, liability, termination |
| [`docs/ACCEPTABLE_USE.md`](docs/ACCEPTABLE_USE.md) | Prohibited content and conduct, enforcement, abuse reporting |
| [`docs/DATA_PROCESSING.md`](docs/DATA_PROCESSING.md) | Technical data flow, SQLite schema, retention table, erasure runbook |
| [`docs/TELEGRAM_PLATFORM_COMPLIANCE.md`](docs/TELEGRAM_PLATFORM_COMPLIANCE.md) | Requirement-by-requirement mapping to Telegram's bot rules |
| [`docs/BOTFATHER_SETUP.md`](docs/BOTFATHER_SETUP.md) | Copy-paste profile, commands, descriptions and privacy-policy link |
| [`SECURITY.md`](SECURITY.md) | Threat model, deployment hardening, token rotation, disclosure policy |
| [`docs/CHANGELOG.md`](docs/CHANGELOG.md) | Release history |
| [`docs/README.md`](docs/README.md) | Documentation index and pre-launch operator checklist |

The in-bot `/privacy` and `/terms` commands carry short English and Hindi versions of the
policies; the files above are the authoritative text.

---

## How It Works

```
 Telegram update
       │
       ▼
 handlers ──► access guard (maintenance · cooldown · daily quota)
       │
       ▼
 services.pipeline ──► worker thread + concurrency semaphore
       │
       ▼
 scanner ──► inspector ──► scorer          (before state)
       │
       ▼
 cleaner ──► orientation bake ──► fresh encode ──► verification re-scan
       │
       ├──► report card (Pillow) + caption
       └──► batch bundle (ZIP + manifest + HTML report)
```

1. **Detect** — magic bytes and Pillow agree on format; container structure is scanned independently.
2. **Inspect** — EXIF (piexif → exifread → Pillow fallback), XMP, IPTC, PNG text/time, comments and ICC are converted into weighted findings.
3. **Score** — findings are weighted by privacy impact; strongest first, technical notes last.
4. **Clean** — pixels are decoded, orientation is applied, and the image is re-encoded with no metadata.
5. **Verify** — the output is re-inspected; residual personal metadata or GPS fails the job.

---

## Quick Start

### Requirements

- Python 3.11+
- A Telegram bot token from [@BotFather](https://t.me/BotFather)
- Optional: DejaVu / Liberation / Noto fonts for the report card (auto-detected)

### Local install

```bash
git clone <your-repo-url> metadata-remover-bot
cd metadata-remover-bot

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# open .env and set BOT_TOKEN=123456789:AA...

python -m bot --check     # validates token, database path and fonts
python -m bot             # starts long polling
```

Or with the Makefile:

```bash
make install-dev
make check
make run
```

### Docker

```bash
cp .env.example .env      # set BOT_TOKEN and ADMIN_IDS
docker compose up -d --build
docker compose logs -f cleanroom
```

The compose file mounts a named volume at `/app/data` for the SQLite database and runs as a
non-root user. Images never touch that volume.

### Webhook deployment (optional)

Long polling works everywhere with zero extra infrastructure. For high-traffic or
serverless-style deployments, set a public HTTPS base URL and the bot switches to
`run_webhook` automatically:

```env
WEBHOOK_URL=https://bot.example.com
WEBHOOK_LISTEN=127.0.0.1
WEBHOOK_PORT=8443
WEBHOOK_PATH=cleanroom
WEBHOOK_SECRET=change-me-to-a-random-token
```

The bot listens on `WEBHOOK_PORT`, registers `https://bot.example.com/cleanroom` with
Telegram, and validates the `X-Telegram-Bot-Api-Secret-Token` header when a secret is set.
Terminate TLS with Caddy or nginx and proxy to `127.0.0.1:8443`:

```
bot.example.com {
    reverse_proxy 127.0.0.1:8443
}
```

`WEBHOOK_URL` must be a full `https://` URL without query string or fragment; invalid
values fail fast at startup.

### Run the tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

Expected: `165 passed`. The suite covers the container scanner, inspector, GPS maths, scorer,
cleaner across all modes, config validation, SQLite repository, access guard, album buffer,
batch/ZIP engine, report renderers, CLI, bot-profile payloads, and 29 end-to-end handler tests
against a local fake Telegram Bot API server (no network, no real token).

---

## Bot Commands

| Command | Description |
| --- | --- |
| `/start` | Main menu with Inspect / Clean / Batch / Settings / Privacy / Help |
| `/inspect` | Analyse the next image, or reply to a file with `/inspect` |
| `/clean` | Clean the next image, or reply to a file with `/clean` |
| `/batch` | Instructions for albums and ZIP archives |
| `/settings` | Mode, output format, quality, report card, language |
| `/language` | Switch between English and हिन्दी |
| `/privacy` | Zero-retention policy |
| `/terms` | Terms of service and acceptable use (English / हिन्दी) |
| `/forget` | Delete stored settings, language and usage counters (with confirmation) |
| `/about` | Version, stack, capabilities and optional support contact |
| `/cancel` | Reset the pending action to Clean |
| `/stats` | Admin: users, files, bytes, batches, uptime, maintenance state |
| `/broadcast <text>` | Admin: send an HTML message to every known user |
| `/maintenance on\|off` | Admin: toggle maintenance mode at runtime |

**Tip:** Telegram recompresses images sent as *photo*. Send images as a **file** (paperclip → File)
so the bot receives the original bytes and can show the real metadata.

---

## Cleaning Modes

| Mode | Removes | Keeps |
| --- | --- | --- |
| `standard` | EXIF, GPS, XMP, IPTC, comments, thumbnails, MakerNote, trailing data | ICC color profile, pixel appearance |
| `strict` | Everything above **plus** ICC and every ancillary block | Pixels only |
| `location` | GPS block, embedded thumbnail, MakerNote, XMP, IPTC, comments | Camera make/model, lens, settings, capture time (rebuilt safely) |

Orientation is always baked into pixels before re-encoding, so rotated photos stay upright
after their EXIF is removed. Already-clean files are returned byte-for-byte unchanged
(no generational loss) when the output format is `original`.

---

## Output & Limits

| Setting | Default | Notes |
| --- | --- | --- |
| Download limit | 20 MB | Telegram `getFile` hard limit |
| Document upload | 50 MB | Cleaned files are sent as documents to stay lossless |
| Output guard | 45 MB | Configurable up to 50 MB |
| Max pixels | 50 MP | Protects against decompression bombs |
| Daily quota | 25 files | Per user; `0` = unlimited; inspections are free |
| Cooldown | 1.5 s | Per non-admin user |
| Album size | 10 images | Telegram album limit |
| ZIP batch size | 30 images | Configurable with `MAX_BATCH_FILES` |
| ZIP expanded size | 80 MB | Checked from declared sizes before extraction |

Batch archives contain:

```
cleanroom_album.zip
├── cleaned/
│   ├── clean_IMG_001.jpg
│   └── already_clean.jpg
└── report/
    ├── manifest.json
    └── report.html
```

`manifest.json` records every file, score before/after, removed findings, verification status and
warnings. `report.html` is fully self-contained (inline CSS and SVG icons, no network requests).

---

## Configuration

All variables are read from the environment or `.env` (see [`.env.example`](.env.example)).

| Variable | Default | Description |
| --- | --- | --- |
| `BOT_TOKEN` | — | **Required.** Token from @BotFather |
| `ADMIN_IDS` | empty | Comma/space separated numeric IDs; normalised and de-duplicated |
| `DATABASE_PATH` | `data/cleanroom.sqlite3` | SQLite file for users, settings, counters |
| `DEFAULT_LANGUAGE` | `en` | `en` or `hi` |
| `FREE_DAILY_LIMIT` | `25` | Cleaned files per user per UTC day; `0` unlimited |
| `COOLDOWN_SECONDS` | `1.5` | Delay between actions per user |
| `MAX_FILE_BYTES` | `20971520` | Upload cap (≤ 20 MB) |
| `MAX_IMAGE_PIXELS` | `50000000` | Decoded pixel cap |
| `MAX_OUTPUT_BYTES` | `47185920` | Cleaned file cap |
| `ALBUM_DEBOUNCE_SECONDS` | `1.4` | Album collection window |
| `MAX_BATCH_FILES` | `30` | Images per album / ZIP |
| `MAX_ZIP_TOTAL_BYTES` | `83886080` | ZIP expanded size cap |
| `MAX_CONCURRENT_JOBS` | `4` | Worker concurrency |
| `REPORT_CARD_ENABLED` | `true` | Render visual cards |
| `MAINTENANCE_MODE` | `false` | Initial maintenance state |
| `DROP_PENDING_UPDATES` | `false` | Skip backlog on startup |
| `LOG_LEVEL` | `INFO` | `DEBUG`…`CRITICAL` |
| `SUPPORT_CONTACT` | empty | Support email/handle shown in `/about` and referenced by the legal docs |
| `ENVIRONMENT` | `prod` | `dev`, `test` or `prod` |
| `WEBHOOK_URL` | empty | `https://…` public base URL; empty = long polling |
| `WEBHOOK_LISTEN` | `0.0.0.0` | Bind address for the webhook listener |
| `WEBHOOK_PORT` | `8443` | Webhook listener port |
| `WEBHOOK_PATH` | `cleanroom` | Single URL segment appended to `WEBHOOK_URL` |
| `WEBHOOK_SECRET` | empty | Optional Telegram secret-token header value |
| `CLEANROOM_FONT_REGULAR` | auto | Optional TTF override |
| `CLEANROOM_FONT_BOLD` | auto | Optional TTF override |
| `CLEANROOM_FONT_MONO` | auto | Optional TTF override |
| `APP_VERSION` | `1.2.1` | Reported in `/about` and logs |

Invalid values fail fast at startup with a clear validation message.

---

## Local CLI

The engine also ships as a small offline tool — useful for testing metadata removal without
running the bot:

```bash
python scripts/clean_file.py inspect photo.jpg
python scripts/clean_file.py inspect photo.jpg --json --card card.png

python scripts/clean_file.py clean photo.jpg --mode strict -o clean.jpg --card card.png
```

`clean` exits non-zero if post-clean verification fails.

Publish the bot profile (commands, descriptions, menu button) through the Bot API:

```bash
python scripts/configure_bot.py --dry-run
python scripts/configure_bot.py
```

Regenerate the demo assets with:

```bash
python scripts/build_demo.py
```

---

## Project Structure

```
metadata-remover-bot/
├── bot/
│   ├── main.py                 application factory, CLI flags, lifecycle hooks
│   ├── config.py               pydantic-settings configuration + validators
│   ├── constants.py            shared limits, extensions, callback namespaces
│   ├── keyboards.py            inline keyboards (geometric glyphs only)
│   ├── logging_setup.py        structured logging
│   ├── core/
│   │   ├── scanner.py          JPEG / PNG / WebP container walker
│   │   ├── inspector.py        EXIF, GPS, XMP, IPTC, PNG text, comments, ICC
│   │   ├── gps.py              DMS conversion, formatting, rationals
│   │   ├── scorer.py           weighted exposure score and grades
│   │   ├── cleaner.py          pixel rebuild, modes, verification
│   │   ├── batch.py            albums, ZIP validation, manifest, HTML bundle
│   │   ├── icons.py            hand-drawn vector icon rasteriser
│   │   ├── report_card.py      2× supersampled report card renderer
│   │   ├── html_report.py      self-contained dark HTML batch report
│   │   ├── masking.py          secret masking helpers
│   │   ├── models.py           dataclasses and enums
│   │   └── errors.py           typed error hierarchy
│   ├── db/repository.py        async SQLite schema and queries
│   ├── services/
│   │   ├── pipeline.py         thread-offloaded jobs with semaphore
│   │   ├── access.py           maintenance, cooldown, quota guard
│   │   ├── album.py            album debounce buffer
│   │   ├── telegram_io.py      media detection and safe downloads
│   │   └── container.py        dependency wiring
│   ├── handlers/               commands, media, callbacks, errors
│   ├── i18n/                   en.json, hi.json, translator
│   └── utils/                  formatting and report text builders
├── tests/                      165 tests + fake Telegram Bot API server
├── scripts/                    local CLI, demo generator, BotFather profile script
├── docs/                       privacy, terms, AUP, data processing, compliance, BotFather, changelog
├── demo/                       report card samples, batch ZIP and HTML report
├── SECURITY.md
├── Dockerfile
├── docker-compose.yml
├── Makefile
├── requirements.txt
├── pyproject.toml
└── .env.example
```

---

## Testing Coverage

| Suite | Tests | Focus |
| --- | --- | --- |
| `test_scanner.py` | 11 | JPEG segments, PNG chunks, WebP chunks, trailing data, truncation |
| `test_inspector.py` | 18 | Rich JPEG, PNG, WebP, GPS edge cases, XMP/IPTC/comments, masking |
| `test_gps.py` | 8 | DMS conversion, hemispheres, altitude, formatting |
| `test_scorer.py` | 9 | Weights, grades, category aggregation |
| `test_cleaner.py` | 20 | Standard / strict / location, orientation, conversion, verification |
| `test_config.py` | 14 | Defaults, validation, admin normalisation, webhook, support contact |
| `test_database.py` | 10 | Users, settings, quotas, stats, flags, erasure, file permissions |
| `test_services.py` | 12 | Access guard, album debounce, pipeline, i18n parity, formatting |
| `test_batch.py` | 9 | Albums, ZIP safety limits, traversal names, manifest, bundle |
| `test_reports.py` | 11 | Report cards, HTML escaping/CSP, compressed-photo wording, icons, text builders |
| `test_main.py` | 7 | CLI flags, config checks, polling vs webhook transport |
| `test_scripts.py` | 7 | Local CLI, demo generator, bot-profile payloads |
| `test_handlers.py` | 29 | End-to-end bot flows against a fake Telegram API |

The fake Telegram server records every `sendDocument`, `editMessageText` and `answerCallbackQuery`
call, so handler tests assert on real payloads, captions, keyboards and upload limits.

---

## Privacy & Security

- Images are decoded, processed and discarded in memory; no temporary image files are written.
- The SQLite database stores only user ID, username, first name, language, settings and counters;
  the file is created with mode `0600` and the bot runs with umask `077`.
- `/forget` erases stored settings and counters on request; see [`docs/PRIVACY_POLICY.md`](docs/PRIVACY_POLICY.md).
- The bot does not scan or moderate images; prohibited use is governed by [`docs/ACCEPTABLE_USE.md`](docs/ACCEPTABLE_USE.md).
- Every cleaned file is verified by the same byte-level scanner before delivery.
- ZIP archives are checked for entry count, declared expanded size and per-entry limits before
  extraction; path traversal names are sanitised.
- Secrets (camera serials, unique IDs) are masked in reports and never echoed in full.
- No external API calls, analytics or telemetry. Report cards and HTML are rendered locally.
- Telegram itself still sees files sent to any bot — delete the chat after use for maximum privacy.

---

## License

MIT — see [LICENSE](LICENSE).
