# Security Policy

**Service:** CLEANROOM — Metadata Remover Bot (`@Matadata_bot`)
**Document version:** 1.2.1 (20 December 2026)

## 1. Supported versions

| Version | Supported |
| --- | --- |
| 1.2.x | Yes |
| 1.1.x | Security fixes only |
| 1.0.x and older | No |

## 2. Reporting a vulnerability

If you find a security issue, please report it privately:

- Contact the operator through the support contact shown in `/about` inside the
  bot, or message `@Matadata_bot` on Telegram.
- Include the affected version (`/about`), a short description, reproduction
  steps and the impact you believe it has.
- Do **not** open a public issue, post proof-of-concept files publicly, or test
  the issue against other users' accounts or Telegram infrastructure.

What to expect:

- Acknowledgement within 72 hours.
- An initial assessment within 7 days and a fix or mitigation plan for
  confirmed issues.
- Credit in the changelog if you want it. There is no paid bug bounty.

Please give the operator a reasonable window to fix the issue before public
disclosure. Good-faith research that respects user privacy and does not degrade
the service will not be treated as abuse under the [Acceptable Use
Policy](docs/ACCEPTABLE_USE.md).

## 3. Security model

### 3.1 Assets

| Asset | Sensitivity | Protection |
| --- | --- | --- |
| Uploaded images and cleaned output | High | RAM only, never persisted, discarded after reply |
| Bot token | Critical | `.env` only, git-ignored, never logged, redacted from script errors |
| SQLite database | Low–medium | User IDs, public names, settings, counters; file mode `0600`; host encryption recommended |
| Admin list | Medium | `ADMIN_IDS` in `.env`; every admin command checks the caller's ID |
| Webhook secret | High (when used) | `WEBHOOK_SECRET`; validated on every webhook request |

### 3.2 Threats and controls

| Threat | Control |
| --- | --- |
| Malicious or corrupt image triggers a parser crash | Pillow/piexif/exifread run on size-limited bytes; corrupt files return a user error; unhandled errors are caught by the global error handler and never leak internals |
| Decompression bomb / huge image | `MAX_IMAGE_PIXELS` (default 50 MP) checked during inspection; Pillow's own bomb guard; download ceiling 20 MB |
| ZIP bomb or path traversal | Declared and actual uncompressed totals capped (`MAX_ZIP_TOTAL_BYTES`), 30-file cap, per-entry 20 MB cap, entries sanitised to basenames, duplicate names de-duplicated |
| Metadata survives cleaning | Pixel rebuild + byte-level re-scan; verification failure aborts delivery (fail closed) |
| HTML injection in bot messages or reports | User-controlled values escaped (`html.escape`) in report HTML and support contact; strict CSP (`default-src 'none'`) in batch reports |
| Callback spoofing / stale buttons | Callback data is a small fixed vocabulary; handlers re-check the user and settings; expired queries are answered safely |
| Quota or cooldown bypass | Access guard keyed on the Telegram user ID from the update; admins bypass by design |
| Token leak via logs or errors | Token never logged; `configure_bot.py` replaces the token with `<token>` in error output |
| Webhook spoofing | Optional secret-token header validation; HTTPS-only URL validation |
| Broadcast abuse | Admin-only, skips blocked users, handles `RetryAfter`, HTML parse mode with escaped user content where applicable |
| SQLite file read by another local user | File created/opened with `0600`; process umask `077`; container runs as unprivileged user |
| Dependency compromise | Small dependency set, pinned versions in `requirements.txt`, rebuild and re-test before upgrades |

## 4. Deployment hardening checklist

- [ ] Keep `.env` mode `600`, owned by the bot user; never commit it.
- [ ] Run as a non-root user (the provided Dockerfile uses the `cleanroom` user).
- [ ] Put the SQLite volume on an encrypted disk or encrypted volume; back up
      only if needed and encrypt backups with an expiry.
- [ ] Restrict inbound ports: long polling needs no inbound port; webhook mode
      should bind `127.0.0.1` behind Caddy/nginx with TLS.
- [ ] Set `WEBHOOK_SECRET` in webhook mode and use a long random value.
- [ ] Keep `ADMIN_IDS` minimal and review it after team changes.
- [ ] Configure container/host log rotation; do not ship logs to third parties
      without a data-processing agreement.
- [ ] Keep the host OS, Python base image and dependencies patched; re-run the
      test suite after upgrades.
- [ ] Monitor disk space for the SQLite volume and set a restart policy.
- [ ] Rotate the bot token immediately if it was ever pasted into a chat, issue
      tracker, screenshot or shell history.

## 5. Token rotation runbook

1. Open @BotFather → `/revoke` → select the bot → confirm.
2. Put the new token in `.env` (`BOT_TOKEN=...`).
3. Restart the bot (`docker compose restart` or `python -m bot`).
4. In webhook mode, re-register the webhook (the bot does this on startup) and
   rotate `WEBHOOK_SECRET`.
5. Check logs for unexpected `getUpdates`/`getMe` activity and review `/stats`.

## 6. Incident response

See [DATA_PROCESSING.md](docs/DATA_PROCESSING.md) section 8 for the data-breach
runbook. In short: revoke the token, rotate secrets, preserve logs, assess
whether any personal data was exposed (image bytes are never persisted), notify
affected users where required, and document the timeline.

## 7. Known limitations

- **Telegram sees the files.** The bot cannot change how Telegram stores or
  processes messages and files in your chat.
- **No end-to-end encryption for bot chats.** Bot conversations are cloud chats.
- **In-memory processing still uses RAM.** A compromised host could read process
  memory while a request is in flight; full-disk encryption and host hardening
  are the mitigations.
- **SQLite is not encrypted by the application.** Confidentiality at rest relies
  on OS/volume encryption plus file permissions.
- **Reactive moderation.** The bot does not detect illegal content; it relies on
  the Acceptable Use Policy, account blocking and abuse reports.
- **Admin broadcast is plain HTML.** Admins are trusted; a compromised admin
  account can message all users.
- **No formal audit.** The code and test suite are open for review, but no
  third-party security audit has been performed.

## 8. Dependency and test hygiene

```bash
python -m pytest -q            # 163 tests, including real PTB handlers against a fake Bot API
python -m compileall -q bot scripts tests
pip wheel . --no-deps -w /tmp/wheel-out   # packaging sanity check
```

Runtime dependencies: `python-telegram-bot`, `Pillow`, `piexif`, `exifread`,
`aiosqlite`, `pydantic-settings`. Development-only: `pytest`, `pytest-asyncio`.
