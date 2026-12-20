# BotFather Setup

Everything a Telegram bot needs on the platform side: profile, command menu,
descriptions in English and Hindi, privacy policy link and group behaviour.

You can apply the profile in one command with `scripts/configure_bot.py`, or
paste the same texts manually in @BotFather. The script is faster, keeps both
languages in sync and is safe to re-run.

## 1. Automated setup (recommended)

Put the token in `.env` (`BOT_TOKEN=...`) and run from the project root:

```bash
python scripts/configure_bot.py --dry-run      # inspect payloads, no network
python scripts/configure_bot.py                # apply commands + descriptions + menu
python scripts/configure_bot.py --delete-webhook  # also clear any webhook (polling mode)
```

What it sets through the Bot API:

| Method | Value |
| --- | --- |
| `setMyCommands` | 11 public commands in English (default) and Hindi (`language_code=hi`) |
| `setMyDescription` | Long description in English and Hindi |
| `setMyShortDescription` | Short description in English and Hindi |
| `setChatMenuButton` | Default menu button showing the command list |
| `deleteWebhook` | Optional, with `--delete-webhook` |

The script prints the bot username from `getMe` and never prints the token. It
does not include admin commands (`/stats`, `/broadcast`, `/maintenance`) in the
public menu — admins can still type them.

## 2. Manual setup in @BotFather

Open [@BotFather](https://t.me/BotFather), send `/mybots`, choose your bot, then
use the menu items below (or the matching slash commands).

### 2.1 Name and about

| Field | Value |
| --- | --- |
| Name | `Metadata remover` |
| Username | `Matadata_bot` |
| About (short description, max 120 chars) | see English / Hindi blocks below |
| Description (max 512 chars) | see English / Hindi blocks below |
| Bot picture | 512×512 PNG, CLEANROOM mark on a dark background, no Telegram logo |

**Short description (English)**

```
Strip EXIF, GPS and hidden metadata from photos — in memory, zero retention.
```

**Short description (Hindi)**

```
फ़ोटो से EXIF, GPS और छिपा मेटाडेटा हटाएँ — मेमोरी में, ज़ीरो रिटेंशन।
```

**Description (English)**

```
CLEANROOM removes EXIF, GPS, camera serials, timestamps, XMP, IPTC, ICC and hidden container blocks from images.

Send a photo or file: inspect it first or clean it and get a verified before/after report. Batch albums (2-10 images) or a ZIP of up to 30 images.

Files are processed in memory and never stored. English and Hindi. Not affiliated with Telegram.
```

**Description (Hindi)**

```
CLEANROOM इमेज से EXIF, GPS, कैमरा सीरियल, टाइमस्टैम्प, XMP, IPTC, ICC और छिपे कंटेनर ब्लॉक हटाता है।

फ़ोटो या फ़ाइल भेजें: पहले जाँचें या साफ़ करें और वेरिफाइड बिफ़ोर/आफ़्टर रिपोर्ट पाएँ। एल्बम (2-10 इमेज) या 30 इमेज तक की ZIP बैच करें।

फ़ाइलें मेमोरी में प्रोसेस होती हैं और कभी सेव नहीं होतीं। अंग्रेज़ी और हिंदी। Telegram से संबद्ध नहीं।
```

### 2.2 Commands (`/setcommands`)

Paste this English list when BotFather asks for commands:

```
start - Open the main menu
help - How it works, modes and limits
inspect - Analyse the next image or a replied file
clean - Clean the next image or a replied file
batch - Process an album or ZIP of images
settings - Mode, format, quality and report card
language - Switch between English and Hindi
privacy - How your files are handled — zero retention
terms - Terms of service and acceptable use
forget - Delete your stored settings and counters
about - Version, stack and capabilities
```

BotFather's `/setcommands` sets the default (English) list. The API script also
publishes the Hindi list with `language_code=hi`; paste the block below only if
you are configuring commands manually through the Bot API:

```
start - मुख्य मेनू खोलें
help - यह कैसे काम करता है, मोड और सीमाएँ
inspect - अगली इमेज या रिप्लाई की फ़ाइल जाँचें
clean - अगली इमेज या रिप्लाई की फ़ाइल साफ़ करें
batch - एल्बम या ZIP से कई इमेज प्रोसेस करें
settings - मोड, फ़ॉर्मैट, क्वालिटी और रिपोर्ट कार्ड
language - अंग्रेज़ी और हिंदी के बीच बदलें
privacy - आपकी फ़ाइलें कैसे संभाली जाती हैं — ज़ीरो रिटेंशन
terms - सेवा की शर्तें और स्वीकार्य उपयोग
forget - आपकी सेव की गई सेटिंग्स और काउंटर हटाएँ
about - वर्ज़न, स्टैक और क्षमताएँ
```

### 2.3 Privacy policy URL

Telegram's Bot Developer Terms require a privacy policy that is easy to find.
The bot answers `/privacy` and `/terms` in chat, and the full documents live in
`docs/`. For the platform profile:

1. Publish `docs/PRIVACY_POLICY.md` and `docs/TERMS_OF_SERVICE.md` at a public
   HTTPS URL (repository page, GitHub Pages or your site).
2. In @BotFather: `/mybots` → select the bot → **Bot Settings** → **Privacy
   Policy** → send the URL.
3. Also set `SUPPORT_CONTACT` in `.env` so `/about` shows a monitored contact.

### 2.4 Group and privacy settings

| Setting | Recommendation |
| --- | --- |
| Group privacy (`/setprivacy`) | Leave **Enabled** (the bot only needs commands addressed to it). The main workflow is private chat. |
| Allow groups (`/setjoingroups`) | **Disable** unless you want the bot added to groups. In groups, replies and reports become visible to all members. |
| Inline mode (`/setinline`) | Not used; leave disabled. |
| Payments | Not used; do not connect a payment provider. |
| Domain / login widget | Not used. |

### 2.5 Token handling

- Get the token from @BotFather and store it only in `.env` (`BOT_TOKEN=...`).
- If the token leaks, send `/revoke` to @BotFather, choose the bot, and replace
  `BOT_TOKEN`; then restart the bot.
- Never commit `.env`; it is already listed in `.gitignore` and `.dockerignore`.

## 3. Verify the profile

```bash
curl -s "https://api.telegram.org/bot${BOT_TOKEN}/getMyCommands" | python3 -m json.tool
curl -s "https://api.telegram.org/bot${BOT_TOKEN}/getMyDescription" | python3 -m json.tool
curl -s "https://api.telegram.org/bot${BOT_TOKEN}/getMyShortDescription" | python3 -m json.tool
```

Then open the bot in Telegram, send `/start`, and confirm the menu button opens
the command list and `/terms`, `/privacy`, `/about` show the expected texts in
both languages (`/language` switches).

## 4. Launch checklist

- [ ] `python scripts/configure_bot.py` succeeded
- [ ] Privacy policy URL saved in BotFather
- [ ] `SUPPORT_CONTACT` set and visible in `/about`
- [ ] Bot picture uploaded (no Telegram branding)
- [ ] Group joining disabled (or intentionally enabled)
- [ ] `ADMIN_IDS` configured
- [ ] `/start`, `/help`, `/privacy`, `/terms`, `/about` checked in English and Hindi
- [ ] A real photo sent as a file is cleaned, verified and returned
- [ ] `/forget` erases the account record
