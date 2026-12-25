# Voice Chatbot: Changes and Data Storage

| | |
|---|---|
| **Purpose** | Records what we add to the chatbot, and how each feature saves its data |
| **Base version** | Swapnali's version of 17 December 2026 (commit `220dd60`) |
| **Our branch** | `feature/location-and-custom-mode` |
| **Last updated** | 25 December 2026 |
| **Deployment** | The changes in this document are not deployed on the lab server |

## 1. Status

| Feature | Setting | Status |
|---|---|---|
| Location with recordings | `CHATBOT_LOCATION=1` | Built and tested on a laptop |
| Location in the ZIP | `CHATBOT_LOCATION_ZIP=1` (with `CHATBOT_LOCATION=1`) | Built and tested on a laptop. **Not for the live site until login is working** |
| Custom mode (spoken interview) | `CHATBOT_CUSTOM=1` | Built and tested on a laptop |
| Questions from a `.txt` file | `CHATBOT_QUESTIONS_FILE=1` (with `CHATBOT_CUSTOM=1`) | Built and tested on a laptop |
| Male / Female voice switch | `CHATBOT_VOICE_SWITCH=1` | Built and tested on a laptop |
| Custom mode as a live conversation | `CHATBOT_CUSTOM_LIVE=1` (with `CHATBOT_CUSTOM=1` and `CHATBOT_QUESTIONS_FILE=1`) | Backup version. Tested with a computer voice on a laptop |
| **Location required** | `CHATBOT_LOCATION_REQUIRED=1` | Built and tested in Chrome on a laptop. Not yet tested on real phones or in Safari |
| **Admin questions** | `CHATBOT_ADMIN_QUESTIONS=1` (with the fixed questions) | Built and tested on a laptop. Not yet tested on real phones or on the server |
| **Custom mode with fixed questions (current version)** | `CHATBOT_FIXED_QUESTIONS=1` (no other custom setting needed) | Built and tested with a computer voice on a laptop. Not yet tested with real voices |

Every feature has its own setting and is **off by default**. With the settings off, conversations and recordings work as in the base version.

## 2. What differs from the base version

| Topic | Base version | Our version |
|---|---|---|
| Modes | Generic conversation | Generic conversation, plus custom mode |
| Location | Not saved | Saved as `location.json`, if the feature is on |
| Bot's voice | One voice | Female (as before) or Male, if the feature is on |
| Generic voice recording | `person_16k.wav` | **No change** |
| Custom interview | Does not exist | Saved in a new folder, `sessions_custom/` |
| Downloads and ZIP | All files of the recording | Same files; plus `location.txt` if the feature in section 8 is on. Never `location.json` or `custom.json` |

## 3. How data is saved

All data is stored on the server under `interview/out/`.

| Folder | Content | Origin |
|---|---|---|
| `sessions/<id>/` | Bengali conversations | Base version |
| `sessions_hindi/<id>/` | Hindi conversations | Base version |
| `sessions_custom/<id>/` | Custom interviews | **New** |

### 3.1 Files

| File | Content | Origin |
|---|---|---|
| `person_16k.wav` | The person's voice only (16 kHz, mono, 16-bit) | Base version; also used in custom mode |
| `session.json` | Times, transcript and summary | Base version, generic mode only |
| `conversation_24k.wav` | Person and bot together; optional | Base version, generic mode only |
| `location.json` | Location, or the reason it is missing | **New** |
| `custom.json` | Questions, answers and progress | **New**, custom mode only |
| `questions.json`, `questions_and_answers.txt` | Questions, answers and progress of a live interview (section 9) | **New**, only with `CHATBOT_CUSTOM_LIVE=1` |

### 3.2 Voice recording: generic and custom mode

| Step | Generic mode (unchanged) | Custom mode (new) |
|---|---|---|
| Sending the voice | Live, in 20 ms pieces | The whole answer, after the person finishes |
| End of an answer | Silence of 1.6 s by default; 2.0 s in the server settings file | Silence of 2.2 s, or the "Done speaking" button |
| Trimming | Silence at both ends is cut; up to 0.3 s is kept | **Not trimmed** |
| Joining answers | 0.5 s of digital silence | 0.5 s of digital silence |
| Written to disk | After the bot's reply is complete, and at the end | **Before** the answer is sent to Gemini |
| Bot's voice | Gemini Live | The browser's own voice; Gemini Live with the voice switch (section 7) |
| Who chooses the next question | Gemini, guided by our rules | Our code, in the user's order |

## 4. Feature: location

