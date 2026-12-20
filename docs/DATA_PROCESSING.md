# Data Processing and Storage

This document describes, at an engineering level, how CLEANROOM handles data.
It is intended for operators, reviewers and users who want to verify the claims
in the [Privacy Policy](PRIVACY_POLICY.md).

## 1. Processing pipeline

```
Telegram update (message / callback_query)
        |
        v
AccessGuard  -- maintenance? cooldown? daily quota? (admins bypass)
        |
        v
Telegram Bot API getFile -> download_as_bytearray()   [bytes in RAM]
        |
        v
Scanner / Inspector (JPEG, PNG, WebP container walk)  [bytes in RAM]
        |
        +--> Inspect: numeric report text sent to chat
        |
        +--> Clean: decode -> EXIF orientation -> drop info ->
        |           re-encode -> byte-level verification
        |           (fails closed: nothing is sent if verification fails)
        |
        v
sendDocument(InputFile(bytes)) -> Telegram
        |
        v
buffers dropped; usage event recorded (counts and byte totals only)
```

Albums are collected in memory for `ALBUM_DEBOUNCE_SECONDS` (default 1.4 s)
before processing as one batch. ZIP archives are opened from memory; each
entry is size-checked and processed in memory. Batch results are bundled into
an in-memory ZIP containing `cleaned/`, `report/manifest.json` and
`report/report.html`, then uploaded and dropped.

