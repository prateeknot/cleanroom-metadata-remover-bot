# Privacy Policy

**Service:** CLEANROOM — Metadata Remover Bot (`@Matadata_bot`)
**Effective date:** 20 December 2026
**Version:** 1.2.1

This Privacy Policy explains how the operator of this bot ("we", "us") handles
information when you use CLEANROOM on Telegram. The in-bot `/privacy` notice is
a short summary in English and Hindi; this document is the authoritative text.

## 1. Summary

- **Images are never stored.** Files you send are downloaded into RAM, processed
  in memory and discarded as soon as the reply is sent. No image, thumbnail,
  cleaned copy or report card is written to disk or logged.
- **We keep a small account record** — your Telegram user ID, username, first
  name, language, bot settings and usage counters — so quotas, preferences and
  abuse controls work.
- **We do not collect** your phone number, contacts, email, precise location,
  message history, analytics or advertising identifiers.
- **No third-party services** are called to inspect or clean images. Everything
  runs locally on the bot's server with Pillow, piexif and exifread.
- **You can erase your stored data** at any time with `/forget`.

## 2. Operator and contact

The operator is the person or organisation that runs this bot instance. The
operator's support contact is shown in `/about` inside the bot (configured via
the `SUPPORT_CONTACT` environment variable). If no contact is shown, use the
bot's Telegram username `@Matadata_bot`.

## 3. Information we process

### 3.1 Images, albums and ZIP archives

When you send a photo, image file, album or ZIP archive, the bot:

1. asks Telegram for a temporary download reference and downloads the file
   **into memory** (a byte buffer in the bot process);
2. inspects the container and metadata in memory;
3. if you requested cleaning, rebuilds the image from decoded pixels and
   re-encodes it in memory;
4. re-scans the result byte-by-byte for verification; and
5. uploads the result back to Telegram and drops the buffers.

Image bytes and cleaned copies are **not written to disk, not stored in the
database and not included in logs**. Report cards and HTML batch reports are
rendered in memory from inspection findings and file names, then sent directly
to Telegram. A ZIP batch archive is assembled in memory and sent as a Telegram
document.

Telegram itself receives and transmits the files you send to any bot, and
stores them in your chat according to Telegram's own Privacy Policy and Terms
of Service. That storage is outside our control. Delete the chat or your
messages if you want Telegram's copy removed.

### 3.2 Account and usage data stored in SQLite

The bot keeps a small local SQLite database so that settings, quotas and abuse
controls survive restarts.

| Table | Fields | Why it is stored |
| --- | --- | --- |
| `users` | `user_id`, `username`, `first_name`, `language`, `is_blocked`, `created_at`, `last_seen_at` | Identify your account, remember language, detect blocked accounts, show aggregate admin statistics |
| `settings` | `user_id`, `mode`, `output_format`, `quality`, `report_card`, `updated_at` | Remember your cleaning preferences |
| `usage_events` | `id`, `user_id`, `action`, `files`, `bytes_in`, `bytes_out`, `created_at` | Enforce the daily quota, cooldown and aggregate counters |
| `runtime_flags` | `key`, `value` | Store the operator's maintenance-mode switch |

`username` and `first_name` are the public Telegram profile fields you have set.
They are refreshed whenever you interact with the bot. Message text, file
names, image content and report contents are not stored in these tables.

### 3.3 Technical logs

The bot writes operational logs to standard output (or the container log). Log
entries contain timestamps, severity, component names, startup configuration
(environment, database path, admin count) and error details. On failures, logs
may include a Telegram update identifier, an exception traceback, or the name
of a ZIP entry that could not be read. Logs do not contain image bytes,
cleaned files, tokens or chat messages. Log retention depends on how the
operator configures the host or container logging driver (the provided
`docker-compose.yml` rotates logs at 10 MB × 3 files).

### 3.4 What we never collect

- Phone number, email address or contacts (the bot only receives Telegram
  profile data and the updates you send it).
- Location data from your device. (GPS coordinates *inside an image you send*
  are detected in memory and reported back to you; they are not stored.)
- Your other chats, groups or message history.
- Analytics, tracking pixels, advertising identifiers or cross-site identifiers.
- Cookies or local storage (the bot has no web interface for users).

## 4. Purposes and legal bases

| Purpose | Data used | Legal basis (where GDPR-style rules apply) |
| --- | --- | --- |
| Clean or inspect the file you sent | Image bytes in memory | Performance of the service you requested (contract) |
| Remember settings and language | `users`, `settings` | Performance of the service you requested (contract) |
| Enforce daily quotas, cooldowns and maintenance | `usage_events`, `runtime_flags` | Legitimate interest in keeping the service stable and preventing abuse |
| Block accounts that abuse the service | `users.is_blocked` | Legitimate interest in protecting the service and other users |
| Aggregate admin statistics | `users`, `usage_events` | Legitimate interest in operating and improving the service |
| Respond to legal requests | Data described above | Compliance with legal obligations |