**Purpose.** To record where the speech was collected.

**How it works**

1. The page explains the request and asks for permission.
2. After the recording starts, the page sends the location in a separate request.
3. The server saves it in the recording's folder. A problem with the location does not affect the voice recording.

**What is saved in `location.json`**

| Case | Saved data |
|---|---|
| Allowed | Latitude, longitude, accuracy in metres, time, and connection type if the browser gives it |
| Refused | Status `denied`; no position and no connection details |
| Not available or too slow | Status `unavailable` or `timeout`, and the reason if known |

A continued recording can have one entry for each part.

**Privacy**

- The location is never sent to Gemini and never written to the logs.
- The website does not show it, unless the feature in section 8 is on. Otherwise, only people with access to the server's files can read it.
- **Delete `location.json` from any recording folder before sharing a copy.**

**Limitation.** A laptop usually gives only an approximate position.

## 5. Feature: custom mode

**Purpose.** To interview a person with the user's own questions, in English or Hindi.

**How it works**

1. The user enters up to 20 questions, by typing or speaking, and confirms them. With the setting in section 6, the questions come from a file instead.
2. The bot asks the first question aloud and listens.
3. The answer is saved, turned into text, and checked by a Gemini text model.
4. If the answer is incomplete, the bot asks again. Otherwise, our code moves to the next question.
5. At the end, the user reviews the answers, can correct them, and saves.

The user can pause, skip a question, type instead of speaking, or save and finish later.

**What is saved in `custom.json`**

- Each question with its status: `pending`, `answered` or `skipped by user`
- The final answer, and whether the user edited it
- Every reply, with the start and end time of spoken replies in `person_16k.wav`
- The messages and the current state, so that an interview can be continued

The audio of a question that the user dictates while making the list is not kept.

**Limitation.** Without the voice switch, the bot's voice comes from the browser, so it differs between devices.

## 6. Feature: questions from a `.txt` file

**Purpose.** To prepare the questions of a custom interview in a file, instead of typing or speaking them.

**How it works**

1. In custom mode, the "Upload questions (.txt)" button replaces the question box.
2. The page sends the file to our server, which reads and checks it.
3. The page shows the questions as a numbered list that cannot be edited.
4. The interview starts only when the user taps "Start interview". "Choose another file" replaces the list.

**File rules**

| Rule | Value |
|---|---|
| Format | Plain text, name ending in `.txt`, one question per line |
| Encoding | UTF-8 or UTF-16; files from Windows, Mac and phones |
| Removed automatically | Blank lines, extra spaces, separator lines, and a leading number or bullet |
| Limits | 64 KB, 20 questions, 500 letters per question |
| Questions clearly in the other language | A suggestion to switch between English and Hindi; the user decides |
| File that breaks a rule | A clear message in English or Hindi; the server never shortens a file silently |

**What is saved.** The file itself and its name are not kept or logged. After "Start interview", the questions are saved in `custom.json`, exactly as with the question box. Interviews made before this change can still be continued.

**Safety.** The questions are given to Gemini only as data. Our code decides the order and when a question is finished, so text in the file cannot control the interview.

## 7. Feature: Male / Female voice switch

**Purpose.** To let the user choose the bot's voice, in both modes.

**How it works**

1. The user chooses Male or Female before starting. The default is Female, and the device remembers the choice.
2. The voice is locked during a conversation. A continued conversation keeps the voice it started with.
3. In Hindi, the bot's grammar matches the voice, on screen and spoken: "सुन रही हूँ" or "सुन रहा हूँ".

| | Female | Male |
|---|---|---|
| Generic mode (Bengali, Hindi) | Exactly as in the base version | Gemini voice "Charon" |
| Custom mode (English, Hindi) | Gemini Live, same default voice as generic mode | Gemini Live, "Charon" |
| Stored greeting and "Change topic" lines | The existing ones | Own recordings in `interview/voice_clips/` |

**When the voice fails in custom mode**

Gemini sometimes stops in the middle of a line or sends no sound. The server therefore checks every line before it is played.

| Problem | What happens |
|---|---|
| A line is cut off, silent or has other words | It is made once more. If that fails, the text is shown and the interview continues |
| Three lines in a row fail | The user continues by typing |
| The limit is used up, or the voice is busy | A clear message; all answers are kept; the user continues by typing |

The text is always on the screen. The voice never changes in the middle of an interview.

**Limits that protect generic mode**

