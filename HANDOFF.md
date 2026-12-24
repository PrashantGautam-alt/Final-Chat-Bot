# Handoff: where the work stands

For the next work session. Updated after every finished step. No keys, names, recordings or locations in this file.

**Last update:** 24 Dec 2026, custom mode with fixed questions finished; waiting for the project owner's trial with a real voice.

## Exact next step

**Wait for the project owner's trial with a real voice and the professor's answer** (wording of the questions; 5, 10 or 20
questions). Then: fixes from the trial. Before 20 questions are used, test one interview longer than 15 minutes with a
reconnect: the limit is still 20 minutes. "Part 2" of custom live is no longer planned; its Continue is built here.

## Private repo (24 Dec, pushed with Prashant's OK)

- Remote `personal` = `final_chatbot` (private): this branch and all tags. Its `main` is still the earlier version without admin and required location.
- `origin` is Swapnali's repo: never push there. Push to `personal` only when Prashant asks.
- Known and accepted: old history has `interview/scenarios/precheck_cases.json` (added `df99557`, removed `6507b77`) with 20 real test
  transcripts. They were already in both repos. No keys, recordings, real locations or admin account were found.

## Team guide (24 Dec)

`docs/Chatbot_Engineering_Guide.tex` (compile with xelatex, twice). When a flag, default or file changes, change it there too.

## Location required (24 Dec, finished; the professor's decision, replaces "people can say no")

- Flag `CHATBOT_LOCATION_REQUIRED=1`; it switches `CHATBOT_LOCATION` on. Tag before it: `before-location-required`.
- `interview/web/location_required.js`: `LocationRule.ready(go)` is asked at the top of every start (generic, push-to-talk, fixed questions, older
  custom modes, Continue). `location.js` keeps the positions and gives it `LocationCore`. `location.refused()` = the server's check of what the page says.
- Only the PERMISSION is needed, not a position. Nothing here may ever stop a running recording.
- Blocked or not: the browser's permission state, plus "the answer came in under 0.4 s, so no question was shown". Safari and iPhone: after a
  "no" always the steps, because they do not ask twice on one page.
- Found on the way: after a page reload the old conversation saves for 1-2 s, and an immediate Continue was refused ("not found"). Older code
  in `ws_live`; fixed only when `CHATBOT_FIXED_QUESTIONS` or `CHATBOT_LOCATION_REQUIRED` is on. Without them it is as before.
- Limit: a page reload in the middle of an interview of the OLDEST custom mode goes on without asking again (backup mode, not in use).
- NOT tested: real phones, Safari, Chrome's quiet location icon.

## Admin questions (24 Dec, finished)

- Flag `CHATBOT_ADMIN_QUESTIONS=1`, only with `CHATBOT_FIXED_QUESTIONS=1`. Tag before it: `before-admin-questions`.
- `interview/admin.py` (account, sessions, waits, `api()` = the guard of every admin address), `interview/admin_questions.py` (sets, upload,
  neutral greeting and goodbye), `interview/admin_account.py` (the command), `interview/web/admin.js` (tab). Connection: `for_interview()` in `FixedLive`.
- Confirmed by the team: one account, one active set for all users, active until changed. Backups of the last 30 replaced sets.
- **Tests always use a temporary account** (`Sandbox` moves `admin.DIR`). Never create, read or change the real account in `interview/out/admin/`.
- The login protects only the questions, NOT recordings, downloads or locations.
- Known limits: sessions are in memory (a restart logs out); the server must run as ONE process (as now); under a long attack from the same
  address, a browser in which the admin has never logged in may have to try a few times (waits are at most 30 s).
- One real translation (3 questions, both languages) was good, 3 s. No real interview with uploaded questions yet.

## Shared copy: github.com/PrashantGautam-alt/final_chatbot (private, 24 Dec 2026)

