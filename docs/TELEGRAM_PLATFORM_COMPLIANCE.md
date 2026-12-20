# Telegram Platform Compliance

**Service:** CLEANROOM — Metadata Remover Bot (`@Matadata_bot`)
**Last reviewed:** 20 December 2026
**Applies to:** Bot version 1.2.1

This document maps the bot's behaviour to the rules that apply to Telegram bots,
primarily the [Telegram Bot Platform Developer Terms of
Service](https://telegram.org/tos/bot-developers), the [Telegram Terms of
Service](https://telegram.org/tos), the [Telegram Privacy
Policy](https://telegram.org/privacy) and the [Bot API
documentation](https://core.telegram.org/bots/api). It is an internal compliance
record, not a legal opinion. Telegram can change its rules at any time; re-review
this document whenever Telegram updates its terms and at least every quarter.

Status legend: **Met** = implemented in the code or documents in this
repository; **Operator** = requires an action by whoever runs the bot;
**N/A** = not applicable to this bot.

## 1. Bot identity and profile

| Requirement | How CLEANROOM addresses it | Status |
| --- | --- | --- |
| Use your own branding; do not imply affiliation with Telegram | Product name is CLEANROOM; `/about` states "Not affiliated with Telegram"; no Telegram logo or wordmark is used in the bot name, avatar or reports | Met |
| Bot name, username and description must not misrepresent the service | Name "Metadata remover", username `@Matadata_bot`; descriptions in [BOTFATHER_SETUP.md](BOTFATHER_SETUP.md) state exactly what is removed and that processing is in memory | Met |
| Provide a command menu | 11 public commands are registered; `scripts/configure_bot.py` publishes English and Hindi menus via `setMyCommands` | Met |
| Keep profile texts accurate | Profile texts live in `scripts/configure_bot.py` next to the command list and are applied with one command | Met |
| Set a privacy policy in BotFather | Bot has `/privacy` and [PRIVACY_POLICY.md](PRIVACY_POLICY.md); the public HTTPS URL must be registered in BotFather under Bot Settings → Privacy Policy | Operator |
| Show a support contact | `SUPPORT_CONTACT` is displayed in `/about` and referenced by the legal documents | Operator |
| Respond to users predictably | Commands have fixed replies, errors are user-friendly, `/cancel` clears pending state, `/help` documents modes and limits | Met |

## 2. Privacy and data protection (Bot Developer Terms, section 4)

| Requirement | How CLEANROOM addresses it | Status |
| --- | --- | --- |
| Privacy policy easily accessible to users | `/privacy` in English and Hindi, full policy in `docs/PRIVACY_POLICY.md`, data-flow detail in `docs/DATA_PROCESSING.md` | Met |
| Collect only the data needed to operate | Only Telegram user ID, public username/first name, language, bot settings and usage counters; image bytes exist only in RAM | Met |
| Delete user data on request | `/forget` with confirmation deletes `usage_events`, `settings` and `users` in one transaction; operator runbook for manual erasure | Met |
| Delete data when retention is no longer necessary | Images are discarded after each reply; SQLite records are limited to the account fields; operator defines log rotation | Met |
| Delete all data when the bot stops operating | Runbook in [DATA_PROCESSING.md](DATA_PROCESSING.md) section 4 deletes every table and the SQLite file | Operator |
| No data scraping or aggregation beyond the service | The bot has no directory, search, crawling or export feature; it only processes files a user sends and keeps aggregate counters for the operator | Met |
| Do not mislead users to obtain data | No hidden collection, no contacts/phone requests, no forwarding of user files to third parties, no analytics SDKs | Met |
| Encrypt data at rest, stored separately from its key | SQLite contains only the minimal account record and is created with mode `0600`; operators must place `/app/data` on an encrypted disk or encrypted volume and protect the key separately | Operator |
| Alert users of a data breach | Incident-response runbook in [DATA_PROCESSING.md](DATA_PROCESSING.md) section 8 and [SECURITY.md](../SECURITY.md); operator notifies affected users where required | Operator |
| Operate in a reasonably secure environment | Non-root container user, minimal runtime image, pinned dependencies, no secrets baked into the image, security checklist in [SECURITY.md](../SECURITY.md) | Met / Operator |
| Keep credentials confidential | Bot token only in `.env` or the process environment; `.env` is git-ignored and `.dockerignore`d; token is never logged | Met |
| Rotate compromised credentials | Token-revocation steps in [SECURITY.md](../SECURITY.md) and [DATA_PROCESSING.md](DATA_PROCESSING.md) | Operator |

## 3. Code of conduct (Bot Developer Terms, section 5)

| Requirement | How CLEANROOM addresses it | Status |
| --- | --- | --- |
| Comply with Telegram Terms of Service | [TERMS_OF_SERVICE.md](TERMS_OF_SERVICE.md) and [ACCEPTABLE_USE.md](ACCEPTABLE_USE.md) mirror the prohibitions on spam, scams, violence and illegal content | Met |
| Do not spam or send unsolicited messages | The bot only replies to user-initiated updates; `/broadcast` is restricted to `ADMIN_IDS`, skips blocked users and is documented for service notices only; no marketing | Met |
| Do not impersonate Telegram or another entity | Own CLEANROOM branding; `/about` non-affiliation notice; no Telegram logos | Met |
| Do not misrepresent services or promise unachievable outcomes | Copy explains best-effort cleaning, Telegram recompression, pixel-level content not removed, limits and no warranty | Met |
| Do not circumvent rate limits or moderation | Single bot token, no proxy pooling, respects Telegram `RetryAfter` during broadcasts, no attempt to bypass API limits | Met |
| Do not distribute malware or harmful software | Only image processing; outputs are images, a ZIP of images and a script-free HTML report with a strict CSP; no executable downloads | Met |
| Do not host, link to or sell illegal or pirated goods | No marketplace, links, payments or file hosting; batch reports contain no external URLs | N/A |
| Do not promote violence, hate, harassment or non-consensual personal media | Prohibited by the AUP; the bot does not publish content; operators block and report accounts that abuse it | Met |
| Moderate user-generated content | The bot has no public feed or shared content; files are processed privately and transiently. Moderation is reactive: AUP, blocking and reporting | Met (limited by design) |
| Behave predictably | Fixed command set, deterministic modes, documented limits, maintenance mode, explicit `/forget` confirmation | Met |

## 4. Interface and user experience

| Requirement | How CLEANROOM addresses it | Status |
| --- | --- | --- |
| Interface elements must work | Every inline button maps to a callback handler; expired callbacks are answered safely; `/cancel` clears pending actions | Met |
| Buttons should be functional and consistent | Main menu, settings, language, privacy, help, terms and forget keyboards all resolve to registered callbacks; labels use geometric glyphs instead of emoji | Met |
| Do not require users to leave Telegram | All features work inside the Telegram chat; no external login, website or Mini App is needed | Met |
| Explain errors clearly | User-facing error texts cover corrupt files, animated images, size limits, quotas, cooldowns and maintenance mode | Met |

## 5. Payments and Stars

CLEANROOM is free and does not sell goods, services, digital items or Telegram
Stars. Payment sections of the Bot Developer Terms, including `/paysupport`, are
therefore **N/A**. If a future version adds payments, it must use Telegram Stars
for digital goods, provide `/paysupport`, and update this document and the Terms
of Service.

## 6. Branding and intellectual property

| Requirement | How CLEANROOM addresses it | Status |
| --- | --- | --- |
| Use separate branding, not Telegram IP | CLEANROOM name and vector-icon report cards; no Telegram logo, wordmark or trade dress; `/about` and Terms state non-affiliation | Met |
| Do not register confusingly similar names | Bot name "Metadata remover" and username `@Matadata_bot` are descriptive and not a Telegram variant | Met |
| Respect open-source licences | Project code is MIT licensed; dependencies are listed in `requirements.txt` and keep their own licences | Met |

## 7. Bot API operational practices

| Practice | Implementation |
| --- | --- |
| Request only needed update types | `allowed_updates=["message", "callback_query"]` |
| Handle rate limits | Broadcast catches `RetryAfter`, waits, retries once and pauses between sends |
| Handle blocked users | `Forbidden` responses set `is_blocked` and are skipped in later broadcasts |
| Webhook security | Optional `WEBHOOK_SECRET` validated through `X-Telegram-Bot-Api-Secret-Token`; HTTPS-only `WEBHOOK_URL` validation at startup |
| File-size compliance | Download ceiling is 20 MB, the Bot API `getFile` limit |
| Graceful shutdown | Album buffers are flushed/cancelled and the SQLite connection is closed in `post_shutdown` |
| No local Bot API server abuse | Uses the official `api.telegram.org` endpoint only |

## 8. Operator launch checklist

Complete these before inviting users:

- [ ] Set `SUPPORT_CONTACT` to a monitored address.
- [ ] Run `python scripts/configure_bot.py` to publish commands, descriptions and menu button.
- [ ] Host `docs/PRIVACY_POLICY.md` and `docs/TERMS_OF_SERVICE.md` at a public HTTPS URL.
- [ ] Register that URL in BotFather: `/mybots` → bot → **Bot Settings** → **Privacy Policy**.
- [ ] Put `/app/data` (or `data/`) on an encrypted disk or encrypted volume; confirm file mode `0600`.
- [ ] Set `ADMIN_IDS`; keep the admin list minimal.
- [ ] Decide log retention for the host/container and configure rotation.
- [ ] Add a backup policy for the SQLite file if needed; encrypt backups and set an expiry.
- [ ] Review [ACCEPTABLE_USE.md](ACCEPTABLE_USE.md) and decide who monitors the support contact for abuse reports.
- [ ] In BotFather, review group privacy: the bot works in private chats; disable group joining if you do not want it added to groups.

## 9. Known gaps and limitations

1. **Reactive moderation.** The bot does not scan images for prohibited content.
   It processes files privately and transiently, and relies on the AUP, account
   blocking and reporting. Operators who expect high-volume abuse should add an
   upstream moderation step or restrict access.
2. **Encryption at rest is environmental.** The SQLite file is permission-hardened
   by the code, but encryption depends on the host or volume configuration.
   Enabling disk/volume encryption is mandatory for full compliance with the
   Bot Developer Terms' security baseline.
3. **Public policy URL.** The legal documents exist in the repository; a public
   URL must be registered in BotFather by the operator.
4. **Logs.** Logs are written to stdout and their retention is controlled by the
   host. Operators must avoid shipping logs to third-party services without a
   data-processing agreement.
5. **Legal review.** The documents are a good-faith baseline and should be
   reviewed by a qualified lawyer before a large public launch, especially for
   GDPR, UK GDPR, DPDP Act 2023 and consumer-law formalities.

## 10. Review record

| Date | Version | Reviewer | Notes |
| --- | --- | --- | --- |
| 2026-12-20 | 1.2.0 | Operator (initial) | Initial mapping against Bot Developer Terms, Telegram ToS and Bot API docs |