| Setting | Default | Meaning |
|---|---|---|
| `CHATBOT_CUSTOM_VOICE_AT_ONCE` | 1 | Custom interviews with a voice at the same time |
| `CHATBOT_CUSTOM_VOICE_PER_DAY` | 10 | Gemini Live connections that custom mode may open in a day |

The value `0` removes a limit. The API key is read from the environment, so moving to a paid plan needs no code change. `CUSTOM_GEMINI_API_KEY` can give custom mode its own key.

**What is saved**

- Generic mode: `bot_voice` in the summary of `session.json`
- Custom mode: `bot_voice` in `custom.json`
- `custom_voice_usage.json`: the date and the number of connections, without personal data

The bot's voice in custom mode is not saved. Recordings made before this change continue with the Female voice in generic mode, and with the browser's voice in custom mode.

## 8. Feature: location in the ZIP

**Purpose.** Officials record in different places. Each ZIP shows where its recording was made.

> **Do not turn on CHATBOT_LOCATION_ZIP on the live site until login is working.** Anyone with a recording's ID can download its ZIP, including the location and custom answers.

**How it works**

1. At every start and continue, the page asks for a new position. It improves the position in the background for up to 60 seconds and sends the most accurate one. The conversation does not wait for it.
2. The server looks up the city and state in its own data. Coordinates are not sent to another company.
3. The ZIP gets a `location.txt`. The "saved" screen shows the same details.
4. Custom mode has a ZIP button.

| ZIP | Content |
|---|---|
| Generic mode | The same files as before, unchanged, plus `location.txt` |
| Custom mode (new) | `person_16k.wav`, `questions_and_answers.txt`, `transcript.txt`, `location.txt` |

**What `location.txt` says**

| Case | Text |
|---|---|
| Normal | City, state, coordinates, accuracy, Indian time, map link |
| Accuracy worse than 100 metres | "Approximate location" |
| Position from before the start, less than 10 minutes old | "Older position", with its time |
| Position more than 10 minutes old | "Location not available", with the reason; the position is not saved |
| Refused, or not found | "Location not available", with the reason |
| Continued recording | One table if all parts were made at the same place (25 December); else one part for each place, with its time |
| Within about 1 km of a state border | "Not certain", with the names of both states |
| Not inside a known city | "Nearest town", with the distance |

**What is saved.** `location.json` has two new fields: `started_at`, and `age_at_start_s` for an older position. `location.txt` is made at each download and is not stored. A saved position cannot be changed on the website.

**Place data**

| Data | Source | Licence |
|---|---|---|
| State borders (1.1 MB) | DataMeet India community, through geoBoundaries | CC BY 2.5 IN |
| 7,166 towns (0.3 MB) | GeoNames | CC BY 4.0 |

The map has today's 36 states and union territories. It is a community map, not an official one. It is used only for the lookup and is never displayed. Credits: `interview/places/CREDITS.md`.

**Limitation.** Use a phone with GPS. A laptop can be far off.

## 9. Feature: custom mode as a live conversation

**Setting:** `CHATBOT_CUSTOM_LIVE=1`, together with `CHATBOT_CUSTOM=1` and `CHATBOT_QUESTIONS_FILE=1`. Without it, custom mode works as in section 5.

The interview runs on the same screen and the same live conversation as generic mode. The bot asks only the uploaded questions.

### 9.1 Steps

1. The user selects the voice, selects Bengali or Hindi, and uploads a `.txt` file. The questions can be in English, Hindi or Bengali.
2. Gemini translates the questions once and prepares an easier version of each. The check screen shows the original, the translation and the easier version.
3. "Start interview" opens the generic screen, with "Custom mode · Question 2 of 7". "Next question" replaces "Change topic".
4. After the last question the bot asks whether to end or continue. "Continue" is a free conversation, as in generic mode.

### 9.2 How the server decides

Gemini knows only the current question. It reports on every answer, and the server decides the next step.

| The person | Next step | Saved status |
|---|---|---|
| Answers | Next question | answered |
| Answers partly | Only the missing part is asked | partly answered |
| Does not know | The easier version, once; then the next question | did not know |
| Refuses | Next question | refused |
| Says something else | Same question again, at most 3 tries | no clear answer |
| Taps "Next question" | Next question | skipped |

- "Please repeat", questions from the person, and silence do not count as tries.
- After 15 s of silence the bot asks once more. After about 25 s more it pauses.
- If a reply is slow, the screen shows "One moment…" after 5 s, the server asks again after 12 s, and after 20 s the user can choose Retry or Next question.
- If Gemini's report is missing, the server asks for it again. If it still does not come, the voice and words are kept and the answer is marked "please check".