Nothing in this pipeline opens a file for image data. The only files the bot
writes are the SQLite database (and SQLite's journal/WAL files) and the
operator's stdout logs.

## 2. Data inventory

| Data | Location | Persistence | Notes |
| --- | --- | --- | --- |
| Uploaded image / archive | Process RAM | Seconds | Discarded after reply; never written to disk |
| Cleaned image / batch ZIP | Process RAM | Seconds | Uploaded to Telegram, then dropped |
| Report card PNG | Process RAM | Seconds | Sent as a Telegram photo |
| Telegram user ID | SQLite `users.user_id` | Until `/forget` | Primary key |
| Username, first name | SQLite `users` | Until `/forget` | Refreshed on each interaction |
| Language | SQLite `users.language` | Until `/forget` | `en` or `hi` |
| Blocked flag | SQLite `users.is_blocked` | Until `/forget` | Set when Telegram reports the user blocked the bot |
| Settings | SQLite `settings` | Until `/forget` | Mode, format, quality, report-card toggle |
| Usage events | SQLite `usage_events` | Until `/forget` | Action, file count, bytes in/out, timestamp |
| Maintenance flag | SQLite `runtime_flags` | Until changed | Operator toggle |
| Technical logs | stdout / container log | Operator-defined rotation | No image bytes, no tokens |
| Bot token | `.env` / process env | Until rotated | Never logged or sent to users |

## 3. SQLite schema

The database is created automatically at `DATABASE_PATH` (default
`data/cleanroom.sqlite3`).

```sql
CREATE TABLE users (
    user_id       INTEGER PRIMARY KEY,
    username      TEXT,
    first_name    TEXT NOT NULL DEFAULT '',
    language      TEXT NOT NULL DEFAULT 'en',
    is_blocked    INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL,
    last_seen_at  TEXT NOT NULL
);

CREATE TABLE settings (
    user_id        INTEGER PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
    mode           TEXT NOT NULL DEFAULT 'standard',
    output_format  TEXT NOT NULL DEFAULT 'original',
    quality        INTEGER NOT NULL DEFAULT 92,
    report_card    INTEGER NOT NULL DEFAULT 1,
    updated_at     TEXT NOT NULL
);

CREATE TABLE usage_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    action      TEXT NOT NULL,
    files       INTEGER NOT NULL DEFAULT 0,
    bytes_in    INTEGER NOT NULL DEFAULT 0,
    bytes_out   INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL
);

CREATE TABLE runtime_flags (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);
```

All writes go through a single async connection guarded by a write lock.
Foreign keys are enabled; deleting a user removes the matching settings row.

## 4. Retention and deletion

| Trigger | Effect |
| --- | --- |
| Request completes | In-memory image buffers and reports are released |
| `/forget` confirmed | `usage_events` for the user, the `settings` row and the `users` row are deleted in one transaction |
| User blocks the bot | `is_blocked = 1`; record kept so broadcasts skip the user |
| Operator maintenance | `runtime_flags` row updated or deleted |
| Log rotation | Old stdout/container logs discarded per host configuration |

### Operator runbook: manual erasure

If a user cannot use `/forget`, the operator can erase the record directly.
Stop the bot first or accept a brief write race, then run:

```bash
sqlite3 data/cleanroom.sqlite3 \
  "BEGIN; DELETE FROM usage_events WHERE user_id = <ID>; \
   DELETE FROM settings WHERE user_id = <ID>; \
   DELETE FROM users WHERE user_id = <ID>; COMMIT;"
```

To erase every user record (for example before decommissioning):

```bash
sqlite3 data/cleanroom.sqlite3 \
  "DELETE FROM usage_events; DELETE FROM settings; DELETE FROM users;"
```

The bot does not store images, so there are no image files to delete. If the
operator keeps database backups, those backups contain user IDs and counters
and must be encrypted, access-controlled and expired on a schedule.

## 5. Access and isolation

- **Users** can only act on their own Telegram account; handlers derive the
  user ID from the Telegram update, never from user-supplied text.
- **Admins** (`ADMIN_IDS`) can view aggregate statistics (`/stats`), toggle
  maintenance (`/maintenance`) and send announcements (`/broadcast`). Admin
  commands check the Telegram user ID on every call.
- **Database** access is local to the bot process; the SQLite file is created
  and re-opened with mode `0600` and the process runs with umask `077`.
- **Container** runs as the unprivileged `cleanroom` user with a single volume
  for `/app/data`.
- **Network** egress is limited in practice to `api.telegram.org`; the bot makes
  no other outbound calls during image processing.

## 6. Security controls relevant to data protection

| Control | Implementation |
| --- | --- |
| In-memory processing | `download_as_bytearray()` + `io.BytesIO`; no temp files |
| Size ceilings | Download 20 MB, decoded image 50 MP, output 45 MB (hard cap 50 MB), ZIP 30 files / 80 MB declared and actual |
| Fail-closed verification | Cleaned bytes are re-scanned; residual metadata or GPS fails the job and the file is not sent |
| ZIP hardening | Path traversal sanitised to basenames, `__MACOSX` ignored, encrypted/corrupt entries skipped, duplicate names de-duplicated |
| HTML report safety | All dynamic values escaped; strict `Content-Security-Policy` meta with `default-src 'none'`; no external URLs or scripts |
| Admin surface | Numeric allowlist; broadcast escapes HTML; blocked users skipped |
| Transport | HTTPS to Telegram; optional webhook secret-token validation |
| Secrets | `.env` git-ignored; token validated but never logged; Docker image contains no secrets |

## 7. Subprocessors and third parties

| Party | Role | Data |
| --- | --- | --- |
| Telegram | Messaging platform and Bot API | Messages, files, bot replies; governed by Telegram's policies |
| Hosting provider | Runs the bot server/container | Network traffic, logs, SQLite file at rest |

No analytics, crash-reporting, image-processing API, payment processor or
advertising network is used.

## 8. Incident response

If the operator suspects a data or token compromise:

1. Revoke the bot token in BotFather and set a new `BOT_TOKEN`; restart.
2. In webhook mode, rotate `WEBHOOK_SECRET` and re-register the webhook.
3. If the SQLite file was exposed, treat user IDs, usernames, first names and
   usage counters as disclosed; notify affected users if required by law.
4. Preserve relevant logs, document the timeline, and rotate any host
   credentials that shared the environment.
5. Review [SECURITY.md](../SECURITY.md) for the reporting channel and hardening
   checklist.

Because image bytes are never persisted, a database or log leak does not expose
images or cleaned files.
