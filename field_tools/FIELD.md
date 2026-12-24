# Field set-up on the lab server (4 Dec 2026)

Public link (phones and laptops, https, no certificate warning): see `field_tools/logs/tunnel-status.txt`
(`current_url`). It stays the same unless the tunnel has to be repaired; then the line shows the NEW link.

| What | Command |
|---|---|
| Is it up? how many talking now? | `cat field_tools/logs/tunnel-status.txt` ; `curl -s 127.0.0.1:7870/api/load` |
| Stop everything | `systemctl --user stop chatbot-store-tunnel-watchdog chatbot-store-tunnel chatbot-store-web` |
| Start again | `systemctl --user start chatbot-store-web chatbot-store-tunnel chatbot-store-tunnel-watchdog` |
| Restart the app after a code/.env change | `systemctl --user restart chatbot-store-web` (ends conversations in progress) |
| Logs | `field_tools/logs/{web.log,tunnel.log,watchdog.log}` |
| Load test (fictional voices) | `field_tools/.venv/bin/python field_tools/load_test.py --url wss://<link-host> --users 3` |

- Services: `~/.config/systemd/user/chatbot-store-{web,tunnel,tunnel-watchdog}.service` (copies in `field_tools/ops/`);
  they start on boot and keep running without anyone logged in.
- App on 127.0.0.1:7870 (7861/7862 belong to other services on this server).
- Several people at once: hands-free page only (the default). Push-to-talk (`?mode=ptt`) is still one-at-a-time.
- People at once: 4 per API key (`CHATBOT_MAX_PER_KEY` in the web service). More keys: `GEMINI_API_KEY_2=...`,
  `GEMINI_API_KEY_3=...` in `.env`, each from a DIFFERENT Google Cloud project (limits are per project). Picked up
  at the next Start, no restart. A key that cannot connect is skipped.
- Recordings: `interview/out/sessions/<id>/` (person_16k.wav, conversation_24k.wav, session.json), ~4 MB per minute.

## Phone test (several phones at once, real page)
`field_tools/phone_test/run.sh 2` → 2 emulated Android phones (Pixel 7, Galaxy S9+) open the CURRENT public link,
tap Start, talk hands-free with a fake microphone (fictional Bengali), say goodbye. Prints one line per phone and a
SUMMARY (ok / busy / recordings saved); screenshots + result.json in `phone_test/results/<time>/`.
`run.sh 4` = up to the cap; `run.sh 5` = the 5th phone must get "All lines are busy". Uses real Gemini calls.
7 Dec: 1 phone (local) and 2 phones (public link) → all OK, recordings saved, no page errors.

## Why the link can change
The app, tunnel and watchdog run on this server as services (no laptop, VS Code or Claude needed; they come back
after a reboot). But a free Cloudflare *quick* tunnel can be dropped by Cloudflare at any time, even with traffic
every 90 s (happened 6 Dec 07:13 UTC). The watchdog then makes a new tunnel within ~3 min, with a NEW address →
always read `current_url` in `logs/tunnel-status.txt`. A link that never changes needs a one-time account
(Cloudflare named tunnel + domain, or a similar service).

## 7 Dec field update
- Start page: choose **বাংলা** or **हिन्दी**, then Start. Hindi conversations: the bot speaks only Hindi; recordings go to
  `interview/out/sessions_hindi/` (Bengali stays in `interview/out/sessions/`).
- **End & save** (red button, always visible while talking): ends at once and saves. The page then shows
  "✓ Saved on the server: N min N s of your voice". If the connection drops, the page asks the server and shows the same.
- **✓ Done** button (green, next to End & save): the person has finished an answer, the bot replies now. While the bot
  is talking the same button is **✋ Interrupt**: the bot stops and the person can talk.
- After every answer the phone shows a green pop-up "✓ আপনার কথা সার্ভারে সেভ হয়েছে / आपकी आवाज़ सर्वर पर सेव हो गई ·
  M:SS so far": that answer is already in `person_16k.wav` on the server's disk (rewritten after each answer).
