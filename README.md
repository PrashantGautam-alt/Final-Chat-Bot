# Bengali voice chatbot

A voice chatbot that has a natural, friendly conversation in Bengali with a person for about five minutes, so that
(with their consent) we collect natural Bengali speech. It records the person's voice and the full conversation.

- Runs in a browser on a laptop or a phone. Hands-free: the person just talks, and can interrupt the bot.
- Uses Google Gemini through the internet: a live voice model talks, and small text models check safety,
  follow the topic and make subtitles. **No model runs on your machine.**
- Conversations in Bengali or Hindi. Two modes: **Generic** (a free chat) and **Custom** (fixed questions, which an admin can change).

Built by Prashant Gautam and Vaibhav Negi (IE624, IIT Bombay, with TCA2I), Nov–Dec 2026.

---

## Start here (for the team)

**To put it on a website, follow [SETUP.md](SETUP.md)**: every step, for beginners. The steps below are for a laptop.

**Nothing new in this version is on the live site yet.** Please try it on a laptop first.

1. Get the code (§0), set it up and add your Gemini key (§1 and §2).
2. Create your admin username and password: [Set the admin username and password](#set-the-admin-username-and-password).
3. Start the app with all new features on:

   ```bash
   CHATBOT_FIXED_QUESTIONS=1 CHATBOT_ADMIN_QUESTIONS=1 CHATBOT_VOICE_SWITCH=1 CHATBOT_LOCATION_REQUIRED=1 \
   .venv/bin/python -m interview.web
   ```

4. Open http://127.0.0.1:7861 in Chrome. For a phone, put `HTTPS=1` in front of the command (§3).

**Please test**

- [ ] Generic mode and Custom mode, in Bengali and in Hindi
- [ ] Male and Female voice
- [ ] Location: allow it, deny it, then allow it again in the browser's settings
- [ ] Admin: log in, upload questions, "Make active", do an interview with them, then "Use default questions"
- [ ] End, Continue, and the ZIP download
- [ ] A real Android phone (Chrome) and a real iPhone (Safari)

**Not tested yet:** real phones, Safari, real voices in custom mode, the lab's server, many people at once, interviews over 15 minutes.

**Before it goes on the live site**

- Every new feature is **off** until its setting is switched on ("Optional features" in §5).
- Keep `CHATBOT_LOCATION_ZIP` **off** on the live site until downloads need a login.
- Never delete `.env` or `interview/out/`, and never run `git clean -x` there: keys, recordings and the admin account would be lost.

More detail: `docs/Chatbot_Engineering_Guide.tex` (the guide), `CHATBOT_CHANGES.md` (every change).

## 0. Get the code

```bash
git clone https://github.com/PrashantGautam-alt/Final-Chat-Bot.git
cd Final-Chat-Bot
```

This repository starts with the version of 24 December 2026. The older versions and the tags named in the guide are kept in a private
repository.

## 1. What you need

| Need | Notes |
|---|---|
| Python 3.12 | Other 3.11+ versions probably work (not tested) |
| `ffmpeg` | Used to build the recordings. Check: `ffmpeg -version` |
| A Gemini API key | Free key: https://aistudio.google.com/apikey (needs a Google account) |
| Internet | Every turn calls Google's servers |
| Chrome (laptop or Android) | Safari on iPhone is not tested yet |

## 2. Set up (once)

From this folder (the one with this README):

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r interview/requirements.txt     # 4 packages: google-genai, fastapi, uvicorn, websockets
cp .env.example .env
```

Open `.env` and put your key in it:

```
GEMINI_API_KEY=your-key-here
```

**Never commit `.env`, never share the key in chat or email.** Each person should use their own key (see §6).

## 3. Run it

### On the laptop only

```bash
.venv/bin/python -m interview.web
```

Open http://127.0.0.1:7861 in Chrome → **Start conversation** → allow the microphone → talk.
At the end, the panel (top-right) → **Summary** plays and downloads the recordings.

### On a phone (same Wi-Fi as the laptop)

Phones allow the microphone only on `https` pages, so start it with:

```bash
HTTPS=1 .venv/bin/python -m interview.web
```

It prints an address like `https://192.168.x.y:7861`. Open it on the phone.
The first time, the phone warns "connection is not private" (we made the certificate ourselves):
Android → **Advanced → Proceed**. If the page does not load, the Wi-Fi blocks devices from seeing each other:
connect the laptop to the phone's hotspot and start again.

While `HTTPS=1` runs, anyone on the same Wi-Fi who knows the address can open the page. Press **Ctrl+C** when done.

### Options

| Want | Do |
|---|---|
| Push-to-talk instead of hands-free | add `?mode=ptt` to the address |
| Another port | `PORT=7862 .venv/bin/python -m interview.web` |

**Use wired earphones in a fairly quiet place.** On a loud speaker the bot can hear itself; in a crowd, other
voices count as speech (not tested yet).

## 4. What a conversation looks like

1. Intro (spoken): about five minutes, simple questions, no right or wrong answers, the conversation is recorded.
2. The bot asks what the person wants to talk about and follows them; it suggests easy everyday topics if needed.
3. From 3 minutes: if the person says very little, the bot gently invites longer answers.
4. At about 5 minutes: the bot says the conversation is complete and asks whether to continue or if they have
   questions. Continue → it goes on until the person says goodbye; hard stop at 20 minutes.
5. Safety: a danger sentence → emergency line; "I don't want to talk about this" → change of topic; goodbye → warm
   goodbye and end.

## 5. Where things are saved

All under `interview/out/` (never in git, it contains people's voices):

| What | Where |
|---|---|
| Person's voice only (16 kHz) | `out/sessions/<id>/person_16k.wav` |
| Whole conversation, person + bot (24 kHz) | `out/sessions/<id>/conversation_24k.wav` |
| Details of every turn (what was heard, said, timing, checks) | `out/<date>_handsfree.jsonl` |

Treat these files as personal data: don't upload or share them without consent and the lab's data rules.

### Optional features (off unless you switch them on)

| Setting | What it does | Where it saves |
|---|---|---|
| `CHATBOT_LOCATION=1` | Asks for the location; with a "yes" saves it with the recording, with a "no" saves only "denied" | `location.json` in the recording's folder |
| `CHATBOT_LOCATION_REQUIRED=1` | Nobody can start or continue a recording, in any mode, until the browser's location permission is allowed. Switches `CHATBOT_LOCATION` on by itself. If location is allowed but GPS fails, the recording goes on and the reason is saved | As `CHATBOT_LOCATION` |
| `CHATBOT_LOCATION_ZIP=1` (with `CHATBOT_LOCATION=1`) | Every ZIP and the "saved" screen show where the recording was made: city, state, coordinates, accuracy, time and a map link. Custom mode gets a ZIP button | `location.txt` is made when the ZIP is downloaded |
| `CHATBOT_CUSTOM=1` | Generic / Custom switch: the person enters their own questions and is interviewed on them (English or Hindi) | `out/sessions_custom/<id>/`: `custom.json`, `person_16k.wav`, `location.json` |
| `CHATBOT_QUESTIONS_FILE=1` | Custom mode: the questions come from an uploaded `.txt` file (one per line) instead of the question box | The file is not kept; the questions go into `custom.json` |
| `CHATBOT_CUSTOM_LIVE=1` (with `CHATBOT_CUSTOM=1` and `CHATBOT_QUESTIONS_FILE=1`) | New custom mode: the interview runs on the generic screen as a live conversation, in Bengali or Hindi. Each interview uses one Gemini Live conversation, like generic mode | The generic folders `sessions/` and `sessions_hindi/`, plus `questions.json` and `questions_and_answers.txt` |
| `CHATBOT_FIXED_QUESTIONS=1` | **Custom mode, current version:** a friendly chat about a trip with fixed questions, in Bengali or Hindi. Needs no other custom flag, and replaces the other versions while it is on. Questions and how many are asked: `interview/fixed_questions.json`; after a change run `python -m interview.fixed_questions` | The generic folders, plus `questions.json` and `questions_and_answers.txt` |
| `CHATBOT_ADMIN_QUESTIONS=1` (with `CHATBOT_FIXED_QUESTIONS=1`) | An admin can upload other questions for custom mode, for all users: see "Admin" below | `out/admin/` |
| `CHATBOT_VOICE_SWITCH=1` | Male / Female switch for the bot's voice in both modes. Every page load starts on Female. Custom mode then speaks with Gemini Live: at most 1 interview at a time (`CHATBOT_CUSTOM_VOICE_AT_ONCE`) and 10 connections a day (`CHATBOT_CUSTOM_VOICE_PER_DAY`); 0 = no limit | `bot_voice` in `session.json` / `custom.json` |
| `CHATBOT_CUSTOM_SKIP=0` | Removes the Skip button in custom mode | |

> **Before you share or copy a recording folder to anybody, delete `location.json` from the copy.** It holds the exact
> place where the person was. Copying the folder by hand takes it along. The page's downloads and ZIP never have it, unless
> `CHATBOT_LOCATION_ZIP=1` is on: then every ZIP has the location in `location.txt`.
> `custom.json`, `questions.json` and `questions_and_answers.txt` hold the person's answers in words: check them too.

> **Do not turn on CHATBOT_LOCATION_ZIP on the live site until login is working.** With it, anyone who has a recording's ID
> can download its ZIP with the location and, in custom mode, the person's answers.

Browsers give the location only on `https://` addresses and on `localhost`. Use a phone with GPS: a laptop can be far off.

### Admin: change the custom mode questions

> **This login protects ONLY the change of the questions. It does NOT protect recordings, downloads or locations:** anyone who has
> a recording's ID can still download it.

#### Set the admin username and password

There is **no default username or password**. Until you create the account, nobody can log in.

1. Open a terminal on the computer where the app runs, and go to the app's folder (the one with this README).
2. Run:

   ```bash
   .venv/bin/python -m interview.admin_account
   ```

3. `Username:` type a name (3 to 50 characters) and press Enter.
4. `Password:` type at least 12 characters, not something easy to guess, and press Enter. **Nothing shows while you type; that is normal.**
5. `The same password again:` type it once more. You see "Done."
6. Log in on the chatbot page: top-right button → **Custom questions**. The app must run with `CHATBOT_FIXED_QUESTIONS=1` and
   `CHATBOT_ADMIN_QUESTIONS=1`.

| Question | Answer |
|---|---|
| Forgot the password, or want to change it? | Run the same command again and type `yes`. The old password stops working and everybody is logged out. No restart needed |
| Where is it stored? | In `interview/out/admin/account.json`, only as a salted hash. Nobody can read the password from it, and git ignores the file |
| Does a laptop account work on the live server? | No. Each computer has its own account |
| Can several people log in? | Yes, with the same account, at the same time |

Never write the password in the code, in git, in `.env` or in a chat. Keep it in a password manager.

**On the live server**

1. Log in to the server **as the user that runs the app** and go to the folder of the live site (`WorkingDirectory` in the web service file).
2. Create the account with the same command.
3. Add these lines to the web service file, next to the other `Environment=` lines:

   ```
   Environment=CHATBOT_FIXED_QUESTIONS=1
   Environment=CHATBOT_ADMIN_QUESTIONS=1
   ```

4. When nobody is talking: `systemctl --user daemon-reload`, then restart the web service.

#### Use it

Top-right button, "Custom questions", log in, "Upload questions (.txt)": one question on each line, at most 20. Check all
versions, then "Make active". Every new custom interview of every user asks these questions, all of them, in a random order, until the
admin changes them. Interviews that have already started keep their questions. "Use default questions" brings back the built-in ones.

#### Updates and backups

Everything is in `interview/out/admin/`, which git ignores: `account.json` (only a salted hash of the password), `active.json`
(the active questions), `backups/` (the last 30 replaced sets) and `admin_log.jsonl` (times of logins and changes). An update with
`git pull` does not touch them. They are lost only if somebody deletes `interview/out/` or runs `git clean -x`, which would delete all
recordings too. To bring back an earlier set: copy its file from `backups/` over `active.json`; no restart is needed.

**Place data.** City and state are looked up on our own server; the coordinates are not sent to another company. Credits:
towns from [GeoNames](https://www.geonames.org) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)); state borders by the
[DataMeet India community](https://projects.datameet.org/maps/states/) through [geoBoundaries](https://www.geoboundaries.org)
([CC BY 2.5 IN](https://creativecommons.org/licenses/by/2.5/in/)). We changed both: see `interview/places/CREDITS.md`.

## 6. Several people at the same time

Several people can talk at the same time on one server, each in their own conversation. The limit is 4 for each Gemini key
(`CHATBOT_MAX_PER_KEY`); the next person sees "All lines are busy". Push-to-talk (`?mode=ptt`) is still for one person at a time.

For more people, add keys to `.env` as `GEMINI_API_KEY_2=...`, `GEMINI_API_KEY_3=...`. Google counts limits per **project**, so each key
must come from a different Google project. The free plan's limits are low; when one is reached, a start or a reply can fail or be slow.

## 7. Tests

From this folder:

```bash
.venv/bin/python -m interview.test_edge_cases                 # conversation suite, text mode (uses your key)
.venv/bin/python -m interview.hedge_test                      # backup-model logic, fake models (no key needed)
PORT=7863 .venv/bin/python -m interview.web &                 # a second server for the voice test
.venv/bin/python -m interview.handsfree_test --port 7863      # hands-free test (computer voices: needs a Mac)
```

Location and custom mode, and that the normal mode still works exactly as before (no key, no quota needed):
`./run_tests.sh` (server, ~10 s) and `node interview/ui_test.mjs .venv/bin/python` (the page in Chrome, ~20 s).

## 8. Known problems

- Can jump to a new topic while the person is still on theirs, and sometimes does not answer the person's own
  questions (our topic rules and prompt; fixes proposed).
- After very short words ("okay") a reply can wait 6–7 s (safety check runs twice).
- English subtitles may spell a name differently each time (the bot itself says it consistently).
- Not tested yet: real Bengali speakers, background noise, earphones, iPhone, campus Wi-Fi, several users at once.

## 9. Where to change things

| File | What |
|---|---|
| `interview/prompts.py` | Everything the models are told: intro, topics, rules (wording is a placeholder, no native-speaker review yet) |
| `interview/session.py` | Timing (5-minute question, 20-minute stop), model names and backup models |
| `interview/handsfree.py` | Hands-free turn-taking, interruptions, safety checks |
| `interview/web.py` / `interview/web/index.html` | The web server / the page |