### 9.3 Saved data

The recording is saved in the generic folder of its language (`sessions/` or `sessions_hindi/`), with the generic files. Two files are added and updated after every answer:

| File | Content |
|---|---|
| `questions.json` | For each question: original, translation, easier version, status, the person's words, "please check" notes |
| `questions_and_answers.txt` | The same in readable form |

The answers are the person's own words from the speech recogniser, not a summary. The ZIP contains both files.

**Limits.** At most 20 questions and 20 minutes. An interview cannot be continued after a page reload yet (part 2).

## 10. Feature: custom mode with fixed questions

**Setting:** `CHATBOT_FIXED_QUESTIONS=1`. This is the current custom mode. While it is on, the earlier versions (sections 5, 6 and 9) are not offered.

### 10.1 For the user

1. Select Custom, then tap Bengali or Hindi. The conversation starts at once on the generic screen.
2. The bot greets, says that the conversation is recorded and that any question can be skipped, and asks the questions one by one.
3. After the last question it says thank you and goodbye, and the recording is saved.

### 10.2 The questions

All questions, easier versions and fixed lines are in one file, `interview/fixed_questions.json`. It has 20 questions about a trip in English, Hindi and Bengali. `how_many_to_ask` sets how many are asked (25 December: now all 20; before: 5). They come in a new random order each time, without repeats. Custom mode ends by itself after 40 minutes (generic mode: 20). Users cannot see or change the list. `python -m interview.fixed_questions <folder>` checks the file and writes the questions and the prompt as text files.

### 10.3 Rules

| The person | Next step |
|---|---|
| Gives any real answer, also a short one | Next question |
| Does not know or understand | The easier version, once; then the next question |
| Does not want to answer | Next question |
| Talks about something else | Same question again, at most 3 times in all |
| Wants to stop | Asked once to confirm; then goodbye and save. No reply: goodbye and save |
| "Please repeat", noise, silence | Not counted as a try |

Gemini Live speaks and reports. The server chooses each question and gives Gemini only the current one. If Gemini stops in the middle of a line, or stays silent after a late report, the server has the line said again.

### 10.4 Saved data and Continue

The files are the same as in section 9.3. `questions.json` also holds the order, the voice and the state of every question. "Continue" works after a reload, a lost connection or "End & save", with the same order, voice and question. A complete interview cannot be continued.

### 10.5 Voice switch

Every page load starts on Female in both modes; the choice is no longer remembered. A continued recording keeps its voice, now also after a lost connection.

## 11. Feature: admin questions

**Setting:** `CHATBOT_ADMIN_QUESTIONS=1`, together with `CHATBOT_FIXED_QUESTIONS=1`.

One admin account can replace the questions of custom mode for all users. The tab "Custom questions" in the top-right panel shows only a login form until login. The admin uploads a `.txt` file, checks the original, Hindi, Bengali and easier version of each question, and taps "Make active". Users need no login and see no other change.

- The uploaded set stays active until the admin changes it, also after a restart. All its questions are asked, at most 20, in a random order. The 20 default questions are never changed.
- Interviews that have already started, and continued ones, keep their own questions. `questions.json` names the kind of set (`question_set`).
- With uploaded questions the greeting, the goodbye, the home screen and the prompt do not mention a trip.
- A change is one safe file replacement. The replaced set goes to `out/admin/backups/`. If two admins change the questions at the same time, the second one is told and decides again.
- Login: salted scrypt hash, session cookie (HttpOnly, Secure, SameSite=Strict), 30 minutes without activity, at most 8 hours, protection against requests from other pages, short growing waits after wrong attempts. The account is created only with `python -m interview.admin_account`.
- **The login protects only the questions, not recordings or locations.**

## 12. Feature: location required

**Setting:** `CHATBOT_LOCATION_REQUIRED=1`. It switches the location feature (section 3) on by itself and replaces its card.

- Nobody can start or continue a recording, in generic or custom mode, until the browser's location permission is allowed. There is no "Not now". The server also refuses a start for which the page does not report the permission.
- Without the permission, every start shows "To proceed, you need to allow location." in Bengali, Hindi or English, with the reason and "Try again".
- If the browser can still show its question, "Try again" shows it. If location is blocked, the steps for the person's own browser are shown: Chrome on Android, Safari on iPhone, Chrome and Safari on a computer, and a few others.
- As soon as the browser reports the permission, the conversation starts by itself. On phones that allow sound only after a tap, a "Start now" button appears.
- If location is allowed but GPS fails or is slow, the recording goes on and the reason is saved, as before.
- If the permission is removed during a recording, nothing stops. The person is asked before the next start.
- The admin tab and downloads work without location.