- Phones keep old copies of the page in open tabs. The page now reloads itself when it is out of date, and an old
  copy that presses Start is told "This page is an old copy. Please RELOAD it". When you change index.html, change
  `PAGE_BUILD` at the top of its script too.
- The big mic button = **Reply now** (if the bot does not answer, e.g. in a noisy place). It no longer mutes.
  The server also asks the bot to reply by itself after 60 s of one long message (`CHATBOT_LONG_TURN_S`).
- Red banner "Microphone stopped…" = the phone paused the mic (screen lock / call / app switch): tap it.
- Only the person's voice is saved (`person_16k.wav` + `session.json`); the mixed file is off (`CHATBOT_SAVE_CONVERSATION=0`).
- The bot waits 2.0 s of silence before answering (was 1.6 s: it cut people off while they thought).
- A goodbye that is not explicit ("হয়ে গেছে", "हो गया") makes the bot ASK whether to finish; it no longer ends by itself.
- Pressing End while the bot is still answering now keeps the person's last words too (they were lost before).
- Short answers ("জানি না", "নরমাল") no longer get "sorry, please say it again" when Google's checker is slow.
- Field-problem tests: `field_tools/.venv/bin/python field_tools/scenario_test.py --url ws://127.0.0.1:7870` (fictional).

## Adding another Gemini API key (more people at once)
Each key allows 4 people at once (free tier). Limits count per Google **project**, so the new key must come from a
DIFFERENT project (easiest: a different Google account).
1. On the other Google account open https://aistudio.google.com/apikey → **Create API key** → "Create API key in new
   project" → copy it.
2. On this server open `~/Navneet/chatbot_store/.env` and add a new line under the first key:
   `GEMINI_API_KEY_2=<the new key>`   (a third one would be `GEMINI_API_KEY_3=...`). Save.
3. Nothing to restart: the next Start uses it. Check: `curl -s 127.0.0.1:7870/api/load` → `"keys":2,"max":8`.

## 7 Dec evening: human-like test + fixes (live)
- Old recordings (before 7 Dec ~18:20 UTC) are in `interview/out/old_recordings_until_2026-12-07/` (README inside).
  New recordings go to `interview/out/sessions` and `interview/out/sessions_hindi` as before. Test recordings were
  deleted (list: `field_tools/results/deleted_test_recordings_20261207.txt`).
- Human-like test (real page, virtual microphone that answers like a person):
  `field_tools/human_test/make_clips.py` then `cd field_tools/human_test && LD_LIBRARY_PATH=../phone_test/alsa-stub
  node human.mjs <url> <server interview/out> [names]`. Run it against a COPY of the app on another port, not :7870.
  Real signal loss: `blackhole_proxy.py 7872 127.0.0.1:<port> <flagfile>` + `BLACKHOLE_FLAG=<flagfile>`.
- Fixes: page shows "Listening" as soon as the bot stops (after the greeting it kept showing "Speaking" + Interrupt);
  lost signal -> "Connection lost" within ~15 s (heartbeat) and then "✓ Saved" when back; goodbyes written in the
  other script end properly; captions spread over all API keys.

## 10-11 Dec: field feedback round 3 (LIVE, page build 2026-12-11-name)
- **5 minutes = the person's own voice** (`CHATBOT_TARGET_PERSON_S`, default 300), not the clock. The "continue or
  stop?" question only comes in a normal reply after the person finished an answer; nobody is cut off. Safety cap on
  the clock: 20 min (`CHATBOT_HARD_CAP_S`). Voice pop-up shows "M:SS of 5:00".
- **🔀 Change topic** button (bn/hi labels): random topic from `RANDOM_TOPICS` in prompts.py (sports, entertainment,
  everyday news, daily life; never repeated in a conversation), noted in session.json `summary.topic_changes`.