We do not sell personal data, do not use it for advertising and do not build
profiles for marketing.

## 5. Retention

| Data | Retention |
| --- | --- |
| Image bytes, cleaned files, report cards, batch archives | Seconds — only for the duration of the request; discarded immediately after upload |
| Account record, settings, usage counters | Until you send `/forget` or the operator deletes them |
| Blocked-account flag | Until you send `/forget` or the operator removes it |
| Runtime flags (maintenance mode) | Until changed or deleted by the operator |
| Technical logs | Controlled by the operator's log rotation (typically days to weeks) |

Sending `/forget` opens a confirmation keyboard. Confirming deletes your row
from `users`, your row from `settings` and all of your `usage_events` in a
single database transaction. The bot then treats you as a new user. Deleting
your stored data does not delete your Telegram chat with the bot; delete the
chat manually if you want Telegram's copy removed too.

## 6. Sharing and disclosure

We do not sell or rent personal data. Data is shared only with:

- **Telegram** — as the messaging platform that transports your files,
  messages and bot replies. Telegram's handling is governed by its own
  [Privacy Policy](https://telegram.org/privacy).
- **Hosting / infrastructure provider** — the server or container platform the
  operator uses to run the bot, which may process technical logs and the SQLite
  file on the operator's behalf.
- **Authorities** — when required by applicable law, or to protect the rights,
  safety and security of users or the public.

We do not use any third-party image processing, analytics, crash-reporting or
advertising service.

## 7. Security

- Files are processed in memory and never persisted by the bot.
- Cleaned output is re-scanned byte-by-byte before it is sent; if verification
  fails, the file is not delivered.
- The SQLite database holds only the fields listed in section 3.2.
- Access to the server, `.env` file and bot token is restricted to the
  operator. The bot token is never logged or shown to users.
- Admin commands (`/stats`, `/broadcast`, `/maintenance`) are restricted to the
  numeric IDs in `ADMIN_IDS`.
- In webhook mode the bot validates Telegram's
  `X-Telegram-Bot-Api-Secret-Token` header when `WEBHOOK_SECRET` is set.

No method of transmission or storage is completely secure. Do not send files
that contain secrets you cannot afford to expose; for maximum privacy, delete
the chat after use.

## 8. Your rights

Depending on where you live, you may have the right to:

- **Access** the personal data we store about you.
- **Rectify** inaccurate data (for example, change your language or settings in
  the bot, or correct your Telegram profile).
- **Erase** your data (use `/forget`, or contact the operator).
- **Restrict or object** to processing based on legitimate interest.
- **Data portability** — receive a copy of your stored account and usage data.
- **Complain** to your local data-protection authority.

To exercise a right, contact the operator using the support contact shown in
`/about`. We aim to respond within 30 days. We may need to verify that the
request comes from the account owner (for example by replying from the same
Telegram account).

If you are in the European Economic Area or the United Kingdom, the GDPR or UK
GDPR applies. If you are in India, the Digital Personal Data Protection Act,
2023 applies. Nothing in this policy limits rights you have under mandatory
local law.

## 9. Children

The bot is not directed to children under 13 (or the minimum age required by
Telegram or local law in your country). We do not knowingly collect data from
children. If you believe a child has used the bot, contact the operator and we
will delete the stored account record. Telegram's own terms require users to
meet Telegram's minimum age.

## 10. International transfers

The bot runs on the operator's server, which may be located in a different
country from you. Telegram also processes data globally. Where required, the
operator relies on appropriate safeguards for such transfers. Because images
are not stored and the account record is minimal, the practical transfer risk
is limited.

## 11. Changes to this policy

We may update this policy when the bot's behaviour or the law changes. The
effective date and version at the top will be updated, and material changes
will be reflected in the in-bot `/privacy` text. Continuing to use the bot
after an update means you accept the revised policy.

## 12. Contact

Use the support contact shown in `/about` inside the bot, or message the bot
account `@Matadata_bot`. For data-protection requests, include the Telegram
user ID shown by your Telegram account so the operator can locate the record.

## Appendix — what `/privacy` shows in the bot

The in-bot summary states, in English and Hindi, that files are downloaded into
RAM, processed in memory and discarded; that no image, thumbnail or cleaned
copy is written to disk or logged; that only Telegram ID, settings and usage
counters are stored; that reports are generated locally with Pillow; that
cleaning rebuilds pixels and every output is re-scanned; and that Telegram
itself still sees files sent to any bot. It also points to `/forget`.