For Swapnali to set up on the website. Its `main` = the local branch `custom-mode-fixed-questions`: the 17 Dec version plus only the
files the app needs (no new tests, HANDOFF or CHATBOT_CHANGES), and website setup steps in the README. After a change here: copy the
changed app files to that branch, run the tests, and push only when the project owner asks. `origin` (Swapnali's repo) stays untouched.

## Current custom mode: fixed questions (the professor's decision; replaces the upload, check screen and live translation)

- Flag `CHATBOT_FIXED_QUESTIONS=1`, alone; it hides the older custom modes. Tag before it: `before-fixed-questions`.
- `interview/fixed_questions.json`: the ONLY place for questions, easier versions, fixed lines and `how_many_to_ask` (5 for
  testing). After a change: `python -m interview.fixed_questions ~/Desktop/Custom_mode_for_professor` (check + the three files
  for the professor), then the tests. The file is read at each start; a mistake in it stops only custom mode.
- `interview/fixed_questions.py`: rules (`FixedQuestions`), prompt, `FixedLive` (subclass of `CustomLive`), Continue.
  `interview/web/fixed.js`: switch and start. The engine and the generic-screen additions are `custom_live.py` / `custom_live.js`.
- Rules: any real answer goes on (no follow-up for partial answers); easier version once; off-topic 3 times in all; stop early is
  confirmed once; no "end or continue?"; Female at every page load; the voice is kept by Continue.
- Real Gemini, computer voice (`field_tools/fixed_talk.py`), last run: 17 replies in 2 interviews, all next steps as expected, all
  19 written lines said word for word. Voice after 2.7 to 3.4 s. Once it spoke before its report (recovered, a few seconds more).
- Found on the way and fixed in the engine: Gemini sometimes reacts BEFORE its report (4 of 17 with the first prompt, 1 of 17
  after the rule was made clearer) and may then stay silent or stop in the middle of a line. Now: half a second for the report to
  follow by itself, the step again after 2 s of silence, and a cut line is said once more, also the goodbye.
- Fixed in generic mode (one line in `handsfree.py`): after a lost line "Continue" forgot the Male voice.

## What is built and committed

Branch `feature/location-and-custom-mode`, local only. Every feature is off by default.

| Commit | What |
|---|---|
| `f0c9613`, `2819427` and earlier | Location of a recording; custom mode as a spoken interview |
| `c33c345`, `164d8be` | Custom mode: questions from a `.txt` file |
| `250b0b4` | Male / Female voice in both modes |
| `5b9d803`, `9d6b406` | City and state lookup; location in the ZIP and on the "saved" screen; ZIP button in custom mode |

Tag `working-before-custom-live` = the state before the work below (239 server checks and 32 page tests passed).

## What is unfinished

Custom mode on the live conversation of generic mode ("custom live"): Part 1 is built, Part 2 is not (see above).

## Flags

| Flag | What it does |
|---|---|
| `CHATBOT_LOCATION=1` | Asks for the location and saves it with the recording |
| `CHATBOT_LOCATION_ZIP=1` | With the flag above: `location.txt` in the ZIP and on the "saved" screen. **Never on the live site before login works** |
| `CHATBOT_CUSTOM=1` | Generic / Custom switch |
| `CHATBOT_QUESTIONS_FILE=1` | Custom mode: questions from a `.txt` file |
| `CHATBOT_CUSTOM_SKIP=0` | Removes the Skip button of today's custom mode |
| `CHATBOT_VOICE_SWITCH=1` | Male / Female voice |
| `CHATBOT_CUSTOM_VOICE_AT_ONCE`, `CHATBOT_CUSTOM_VOICE_PER_DAY` | Limits of today's custom mode voice (1 and 10; 0 = no limit) |
| `CHATBOT_LOCATION_REQUIRED=1` | No recording without the location permission |
| `CHATBOT_ADMIN_QUESTIONS=1` | The admin's tab; needs `CHATBOT_FIXED_QUESTIONS=1` |
| `CHATBOT_FIXED_QUESTIONS=1` | **Current custom mode**: fixed questions about a trip. Works alone |
| `CHATBOT_CUSTOM_LIVE=1` | Backup version with the uploaded file; needs `CHATBOT_CUSTOM=1` and `CHATBOT_QUESTIONS_FILE=1`. Without it: today's custom mode, the backup |
| `CHATBOT_CUSTOM_SLOW_S`, `_RETRY_S`, `_OFFER_S`, `_MISS_S`, `_SILENT_S`, `_PAUSE_S` | Waiting times of the new custom mode (5, 12, 20, 6, 15, 25 s); the tests make them short |

## Decisions of the project owner

- Commit locally only. No push, no deploy, no pull request. `origin` is the lab's repository; its push address is disabled.
- Generic mode must not change. New things go into new files behind their own flag, off by default, with small connection
  points. If existing code looks wrong: say so, do not change it.
- Never weaken or delete a test to make it pass. Automatic tests use the fake Gemini. Spare the free quota.
- Location never goes to Gemini, to logs or to another company. Officials build the login, not us.
- Ask before installing anything on the server. Never change billing.
- Never edit the backup folders or the other copies of the project next to this folder.
- Keep `CHATBOT_CHANGES.md` (the team's document) current with every change.

## Plan: custom live (the earlier version, now the backup)

**Idea.** Custom mode runs on the live conversation of generic mode. A question manager on the server decides which question
is asked. Gemini only talks and reports.

**Screens.** The upload screen and "Are these questions right?" stay, with Bengali and Hindi as languages (question files may
be in English). "Start interview" opens the generic screen (Interrupt, Pause, End & save, keyboard, captions, session panel,
location) plus "Custom mode - Question 2 of 7". "Change topic" becomes "Next question"; that question is saved as "skipped".

**Greeting (A).** Its own greeting in both languages and both voices: the conversation is recorded, and how many questions
there are. No "five minutes", not generic mode's first question. No other generic line or clip may play by mistake.

**Translation (B).** The questions are translated once, before the interview. The check screen shows the original and the
translation. That approved text is used every time, and both are saved. If translation fails: a Retry button.

**One question at a time.** Gemini is given only the current question, never the list. It reports, waits for the server, and
the server's answer holds the next question.

| Report | What the server does |
|---|---|
| answered | Next question |
| partly answered | Asks only for the missing part; keeps what was said |
| not an answer | Short reply, the same question again |
| does not know | Once more in easier words, then on |
| refuses | Accepts it, goes on |

- At most 3 tries for a question, then on. Saved as: answered, partly answered, did not know, refused, skipped, no clear answer.
- (C) Silence, noise, "please repeat" and questions from the person do not count as tries. After a long silence: ask gently
  once, then pause and save.
- (E) No second background check. Doubtful answers are marked "please check" in `questions_and_answers.txt`.
- (F) Asked for another language: go on politely in the selected one; it can be changed by starting a new interview.

**Ending.** After the last question: "end or continue?". End = goodbye and save. Continue = free conversation as in generic
mode. (G) Unclear or silent: ask once more, then goodbye and save. "End & save" always works at once. An early goodbye: say
how many questions are left, then the same question. Generic mode's 5-minute question is off.

**Saving.** The files of generic mode plus `questions_and_answers.txt`. Progress is saved after every answer. "Continue this
recording" returns to the right question.

**(H) Length.** Test one conversation longer than 15 minutes, with a reconnect, before raising the limit from 20 to 40 minutes.

**(I)** Keyboard button, captions, location, ZIP and Male / Female must work as in generic mode.

**Edge cases to test.** Silence, noise, one-word and very long answers; a question from the person; "repeat please"; one reply
that answers two questions; a corrected earlier answer; another language; interruption while a question is asked; Pause, Next
question and End at any moment and twice; lost internet; page reload; Gemini silent or without its report; 1 and 20 questions,
very long questions, a file that tries to give orders; last or all questions skipped; danger words.

**Order.** 1 Save the context (done). 2 Small real test (done), STOP for the OK. 3 Question manager with tests. 4 Connection to
the live conversation. 5 Screen. 6 All old and new tests, one short real conversation in each language. 7 Local commits, STOP.

## Results of step 2 (real Gemini Live, 24 Dec 2026)

Tool: `field_tools/custom_live_probe.py` (one free Live connection for each conversation; the "person" is a computer voice).
10 short conversations, Hindi and Bengali, 32 replies of the person: full, partial, "I don't know", "please repeat", a
steady background noise, and a missing report.

- Gemini's report was right 32 of 32 times. It never said the next question before the server gave it.
- It waits: with our answer held back for 1 s, no sound came before it.
- In the 26 replies where Gemini was told to report, the report was never missing. Forced to be missing, 4 replies came without
  a report: the server dropped the sound, asked for the report and got it 4 of 4 times, about 0.6 s later than normal.
- End of speech to the bot's voice: median 2.8 s, usually 2.4 to 3.1 s (1.6 s of it is generic mode's wait for silence). One
  reply took 9.3 s, cause unknown.
- To solve in the build: (1) "easier words" does not work by instruction: 5 of 6 times Gemini said the same question again.
  (2) The brackets around our text appeared in the bot's words 4 times: use another mark and clean the captions. (3) Small
  slips in the fixed text: once the hello was missing, once an English word was mixed in. (4) Once the bot spoke without any
  text for the captions: show our own text then.
- Not tested: a real person's voice, people talking in the background, a long conversation.

## Decided after step 2

Results approved. (1) An easier version of each question is prepared with the translation and shown on the check screen: same
meaning, no suggested answer; used when the person does not know or does not understand. (2) No marks or internal text in
captions, transcripts or files; a bot line without text shows the approved question, or the text is taken from the audio.
(3) Missing report: ask for it; if that fails, keep voice and words, mark "please check", go on. (4) Slow reply: log the times
of the steps, "One moment..." after 5 s, ask again after 12 s, then offer Retry or Next question; nothing is played twice or
skipped. (5) The person's exact words are saved, never a summary.

## Part 1: what was built

- `interview/question_manager.py`: the rules (no Gemini in it). `interview/custom_live.py`: `CustomLive`, a subclass of generic
  mode's `HandsFree`, plus `/api/custom/prepare` (translation). `interview/web/custom_live.js`: check screen and additions to
  the generic screen. Small connection points in `web.py`, `custom.js`, `index.html`. `handsfree.py` is not changed.
- In the free conversation after "continue", generic mode's own code runs (topics, background check).
- Tests: `interview/test_custom_live.py` (42) and seven page tests `live_*`. All 281 server checks and all 39 page tests passed.
- Real Gemini Live, computer voice, one interview in each language (`field_tools/custom_live_talk.py`): 11 of 11 replies were
  judged as expected, Next question worked while the bot was speaking (2 of 2), every fixed question was spoken word for word,
  no missing report.
- **The delay.** From the end of speech to the bot's voice: usually 2.6 to 3.1 s. In these 11 replies two were slower: 4.2 s
  and 8.0 s. In the 8.0 s case Gemini noticed the end of speech only after 5.4 s; our server's own step took 0.01 s. So the long
  delays come from Gemini, mostly from noticing late that the person has stopped. Seen in the log as `step_times`.

## Run it (on the laptop)

`PY` is any Python with `interview/requirements.txt` installed. The key is read from `.env` in this folder (never committed).

```
CHATBOT_LOCATION=1 CHATBOT_LOCATION_ZIP=1 CHATBOT_VOICE_SWITCH=1 CHATBOT_FIXED_QUESTIONS=1 PORT=7872 "$PY" -m interview.web
```

Then open http://127.0.0.1:7872. After a change in the Python code, stop it and start it again.

## Test it

```
./run_tests.sh "$PY"                             # all server tests, fake Gemini, about 40 s
node interview/ui_test.mjs "$PY" /tmp/pictures   # all page tests in Chrome, with pictures
ONLY='^zip' PORT0=8100 node interview/ui_test.mjs "$PY" /tmp/pictures   # only some of them, on other ports
```

Run `node --check` on a changed script of the page first: one typing mistake makes nearly every page test fail.

## Known problems

- Generic mode often gets replies from Gemini **without** its safety report (53 % in the field in December). Custom live needs
  the report before the next question: step 2 shows that asking again works, but with computer voices only.
- Gemini Live sometimes cuts a line or sends no sound. The number of free Live conversations per day is not known.
- Anyone with a recording's ID can download its ZIP: there is no login yet.
- Page tests: run at most two groups at the same time. With three, a few fail for timing reasons ("no voice", and once an error in
  the old custom mode: `voice_custom_trouble`, `custom.js`, `ear` is null in the microphone timer. It also happens in the commit
  before the fixed questions; harmless, not changed because that mode is the backup).
- The page test `custom_spoken` failed once when the computer was very busy (timing); it passed in every run since.
- Not tested: real phones outdoors, Safari, the lab's server, many people at once.
- A laptop's position can be far off. Phones give the microphone and the position only over https.