- **Open questions** (prompt v9): every reply ends with ONE open question; no statement-only replies, no yes/no,
  either/or or "which one". `reply_shape()` in handsfree.py checks each reply and corrects the next one
  (`summary.reply_shapes`). Test: `reply_quality_test.py` + `judge_replies.py` (baseline 11/25 open -> 28/31).
- **No-reply guards**: Gemini sometimes never ended the person's turn (Hindi, 9 Dec): reply forced 5 s after their
  voice stops (`CHATBOT_QUIET_REPLY_S`); flag but no audio for 8 s -> asked once more (`CHATBOT_STALL_S`).
- **Download with a name or skip** at the end of the summary sheet: `POST /api/session/{sid}/name` adds
  `<name>.wav` (hard link of person_16k.wav) + session.json `recording_name` + `interview/out/recording_names.csv`;
  the phone downloads `<name>.wav`; Skip downloads `person_<id>.wav`. Missing conversation file link hidden.
- Save timing: server writes the final file 0.5-0.7 s after End (48 field ends); phone shows "✓ Saved" ~0.9-1.1 s
  after End & save (public link test). Each answer is already on disk while talking.
- Tests: `phone_test/name.mjs` (name + skip), `phones.mjs` (now taps Change topic), reply_quality_test.py.

## 14 Dec: field feedback round 4 (page build 2026-12-14-pause)
- **⏸ Pause / ▶ Continue** button (bn/hi labels). Pause: the page stops the bot and sends no microphone audio; the
  server saves any unanswered speech as its own answer and writes person_16k.wav at once (banner shows the saved
  total). Guards and the clock stop; paused time is not conversation time. Continue: the bot welcomes the person back
  and asks again about the current topic. `summary.pauses` = when, how long, voice saved.
- **Work first** (prompt v10): the greeting itself asks what work they do and how a normal working day goes (no more
  "what do you want to talk about?"); first topic = `work`.
- New random topics: `r_work` (work from a new side) and `r_kidsphones` (their opinion: children and mobile phones,
  good or bad).
- **Topic change fix**: words said just before Change topic used to get a late reply about the OLD subject after
  the new-topic line. Now they are saved as their own answer, Gemini's reply to them is dropped (also the rest of
  its audio: `_mute_old`), then the new-topic line is asked; the next 2 replies stay on the new topic
  (`_topic_lock`), and if the new-topic line was not heard the next reply announces it again.
- **Long talkers**: forced reply after `CHATBOT_LONG_TURN_S` = 240 s (was 60: people telling 3-4 min stories were
  cut off). An answer of 45 s or more: the reply is told to react to the whole answer.
- Watchdog: no tunnel restart while this machine itself is offline (the 14 Dec afternoon outage replaced the link
  4 times); every link with its start time in `logs/url-history.txt`.
- Tests: `pause_test.py` (pause_mid, pause_speaking, topic_stale, long_talk, work_first(_hi), kids_phones),
  `phone_test/pause.mjs` (2 phones, bn + hi).
- **Faster replies (14 Dec evening).** Field logs 10-14 Dec: 53 % of replies came without Gemini's safety flag and
  were held a median 5.6 s (p90 7.4 s) for the AI check, which cleared 466/466 (free-tier text models: 429 / 503,
  37 % of checks no answer). Now such a reply plays AT ONCE when our own word lists (precheck.py) find no danger /
  goodbye / refusal / distress / "no" words (`CHATBOT_QUICK_RELEASE`, default 1); the AI check still runs alongside
  (danger -> emergency line) and the full checker after the turn. A/B on the same conversations: felt wait median
  4.5 -> 1.5 s, p90 8.3 -> 2.3 s; safety scenario (danger, refusal, goodbye) passes.
