# CLEANROOM Documentation

This folder holds the operator, legal and Telegram-platform documents for
**CLEANROOM — Metadata Remover Bot** (`@Matadata_bot`). They describe what the
bot actually does in code, so keep them in sync when behaviour changes.

| Document | What it covers |
| --- | --- |
| [PRIVACY_POLICY.md](PRIVACY_POLICY.md) | What data is processed, what is stored in SQLite, retention, deletion, user rights |
| [TERMS_OF_SERVICE.md](TERMS_OF_SERVICE.md) | Service description, eligibility, warranties, liability, termination |
| [ACCEPTABLE_USE.md](ACCEPTABLE_USE.md) | Prohibited content and conduct, enforcement, abuse reporting |
| [DATA_PROCESSING.md](DATA_PROCESSING.md) | Technical data flow, storage schema, retention table, operator runbook |
| [TELEGRAM_PLATFORM_COMPLIANCE.md](TELEGRAM_PLATFORM_COMPLIANCE.md) | Requirement-by-requirement mapping to Telegram's bot rules and Bot API practices |
| [BOTFATHER_SETUP.md](BOTFATHER_SETUP.md) | Copy-paste BotFather profile, commands, descriptions and the automated setup script |
| [SECURITY.md](../SECURITY.md) | Security model, deployment hardening, vulnerability reporting |
| [CHANGELOG.md](CHANGELOG.md) | Release history |

## In-bot commands

The same policies are available inside Telegram:

| Command | Content |
| --- | --- |
| `/privacy` | Short zero-retention privacy notice (English and Hindi) |
| `/terms` | Short terms of service and acceptable-use notice (English and Hindi) |
| `/forget` | Confirmation keyboard that erases stored settings and counters |
| `/about` | Version, stack, storage summary and the optional support contact |

## Before a public launch

Complete these operator items once; they are the only parts that depend on who
runs the bot:

1. Set `SUPPORT_CONTACT` in `.env` to a real support address (email or Telegram
   handle). It is shown in `/about` and referenced as the contact channel by the
   legal documents.
2. Run `python scripts/configure_bot.py` (or follow
   [BOTFATHER_SETUP.md](BOTFATHER_SETUP.md)) so the bot profile, command menu
   and English/Hindi descriptions match the product.
3. Publish [PRIVACY_POLICY.md](PRIVACY_POLICY.md) and
   [TERMS_OF_SERVICE.md](TERMS_OF_SERVICE.md) at a public HTTPS URL (GitHub Pages,
   your website, or the repository itself) and add that URL to the bot's
   BotFather profile.
4. Set `ADMIN_IDS` to the Telegram user IDs that should run `/stats`,
   `/broadcast` and `/maintenance`.
5. Review [SECURITY.md](../SECURITY.md) and keep `.env` out of version control.

> The legal documents are written as a clear, good-faith baseline for a
> self-hosted utility bot. They are not a substitute for advice from a qualified
> lawyer in the operator's jurisdiction.
