# Terms of Service

**Service:** CLEANROOM — Metadata Remover Bot (`@Matadata_bot`)
**Effective date:** 20 December 2026
**Version:** 1.2.1

These Terms of Service ("Terms") govern your use of the CLEANROOM Telegram bot
(the "Service"). By sending a message, command or file to the bot, you agree to
these Terms. If you do not agree, do not use the Service.

The in-bot `/terms` notice is a short summary in English and Hindi; this
document is the authoritative text. The [Privacy Policy](PRIVACY_POLICY.md) and
[Acceptable Use Policy](ACCEPTABLE_USE.md) form part of these Terms.

## 1. Who we are

The Service is operated by the person or organisation that runs this bot
instance ("we", "us", "the operator"). The operator's support contact is shown
in `/about` inside the bot. The Service is not affiliated with, endorsed by or
sponsored by Telegram.

## 2. Eligibility

You must be at least 13 years old (or the minimum age required by Telegram or
the law of your country) to use the Service. If you are under 18, you must have
permission from a parent or legal guardian. You must also comply with
[Telegram's Terms of Service](https://telegram.org/tos) and the laws that apply
to you.

## 3. What the Service does

CLEANROOM removes metadata — such as EXIF, GPS coordinates, camera serial
numbers, timestamps, XMP, IPTC, ICC profiles, comments, thumbnails and appended
container data — from images you send it, and reports what it found. It can
also inspect images without modifying them, and process albums or ZIP archives
as a batch.

The Service is a utility, not a backup service, forensic tool, archive or
guarantee of anonymity. Metadata removal is best-effort:

- The bot rebuilds pixels and re-encodes the image, then re-scans the output
  byte-by-byte before delivery. If verification fails, the file is not sent.
- Some information is part of the pixels themselves (for example a photographed
  document, a reflection, or a watermark) and is **not** metadata; the Service
  does not remove it.
- Telegram recompresses photos sent as "photo". Send files as a document to
  keep the original bytes.
- Telegram, your chat partner, your device and the recipient's software may
  process or display files in ways outside our control.

Always keep your original files and inspect the cleaned output before sharing
it.

## 4. Your content and permissions

You keep all rights to the files you send. You grant the operator only the
limited, temporary permission needed to download, inspect, clean and return
those files and to generate a report. This permission ends when the request
finishes; files are not stored.

You represent that you own the files you send or have the right to process
them, including the right to remove metadata from them.

## 5. Acceptable use

Your use of the Service must comply with the [Acceptable Use
Policy](ACCEPTABLE_USE.md). In short, you may not use the Service for illegal
content, child sexual abuse material, non-consensual intimate imagery,
harassment, fraud, malware, spam, scraping, resale of access, or attempts to
bypass quotas and technical limits.

## 6. Limits and fair use

The default limits are:

| Limit | Default |
| --- | --- |
| Maximum file size | 20 MB (Telegram Bot API download limit) |
| Images per album | 10 |
| Images per ZIP archive | 30 |
| Declared uncompressed ZIP size | 80 MB |
| Decoded image size | 50 megapixels |
| Daily cleaned files per user | 25 |
| Minimum seconds between actions | 1.5 |

Inspections do not count toward the daily cleaning quota. The operator may
change limits, add cooldowns or enable maintenance mode to keep the Service
stable. Admins configured by the operator bypass these limits for testing and
operation.

## 7. Availability and changes

The Service is provided free of charge on an "as available" basis. The operator
may change, suspend or discontinue any part of it at any time, including
modes, formats, limits, commands and supported languages. Maintenance mode may
temporarily block non-admin users. The operator is not obligated to provide
support, uptime or data export.

## 8. Disclaimer of warranties

To the maximum extent permitted by law, the Service is provided "as is" and
"as available", without warranties of any kind, express or implied, including
warranties of merchantability, fitness for a particular purpose, accuracy,
non-infringement, or that metadata removal will be complete or that the output
will be safe in every context. You use the Service at your own risk.

## 9. Limitation of liability

To the maximum extent permitted by law, the operator is not liable for any
indirect, incidental, special, consequential or punitive damages, or for any
loss of data, profits, goodwill or reputation, arising from your use of or
inability to use the Service, even if advised of the possibility of such
damages. The operator's total liability for any claim relating to the Service
is limited to the greater of (a) the amount you paid to use the Service in the
12 months before the claim, or (b) zero, because the Service is free.

Nothing in these Terms excludes or limits liability that cannot be excluded or
limited under applicable law, including mandatory consumer rights.

## 10. Indemnity

You agree to indemnify and hold harmless the operator from claims, damages,
losses and expenses (including reasonable legal fees) arising from your breach
of these Terms, your violation of law, or your infringement of the rights of
others.

## 11. Termination

You may stop using the Service at any time and erase your stored data with
`/forget`. The operator may block or restrict access to any user who violates
these Terms or the Acceptable Use Policy, or to protect the Service, other
users or the public, with or without notice. Blocked accounts are flagged in
the bot's local database.

## 12. Intellectual property

The CLEANROOM name, branding, documentation and original code are protected by
applicable intellectual property laws. The project's source code is released
under the MIT License unless stated otherwise in the repository. "Telegram" is
a trademark of Telegram FZ-LLC; it is used only to describe the platform the
bot runs on.

## 13. Third-party services

The Service runs on Telegram. Your use of Telegram is governed by Telegram's
own terms and privacy policy. The operator is not responsible for Telegram's
availability, changes to the Bot API, or how Telegram processes your messages
and files. The Service does not process payments and does not ask for payment
details.

## 14. Governing law and disputes

These Terms are governed by the laws of the operator's place of residence or
business, without regard to conflict-of-law rules. Mandatory consumer-protection
rules of your own country still apply. Before starting formal proceedings,
contact the operator using the support contact in `/about` so the issue can be
resolved informally.

## 15. Changes to these Terms

The operator may update these Terms as the Service or the law changes. The
effective date and version at the top will be updated, and material changes
will be reflected in the in-bot `/terms` text. Continuing to use the Service
after an update means you accept the revised Terms.

## 16. Contact

Use the support contact shown in `/about` inside the bot, or message
`@Matadata_bot` on Telegram.