- **✓ Done**: in the field 13 % of Done presses got no reply within 40 s. Now if no reply has started 2 s after Done
  (`CHATBOT_DONE_NUDGE_S`) and the person is not speaking, the bot is told in words to answer; the safety check
  starts at the press. Test (speed): Done -> first audio median 0.4 s (old 0.9 s), max 2.1 s (old 3.9 s); no double
  replies; no reply started while the person kept talking after Done.
- Quiet guard 5 -> 4 s; Change topic waits at most 2 s (was 4) for the old reply to be dropped; gemini-2.5-flash
  removed from the text fallbacks (404 for this key). End-of-speech silence stays 2.0 s (19 % talk-overs already).

## 15 Dec: no early endings, faster Done / Change topic (LIVE 2026-12-15, same page build)
- Early endings: Gemini flagged plain answers ("আর কিছু বলার নেই", "কথা শেষ") as goodbye, the bot asked
  "shall we finish?" and a "yes" ended it (field: 17.7 s, 64.6 s, 110 s of voice). Now, before 5 min of the
  person's voice, an unclear goodbye just moves to a new easy subject (DO_MOVE_ON); no "shall we finish?".
  A clear goodbye ("আজ এখানেই শেষ করি… বিদায়") still ends it at any time.
- Change topic: a stored lead-in line ("ঠিক আছে, চলুন অন্য একটা বিষয়ে কথা বলি।" / Hindi) plays at once
  (0.0 s), then the new-topic question (about 1-2 s). Lead-in audio: interview/out/audio_cache, made with
  field_tools/make_lead_audio.py (note: it leaves 2 empty logs in interview/out; delete them).
  Fixed a 14 Dec bug where the new-topic line itself was muted (people waited 10 s+).
- Done: the reply plays as soon as the person's words arrive and our own word check is clean (before, if the
  words came after the press, it waited ~5-9 s for the AI check). If Gemini says nothing 5 s after a Done
  press, it is asked again (was 8 s). The Done watch uses transcribed words, not mic loudness (room noise).
- Logs: `voice_after_press` {press, s} = seconds from a Done / Change-topic tap to the first bot voice.
- Tests (test copy): Done -> voice 0.1-1.4 s (was up to 9 s); Change topic voice 0.02-0.04 s, question
  0.8-2.0 s after; no early ending; danger / refusal / goodbye OK. Public link: 2 phones PASS, test
  recordings deleted.

## 17 Dec: Continue this recording, Change-topic voice, link drop (LIVE 2026-12-17 ~19:20 UTC, page build 2026-12-17-continue2)
- "▶ Continue this recording" appears when a conversation ends (bot ended it, End & save, error, or the phone lost
  its connection) - in the live view AND at the top of the summary panel. It reopens the SAME recording
  (same id/folder): earlier answers are reloaded, new answers are appended to the one person_16k.wav, turn numbers
  go on, the 5-minute count carries on (past 5 min: no more "continue or stop?"). No greeting: Gemini gets the
  conversation so far and says "চলুন, আবার কথা শুরু করি।" + a question on a new random topic (re-sent once if it
  stays silent 5 s). session.json: continued_times, earlier_parts. Only recordings saved in the last 6 h
  (CHATBOT_CONTINUE_MAX_AGE_S); a still-open one (dropped line) is closed + saved first.
  Tests: field_tools/continue_test.py (server), field_tools/phone_test/cont.mjs (real page, End & save + offline).
- count_bengali.py recounts a recording whose speech grew (continued); the newest row per id counts.
- Voice switch at Change topic: the stored Bengali lead-in clip was lower (F0 194 Hz) than the live voice (~242 Hz);
  replaced by the closest of 8 new takes (240 Hz). Old clip: results/voice_check_20261217/. Gemini's own voice
  also varies a little between replies (a named voice did not help: tested Kore / Aoede).
- Link drop 17 Dec 07:20Z: Cloudflare dropped the quick tunnel (530). Watchdog healed in ~1 min; it now waits up to
  90 s for the new address and records every change in logs/url-history.txt.