## 13. Code

| File | Role |
|---|---|
| `interview/location.py`, `interview/web/location.js` | Location: server and page |
| `interview/location_zip.py`, `interview/web/location_zip.js` | Location in the ZIP and on the "saved" screen |
| `interview/places.py`, `interview/places/`, `field_tools/make_places.py` | City and state lookup, its data, and the tool that makes the data |
| `interview/custom.py`, `interview/custom_llm.py`, `interview/web/custom.js` | Custom mode: server, answer check and page |
| `interview/questions_file.py` | Reads and checks the questions file |
| `interview/custom_live.py`, `interview/question_manager.py`, `interview/web/custom_live.js` | Custom mode as a live conversation: server, choice of the next question, and page |
| `interview/web/location_required.js` | The message, the steps and the check before every start |
| `interview/admin.py`, `interview/admin_account.py` | Admin login, and the command that creates the account |
| `interview/admin_questions.py`, `interview/web/admin.js` | The admin's questions, and the tab |
| `interview/fixed_questions.json` | The fixed questions, easier versions and lines |
| `interview/fixed_questions.py`, `interview/web/fixed.js` | Custom mode with fixed questions: rules and prompt, and page |
| `field_tools/fixed_talk.py` | Short real test of it; compares what the bot said with the written questions |
| `field_tools/custom_live_talk.py` | Short real test interview with a computer voice |
| `interview/voice.py`, `interview/web/voice.js` | Voice switch: server and page |
| `interview/voice_clips/`, `field_tools/make_voice_clips.py` | Stored lines of the Male voice, and the tool that makes them |
| `interview/web.py`, `interview/handsfree.py`, `interview/web/index.html` | Base files with small connection points |

## 14. Testing

| Test | Command | Result on 24 December |
|---|---|---|
| Server tests | `./run_tests.sh` | All passed |
| Page tests in Chrome | `node interview/ui_test.mjs .venv/bin/python` | All 59 passed |

The baseline tests check that generic mode still behaves as in the base version, with the new features on and off.

**Not tested yet:** the live custom mode with real voices, real phones, iPhone and Safari, many users at once, and the lab server.

## 15. Change log

| Date | Change | Effect on saved data |
|---|---|---|
| 23 Dec 2026 | Added location | New file `location.json` |
| 23 Dec 2026 | Added custom mode with a text chat | New folder `sessions_custom/` and file `custom.json` |
| 23 Dec 2026 | Changed custom mode to a spoken interview | Spoken answers are saved in `person_16k.wav` |
| 24 Dec 2026 | Created this document | None |
| 24 Dec 2026 | Added questions from a `.txt` file | None; the questions are saved in `custom.json` as before |
| 24 Dec 2026 | Added a message when the file and the selected language differ | None |
| 24 Dec 2026 | Added the Male / Female voice switch | New field `bot_voice`; new file `custom_voice_usage.json` |
| 24 Dec 2026 | Added the location to the ZIP and the "saved" screen, and a ZIP button in custom mode | New fields `started_at` and `age_at_start_s` in `location.json`; `location.txt` in the ZIP only |
| 24 Dec 2026 | Added custom mode as a live conversation, part 1 | New files `questions.json` and `questions_and_answers.txt` in the generic folders and in the ZIP |
| 24 Dec 2026 | Added custom mode with fixed questions, and Continue for it | `questions.json` also holds the order, voice and state |
| 24 Dec 2026 | Voice switch: every page load starts on Female; the voice is kept after a lost connection | `bot_voice` is now also saved when the connection is lost |
| 24 Dec 2026 | Added admin login and admin questions for custom mode | New folder `out/admin/`; `questions.json` has `question_set` |
| 24 Dec 2026 | Location can be required before every start | No new files; the reason is saved when GPS fails |
| 24 Dec 2026 | Continue right after a reload waits until the recording is saved (only with fixed questions or required location) | None |
| 25 Dec 2026 | Custom mode asks all 20 questions; one location table for one place | None |
| 25 Dec 2026 | Safe saving: files replaced in one step (both modes); custom mode: Continue after a server crash, a message when the disk is full (`CHATBOT_MIN_FREE_MB`, 300) | New file `unfinished.part` in the recording's folder while a custom interview runs; deleted at the end, never in a ZIP |
