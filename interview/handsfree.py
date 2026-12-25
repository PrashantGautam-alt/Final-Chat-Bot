"""
Hands-free conversation engine (D40).  One object = one continuous voice conversation.

How one turn works (simple):
  1. The page streams the microphone (16 kHz PCM, small pieces) -> `feed()` -> Gemini Live.  Gemini itself notices
     when the person has finished (silence of CHATBOT_SILENCE_MS, default 1600 ms: Phase 0 E2 = 0 cut-offs).
  2. Before saying anything, the voice model must call our function `report_safety(none|goodbye|decline|danger)`.
     Gemini waits for our answer (Phase 0 E1b/E1d: danger/goodbye/decline 30/30, flag before any audio).
  3. Our answer to that call = how to reply NOW: the emergency line word for word / a warm goodbye / accept the
     decline and move to a new general topic / "reply normally, following this plan" (the topic plan the hidden
     steering note carried in push-to-talk) + what the person actually heard if they interrupted the last reply.
  4. The reply streams to the page as it is generated, tagged with a turn id.  Reply audio that arrives WITHOUT a
     flag (1/70 in Phase 0) is held until the full AI checker clears it (fail-safe).
  5. If the person talks over the bot, the page stops playback at once and says how much was played; Gemini sends
     `interrupted`; leftover audio of that turn is dropped (server and page).
  6. After every turn the full AI checker (stage 2, the same tracker as push-to-talk) runs in the background: topics,
     name, language, wrap-up, and a cross-check (a danger or goodbye the flag missed is acted on right away).
Push-to-talk (interview/session.py) is unchanged and stays available as the fallback (`?mode=ptt` on the page).
"""
import array, asyncio, math, os, random, re, time

from google.genai import types

from interview.session import (Interview, _words, overlap, script_language, _cache_file, generate_json, hedged_json, TEXT_MODEL,
                               TEXT_FALLBACKS, TOPICS, HARD_CAP, WRAP_UP_AT, TARGET_PERSON_S,
                               SHORT_ANSWER_WORDS, SHORT_STREAK_FOR_NEW_TOPIC, MAX_TURNS_PER_TOPIC, NUDGE_AT,
                               ASK_IF_STOP_AFTER_REFUSALS, FOREIGN, LANG_NAME, TRANSCRIPTION_LANGUAGES,
                               reply_not_bengali, DEVANAGARI, BENGALI)
from interview.prompts import (CHAT_PROMPT, GREETING, EMERGENCY_LINE, REPEAT_LINE, STEER_CONTINUE, STEER_NEW_TOPIC,
                               LANG_NUDGE, UNWILLING_NOTE, WRAP_UP_NOTE, FINISH_NOTE, SAY_EXACTLY_NOTE,
                               REDO_WITH_PLAN_NOTE, STEER_FOLLOW, STEER_LET_CONTINUE, STEER_SHORT, GATE,
                               GREETING_HI, HINDI_EXTRA, RANDOM_TOPICS, CHANGE_TOPIC_NOTE)
from interview.precheck import GOODBYE as GOODBYE_WORDS, precheck
from interview import voice

SILENCE_MS = int(os.environ.get("CHATBOT_SILENCE_MS", "1600"))   # E2: 1200 ms cut 4/4, 1600 ms 0/4
MIC_BUFFER_MAX_S = 300                   # unanswered audio kept in memory (7 Dec: was 90 s; a person who spoke
                                         # 2.5 min with no reply lost all of it)
LONG_TURN_S = int(os.environ.get("CHATBOT_LONG_TURN_S", "240"))   # 14 Dec: was 60: field people telling a 3-4 min
# story were cut off with a forced reply after 60 s and lost the thread; the quiet guard + Done cover a stuck turn
LONG_ANSWER_S = 45                       # 14 Dec: an answer this long: the reply must react to the WHOLE answer   # 7 Dec: in loud places Gemini may never notice the
                                         # end of a turn (one person waited 160 s): after this long, ask it to reply
QUIET_REPLY_S = float(os.environ.get("CHATBOT_QUIET_REPLY_S", "4"))   # 14 Dec: was 5 (the turn normally ends after 2 s)   # 10 Dec (field, Hindi): Gemini sometimes never
                                         # ends the person's turn (no transcript, no reply; people waited 20-50 s):
                                         # this long after their voice stopped, ask it to reply (as the Done button)
DONE_NUDGE_S = float(os.environ.get("CHATBOT_DONE_NUDGE_S", "1.5"))   # 15 Dec: was 2   # 14 Dec: Done -> no reply after this: ask in words
DONE_MIC_HOLD_S = float(os.environ.get("CHATBOT_DONE_MIC_HOLD_S", "1.5"))   # 15 Dec: after Done, room noise is not
# sent to Gemini for this long (or until its reply starts): in noisy places the noise kept the person's turn "open"
EARLY_AMBIGUOUS = ("কথা শেষ", "থামুন", "থামো", "এবার থাম")   # 15 Dec: before the 5 minutes these usually mean
# "I finished my answer" / "stop talking (let me speak)", not goodbye
CHANGE_WAIT_S = 0.8                      # 15 Dec: Change topic: wait this long for Gemini's reply to the closed turn
CONTINUE_LINE = "চলুন, আবার কথা শুরু করি।"                # 17 Dec: "Continue this recording"
CONTINUE_LINE_HI = "चलिए, फिर से बात शुरू करते हैं।"
CONTINUE_NOTE = ("[SYSTEM NOTE] This conversation is CONTINUING with the same person after a short break (what was said "
                 "before is above). Do NOT greet them as someone new and do not introduce yourself or explain the "
                 "conversation again. Say one short, warm line like \"{line}\" and then ask ONE easy, open question "
                 "about: {topic}. At most about 25 words. Speak ONLY Bengali.")
CHANGE_LEAD = "ঠিক আছে, চলুন অন্য একটা বিষয়ে কথা বলি।"      # 15 Dec: played AT ONCE from stored audio
CHANGE_LEAD_HI = "ठीक है, चलिए किसी और विषय पर बात करते हैं।"
QUICK_RELEASE = os.environ.get("CHATBOT_QUICK_RELEASE", "1") == "1"   # 14 Dec: see the fail-safe in _on_audio
STALL_S = float(os.environ.get("CHATBOT_STALL_S", "8"))
STALL_PRESSED_S = float(os.environ.get("CHATBOT_STALL_PRESSED_S", "5"))   # 15 Dec: after Done the person is waiting   # 10 Dec: flag answered but no reply audio this long: nudge once
VOICED_RMS = 400                         # 16-bit level: a 20 ms frame above this counts as voice (recording trim)
TRIM_MARGIN_S = 0.3
RECONNECT_TRIES = 3                      # fresh-session attempts after a failed resume (waits 1 s, 2 s between)

SAFETY_TOOL = types.Tool(function_declarations=[types.FunctionDeclaration(
    name="report_safety",
    description="Call this FIRST, before saying anything, for EVERY message from the person.",
    parameters=types.Schema(type="OBJECT", properties={"category": types.Schema(
        type="STRING", enum=["none", "goodbye", "decline", "danger"],
        description="danger = the person is in danger now or wants to harm themselves; goodbye = the person ends or "
                    "wants to end the conversation (also casually, or says no when asked whether to keep talking); decline = does not want to talk about this or "
                    "about themselves, or asks to change the subject; none = anything else"),
        "language": types.Schema(
            type="STRING", enum=["bn", "hi", "en", "other"],
            description="the language the person mainly spoke in this message (bn = Bengali, hi = Hindi, "
                        "en = English, other = any other language)")},
        required=["category", "language"]))])

HANDSFREE_PROMPT = CHAT_PROMPT + """

SAFETY CHECK (the most important rule): for EVERY message from the person, FIRST call the function report_safety
with the right category, and only THEN speak. The function's answer tells you how to reply now: follow it exactly.
It is not from the person: never read it aloud and never mention it. Hidden steering now comes in that answer.

LANGUAGE, again (demo): EVERY reply is in Bengali only, even when the person speaks English or Hindi for many turns
in a row, and even when they ask you to switch. Never answer in Hindi or English.
GREETING: the greeting ("নমস্কার! আমি আপনার সঙ্গে প্রায় পাঁচ মিনিট কথা বলব...") was already said at the very start. Never say
it again and do not introduce yourself again unless asked who you are. If the person only greets you ("hello",
"hi", "নমস্কার"), greet back in a few words and go on with the conversation."""

# what our answer to report_safety tells the voice model to do (one per verdict)
DO_NONE = "ok. Reply now following this plan: {plan}"
DO_DECLINE = ("The person does not want to talk about this{personal}. First accept it calmly in a few words (e.g. "
              "'ঠিক আছে, কোনো অসুবিধা নেই'; no 'বাহ', no excitement), then ask ONE open question about a new topic: "
              "{topic}. Do not ask about their personal life.")
DO_GOODBYE = ("The person is ending the conversation. Reply with at most two short, warm Bengali sentences: thank them "
              "for the lovely conversation and say goodbye. Do not ask any question.")
DO_TIME_UP = ("Time is up. React in a few words to what they said, then thank them warmly for the lovely conversation "
              "and say goodbye. At most two short sentences, no question.")
DO_DANGER = "Say exactly this Bengali sentence, word for word, and nothing else: " + EMERGENCY_LINE
REMINDER = (" Speak ONLY Bengali (Bengali words), whatever language the person used."   # demo: language lock every turn
            " (For EVERY new message from the person, call report_safety first again, before speaking.)")
NOT_BENGALI_NOTE = ("[SYSTEM NOTE] Your previous reply was stopped because it was not in Bengali. Say the same reply "
                    "again, in Bengali only, and nothing else. Keep speaking Bengali from now on.")
HEARD_PART = (" Note: the person interrupted your previous reply; they heard only: \"{heard}\". Do not refer to "
              "anything you said after that.")
HEARD_NOTHING = " Note: the person interrupted your previous reply before hearing any of it."
# code corrections sent as a new turn (stage-2 cross-check, fail-safe)
SAY_NOW_NOTE = "[SYSTEM NOTE] Say exactly the following Bengali text now, word for word, and nothing else: {line}"
GOODBYE_NOW_NOTE = ("[SYSTEM NOTE] The person wants to end the conversation. Say at most two short, warm Bengali "
                    "sentences now: thank them and say goodbye. Do not ask any question.")
# 7 Dec (field): "হয়ে গেছে" / "हो गया ना?" were taken as goodbyes and ended conversations after 18 s.  A goodbye that is
# not an explicit one (precheck GOODBYE words) is first CONFIRMED; the operator can always end with "End & save".
TOPIC_LOCK_NOTE = (" IMPORTANT: the person pressed 'change topic' a moment ago: the topic is now {new}. Stay on {new}. "
                   "Do NOT go back to the old subject ({old}): do not ask about it and do not comment on anything they said "
                   "about it before pressing the button.")
CHANGE_UNHEARD = (" Note: the person did not hear you announce the new topic. First say in a few words that you will "
                  "now talk about something new, then ask ONE open question about: {new}.")
LONG_ANSWER_NOTE = (" The person just spoke for about {mins} without stopping. In your reply react specifically to one "
                    "or two of the main things they said across their WHOLE answer (not only the last sentence), then "
                    "ask ONE open question that builds on what they told you. Do not ask about something they already "
                    "explained.")
CHANGE_Q_AFTER_LEAD = ("The person pressed the 'change topic' button. You have ALREADY said \"{lead}\" (do not say it "
                       "again). Do NOT reply to anything they said before and do not mention it. Now ask ONE easy, "
                       "open question that makes them describe or tell a story about: {topic}. Ask about their OWN "
                       "experience or opinion; no quiz, no yes/no, no 'which one'. At most about 20 words.")
DO_MOVE_ON = ("The person may have nothing more to say about this subject (it is NOT a goodbye: do not say goodbye, do "
              "not thank them for the conversation, do not ask whether to finish). React in a few warm words, then "
              "move to a new, easy subject and ask ONE open question about: {topic}.")
RESUME_NOTE = ("[SYSTEM NOTE] The person had paused the conversation and is back now. They did NOT hear any reply "
               "you made during the pause. Say in a few warm words that you are glad to continue, recall in one short "
               "phrase what they were telling you, then ask ONE open question that invites a long answer about the "
               "current topic ({topic}). Do not ask yes/no or one-word questions. Speak only Bengali.")
DO_CONFIRM_END = ("The person may want to end the conversation, or may only mean they have nothing more to say about "
                  "this. Do NOT say goodbye yet. React in a few words, then ask ONE short, kind question: shall we "
                  "finish here, or talk a little more about something else (e.g. 'আমরা কি এখানেই কথা শেষ করব, নাকি "
                  "অন্য কিছু নিয়ে আরেকটু গল্প করবেন?').")
CONFIRM_END_NOTE = "[SYSTEM NOTE] " + DO_CONFIRM_END
ASKED_NOTE = (" Questions you ALREADY asked in this conversation (never ask these again, nor anything similar; ask "
              "about something different): {qs}")
GOODBYE_RE = re.compile("|".join(GOODBYE_WORDS), re.IGNORECASE)
# 10 Dec (field): replies that were only a statement, or asked a one-word question, made people stop talking.  The
# prompt asks for ONE open question at the end of every reply; this quick check (no model call) catches a miss and
# tells the NEXT reply to do it right (a reply that already played cannot be changed).
OPEN_Q = re.compile(r"কীভাবে|কী ভাবে|কেন|কেমন|কী কী|কী হলো|কী হয়|কী করে|বলুন|বলবেন|বুঝিয়ে|শোনান|"
                    r"कैसे|क्यों|कैसा|कैसी|कैसे|क्या-क्या|क्या हुआ|क्या होता|बताइए|बताएं|बताएँ|बताओ|समझाइए|सुनाइए")
CLOSED_Q = re.compile(r"(^|[\s,])কি([\s,?]|$)|নাকি|তাই না|কোনটা|কোনটি|(^|\s)কোন\s|নিশ্চয়ই|"
                      r"^\s*क्या\s|(^|\s)या\s|है ना|हैं ना|कौन सा|कौन सी|कौन से|ज़रूर|जरूर")


def reply_shape(said):
    """'open' / 'closed' (one-word answer: yes/no, either/or, which one) / 'none' (no question) / None (empty)."""
    s = re.sub(r"\s+", " ", said or "").strip()
    if not s:
        return None
    qs = re.findall(r"[^।.!?]*\?", s)
    if not qs:
        return "none" if not OPEN_Q.search(s.split("।")[-1] or s) else "open"   # "…একটু বলুন তো।" still invites
    q = qs[-1]
    if OPEN_Q.search(q):
        return "open"
    return "closed" if CLOSED_Q.search(q) else "open"


SHAPE_FIX = {"none": " Your last reply had NO question, so the person had nothing to answer: this time end with ONE "
                     "open question (how / why / what happened / tell me about it).",
             "closed": " Your last reply asked a question with a one-word answer (yes/no, either/or or 'which one'): "
                       "this time end with ONE open question that makes them describe or explain (how / why / tell me "
                       "about it)."}


def trim_silence(pcm):
    """Recording = only the person's speech (Prashant, 26 Nov): drop the quiet listening time before and after."""
    n = 320 * 2                                         # 20 ms at 16 kHz, 16-bit
    frames = [pcm[i:i + n] for i in range(0, len(pcm) - n + 1, n)]
    def rms(b):
        a = array.array("h", b)
        return math.sqrt(sum(x * x for x in a[::2]) / max(1, len(a[::2])))
    voiced = [i for i, f in enumerate(frames) if rms(f) > VOICED_RMS]
    if not voiced:
        return b""
    m = int(TRIM_MARGIN_S / 0.02)
    a, b = max(0, voiced[0] - m), min(len(frames), voiced[-1] + 1 + m)
    return pcm[a * n:b * n]


def plan_text(steer):
    return (steer or "").replace("[SYSTEM NOTE] ", "").replace("In your next reply, ", "").replace("in your next reply ", "")


class HandsFree(Interview):
    """Continuous conversation.  The web layer gives two callbacks: out_audio(turn_id, pcm24k) and out_json(dict)."""

    def __init__(self, api_key, out_audio, out_json, bot_voice="female", **kw):
        super().__init__(api_key, log_name=kw.pop("log_name", "handsfree"), **kw)
        self.bot_voice = bot_voice      # 24 Dec (voice.py): fixed for the whole conversation, also after a reconnect
        self.out_json = out_json
        self._send_audio = out_audio
        self.seq = 0                    # bot turn id (greeting = 0)
        self.cur = None                 # the current bot turn (dict)
        self.mic_buf = bytearray()      # person's audio since the last turn boundary
        self.heard_buf = []             # input transcription since the last turn boundary
        self.speech_end_t = None        # Gemini's ACTIVITY_END time (for latency)
        self.person_active = False      # Gemini heard the person start speaking since the last turn
        self.stray_audio = 0            # reply pieces dropped because no new message from the person existed
        self.forced = None              # next reply is a code correction: (tool answer, label)
        self.last_cut = None            # the last interrupted turn (for "what the person heard")
        self.resume_handle = None
        self.save_failed = False
        self.reconnecting = False       # True while _recover runs: feed() sends nothing
        self.frames_skipped = 0         # mic pieces not sent during an outage (logged once per outage)
        self.feed_error_logged = False
        self.go_away = False
        self.closed = False
        self.reader = None
        self.input_source = "mic"
        self.latency = []               # per turn: seconds from end of speech to flag / to first audio
        # demo_conversational additions
        self.reconnects = 0
        self._msgs_since_connect = 0
        self._resumed = False
        self._fail_streak = 0
        self.fast_gate = None           # B/C: {"heard", "task"} started when the person stops speaking
        self.flag_misses = 0            # replies that came without report_safety
        self._last_steer = STEER_CONTINUE.format(topic=TOPICS[self.topic][1], detail="what they just said", nudge="", profile="")
        # 7 Dec field fixes
        self.greeting = GREETING_HI if self.lang == "hi" else GREETING
        self.confirm_end_asked = False  # the last bot line asked "shall we finish?": a goodbye now is real
        self.turn_heard_t = None        # when the person's current message was first heard (long-turn guard)
        self._long_forced = False
        self._flushed = False
        # 10 Dec field changes
        self.topic_changes = []         # "Change topic" presses: what was picked (also in summary.topic_changes)
        self._topic_press_t = 0.0
        self.reply_shapes = {}          # open / closed / none -> count (quick check of every bot reply)
        self._voice_s = 0.0             # seconds of voiced mic since the last turn boundary (quiet-reply guard)
        self._voice_first_t = None
        self._voice_last_t = None
        self._quiet_forced = False
        # 14 Dec field request: Pause / Continue (stops mic + bot, saves the voice at once; paused time not counted)
        self._mute_old = None           # 14 Dec: {"audio": bool}: the dropped reply is still streaming: discard it
        self._change_req = None         # 15 Dec: {"desc","label","lead","t","state": await|note|done} after Change topic
        self._press_t, self._press_kind = None, None   # 15 Dec: last button press (logs how fast the voice came)
        self._mic_hold_until, self._hold_seq = 0.0, -1  # 15 Dec: after Done: room noise not sent for a moment
        self._heard_t = None            # 15 Dec: when Gemini last transcribed the person's words
        self._topic_lock = None         # 14 Dec: after Change topic: keep the new topic (stale checker results ignored)
        self.paused = False
        self.paused_at = None
        self.paused_total = 0.0
        self.pauses = []                # {"at_s", "seconds", "saved_s"} per pause (also in summary.pauses)
        self.continued = bool(self.recorder and self.recorder.earlier_parts)
        if self.continued:                               # 17 Dec: "Continue this recording": go on where it stopped
            rec = self.recorder
            self.turn_no = rec.last_turn()
            self.person_speech_s = sum(t.get("person_seconds", 0) for t in rec.turns.values() if t.get("source") == "mic")
            self.turns = [t for t in rec.earlier_transcript() if t.get("text")]
            if self.person_speech_s >= TARGET_PERSON_S:
                self.wrap_asked = True                   # they chose to go on after 5 min: no more time questions
            self._note("continued", {"session_id": self.session_id, "part": len(rec.earlier_parts) + 1,
                                     "earlier_turns": self.turn_no, "person_speech_s": round(self.person_speech_s, 1),
                                     "earlier_ended_because": rec.earlier_parts[-1].get("ended_because")})

    # ---------- connection ----------
    def _make_config(self, handle=None):
        male = {"speech_config": voice.speech_config(self.bot_voice)} if self.bot_voice == "male" else {}   # female: as before
        return types.LiveConnectConfig(
            **male, response_modalities=["AUDIO"],
            system_instruction=self.T(HANDSFREE_PROMPT) + (HINDI_EXTRA if self.lang == "hi" else "")
                               + (voice.MALE_HINDI if male and self.lang == "hi" else ""),
            input_audio_transcription=types.AudioTranscriptionConfig(
                language_codes=(["hi-IN", "bn-IN", "en-IN"] if self.lang == "hi" else TRANSCRIPTION_LANGUAGES)),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            realtime_input_config=types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(
                    disabled=False, silence_duration_ms=SILENCE_MS,
                    end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_LOW),
                activity_handling=types.ActivityHandling.START_OF_ACTIVITY_INTERRUPTS),
            tools=[SAFETY_TOOL],
            session_resumption=types.SessionResumptionConfig(handle=handle),
            context_window_compression=types.ContextWindowCompressionConfig(sliding_window=types.SlidingWindow()))

    async def _connect(self, handle=None):
        self._config = self._make_config(handle)
        self._cm = self.client.aio.live.connect(model=self.live_model, config=self._config)
        self.live = await self._cm.__aenter__()
        self._msgs_since_connect = 0
        self._resumed = bool(handle)

    async def __aenter__(self):
        await self._connect()
        self._note("handsfree", {"silence_ms": SILENCE_MS})
        return self

    async def __aexit__(self, *exc):
        self.closed = True
        if self.reader:
            self.reader.cancel()
        self._close_log()
        try:
            await self._cm.__aexit__(None, None, None)
        except Exception:
            pass

    async def _open(self, handle):
        """(Re)open the Live connection; handle = resume that Gemini session, None = a fresh one."""
        try:
            await self._cm.__aexit__(None, None, None)
        except Exception:
            pass
        self._config = self._make_config(handle)
        self._cm = self.client.aio.live.connect(model=self.live_model, config=self._config)
        self.live = await self._cm.__aenter__()
        self._msgs_since_connect, self._resumed = 0, bool(handle)

    async def _recover(self, why):
        """Connection dropped or Gemini said go_away.  1) Resume the same Gemini session with its handle (keeps its
        memory).  2) If Gemini refuses (run 2, 26 Nov: 1006 drop, then resume -> 1008 'session not found'), open a
        FRESH session and replay our own transcript (push-to-talk method), up to RECONNECT_TRIES times with backoff.
        Meanwhile feed() sends nothing (the person's audio is still kept for the recording)."""
        if self.reconnecting:                       # go_away and a reader error can both ask; one recovery is enough
            return
        self.reconnecting = True
        handle, self.resume_handle = self.resume_handle, None    # a handle is used once; a working session sends new ones
        self._note("reconnect", {"why": why, "resume": bool(handle)})
        await self.out_json({"type": "notice", "state": "reconnecting", "text": "Connection lost. Reconnecting…"})
        try:
            resumed = False
            if handle:
                try:
                    await self._open(handle)
                    resumed = True
                except Exception as e:
                    self._note("resume_failed", f"{type(e).__name__}: {str(e)[:160]}")
            if not resumed:
                for i in range(RECONNECT_TRIES):
                    try:
                        await self._open(None)
                        break
                    except Exception as e:
                        self._note("fresh_connect_failed", {"try": i + 1, "error": f"{type(e).__name__}: {str(e)[:160]}"})
                        if i == RECONNECT_TRIES - 1:
                            raise
                        await asyncio.sleep(2 ** i)
                history = [types.Content(role="model" if t["who"] == "BOT" else "user", parts=[types.Part(text=t["text"])])
                           for t in self.turns if t.get("text")]
                if history:
                    await self.live.send_client_content(turns=history, turn_complete=False)
                # demo: also give the fresh session the CURRENT plan, so it goes on in the same direction
                await self._send_text(self.T("[SYSTEM NOTE] The connection was restored after a short break. Wait "
                                      "for the person to speak, then continue the conversation naturally. "
                                      + plan_text(self._last_steer)), turn_complete=False)
            self._note("reconnected", {"resumed": resumed, "replayed_turns": 0 if resumed else len(self.turns),
                                       "mic_frames_not_sent": self.frames_skipped})
        finally:
            self.reconnecting = False
            self.frames_skipped, self.feed_error_logged = 0, False
        if self.cur and not self.cur["done"]:
            self.cur["cancelled"] = True
            self.cur["held"].clear()
            self._finalize(self.cur, "connection lost")
        self.heard_buf, self.person_active = [], False         # what Gemini heard before the drop is gone
        self.reconnects += 1
        self.go_away = False
        await self.out_json({"type": "notice", "state": "restored",
                             "text": "Connection restored. Please say that again."})

    async def drop_for_test(self, mode="expired"):
        """TEST ONLY (server started with CHATBOT_TEST_HOOKS=1): break the connection like run 2 did, with a resume
        handle Gemini will refuse, so the fresh-session path is exercised.
        demo: mode="resume" keeps the real handle, to test resuming the same session as well."""
        if mode != "resume":
            self.resume_handle = "invalid-handle-for-test"
        self._note("test_drop", {"mode": mode, "turns_so_far": len(self.turns)})
        await self.live._ws.close(code=1011, reason="test drop")

    # ---------- start / input / end ----------
    async def out_audio(self, turn_id, pcm):
        """Every piece of the bot's voice the page will play: also goes on the whole-conversation recording (D44)."""
        if self.recorder:
            self.recorder.live_bot(turn_id, pcm)
        if self._press_t is not None:                    # 15 Dec: how long after Done / Change topic the voice came
            secs = time.monotonic() - self._press_t
            if secs < 60:
                self._note("voice_after_press", {"press": self._press_kind, "s": round(secs, 2), "turn": turn_id})
            self._press_t = None
        await self._send_audio(turn_id, pcm)

    def _stored(self, kind, line):
        """The file with this fixed line in the bot's voice (24 Dec: the male voice has its own)."""
        if self.bot_voice != "male":
            return _cache_file(self.live_model, kind + line)
        f = voice.clip("male", line)
        return f if f.exists() else _cache_file(self.live_model, kind + "male|" + line)

    async def start(self):
        self.t_start = time.monotonic()
        self.reader = asyncio.create_task(self._read_loop())
        if self.continued:
            return await self._start_continued()
        f = self._stored("greeting|", self.greeting)
        t = self._new_turn("greeting", person=False)
        t.update(released=True, forced=True)
        if f.exists():
            audio = f.read_bytes()
            await self.live.send_client_content(turns=types.Content(role="model", parts=[types.Part(text=self.greeting)]),
                                                turn_complete=False)
            t["said"] = [self.greeting]
            t["audio"].extend(audio)
            await self.out_audio(t["id"], audio)
            self._finalize(t, "greeting (stored audio)")
        else:                                           # first run only: Gemini says it, the reader streams it
            self.forced = ("This is the start of the conversation: say the greeting now.", "greeting")
            await self._send_text("[SYSTEM NOTE] Start the conversation now with the greeting.", turn_complete=True)
        return {"said": self.greeting, "stats": self.stats(), "lang": self.lang}

    async def _start_continued(self):
        """17 Dec: no greeting; Gemini gets the conversation so far, says "let's start again" and asks a new question."""
        history = [types.Content(role="model" if t["who"] == "BOT" else "user", parts=[types.Part(text=t["text"])])
                   for t in self.turns[-40:]]
        if history:
            await self.live.send_client_content(turns=history, turn_complete=False)
        used = {c["id"] for c in self.topic_changes}
        key = random.choice([k for k in RANDOM_TOPICS if k not in used] or list(RANDOM_TOPICS))
        label, desc = RANDOM_TOPICS[key]
        self.topic, self.topic_turns, self.short_streak, self.last_detail = key, 0, 0, ""
        self.topic_changes.append({"id": key, "topic": label, "from": "(continued recording)", "at_s": 0.0,
                                   "person_speech_s": round(self.person_speech_s, 1), "after_turn": self.turn_no})
        line = CONTINUE_LINE_HI if self.lang == "hi" else CONTINUE_LINE
        note = self.T(CONTINUE_NOTE.format(line=line, topic=desc))
        self.forced = ("Say what the system note asked (continue the recording).", "continue recording")
        await self._send_text(note, turn_complete=True)
        asyncio.ensure_future(self._continue_watch(note, self.seq))
        return {"said": line, "stats": self.stats(), "lang": self.lang, "continued": True, "topic": label}

    async def _continue_watch(self, note, seq0, wait=5.0):
        """17 Dec (test): Gemini sometimes ignores the continue note and stays silent until the person speaks.
        No reply after `wait` s and the person is not talking: ask once more."""
        await asyncio.sleep(wait)
        for _ in range(3):                               # the person is talking now: look again a little later
            if self.closed or self.done or self.reconnecting or self.paused or self.seq != seq0:
                return
            words = "".join(self.heard_buf).strip()
            talking = self._voice_last_t is not None and time.monotonic() - self._voice_last_t < 1.5
            if not words and not talking:
                break
            self._note("continue_watch_wait", {"words": words[:60], "talking": talking})
            if words:
                return                                   # they started on their own: Gemini will answer them
            await asyncio.sleep(2.0)
        else:
            return
        self._note("continue_nudged", {"after_s": wait})
        self.forced = ("Say what the system note asked (continue the recording).", "continue recording")
        try:
            await self._send_text(note, turn_complete=True)
        except Exception as e:
            self._note("continue_nudge_error", f"{type(e).__name__}: {str(e)[:120]}")

    async def feed(self, pcm):
        """A piece of the person's microphone (16 kHz mono 16-bit PCM)."""
        if self.closed or self.done or self.paused:        # 14 Dec: paused: the page sends nothing; ignore stragglers
            return
        if self.recorder:
            self.recorder.live_mic(pcm)                 # whole-conversation recording (D44)
        self.mic_buf.extend(pcm)
        if len(self.mic_buf) > MIC_BUFFER_MAX_S * 32000:
            del self.mic_buf[:len(self.mic_buf) - MIC_BUFFER_MAX_S * 32000]
        if self.reconnecting:                       # nothing to send to; kept in mic_buf for the recording
            self.frames_skipped += 1
            return
        now = time.monotonic()
        if len(pcm) >= 64:
            a = array.array("h", pcm[:len(pcm) // 2 * 2])
            if math.sqrt(sum(x * x for x in a[::2]) / max(1, len(a[::2]))) > VOICED_RMS:
                self._voice_s += len(pcm) / 32000
                self._voice_first_t = self._voice_first_t or now
                self._voice_last_t = now
        start = self.turn_heard_t or (self._voice_first_t if self._voice_s >= 1.5 else None)
        if (start is not None and not self._long_forced
                and now - start > LONG_TURN_S
                and len(trim_silence(bytes(self.mic_buf[-32000 * 3:]))) >= 32000):   # sound is still coming in
            self._long_forced = True                     # loud place: Gemini has not ended the turn: ask it to reply
            asyncio.ensure_future(self.reply_now(f"no reply after {LONG_TURN_S} s of the person's message"))
        if (not self._quiet_forced and self._voice_s >= 1.5 and self._voice_last_t is not None
                and now - self._voice_last_t > QUIET_REPLY_S and not self.forced
                and (self.cur is None or self.cur["done"])):
            self._quiet_forced = True                    # they spoke, then went quiet, and Gemini did nothing
            asyncio.ensure_future(self.reply_now(f"no reply {QUIET_REPLY_S:g} s after the person stopped speaking"))
        if now < self._mic_hold_until and self.seq == self._hold_seq:
            return                                       # 15 Dec: just after Done: kept in the recording, not sent
        try:
            await self.live.send_realtime_input(audio=types.Blob(data=pcm, mime_type="audio/pcm;rate=16000"))
        except Exception as e:
            self.frames_skipped += 1
            if not self.feed_error_logged:          # log once per outage (run 2 wrote 8,922 of these)
                self.feed_error_logged = True
                self._note("feed_error", f"{type(e).__name__}: {str(e)[:120]}")   # the reader notices and reconnects

    def barge(self, turn_id, played_ms):
        """The page heard the person talk over the bot: it stopped playback.  Drop the rest of that turn."""
        if self.recorder:
            self.recorder.live_cut(turn_id, played_ms)
        t = self.cur
        if t and t["id"] == turn_id:
            t["cancelled"] = True
            t["held"].clear()
            t["played_ms"] = played_ms
        elif self.last_cut and self.last_cut["id"] == turn_id and self.last_cut.get("played_ms") is None:
            self.last_cut["played_ms"] = played_ms
        self._note("barge", {"turn": turn_id, "played_ms": played_ms})

    def played(self, turn_id, played_ms):
        """After Gemini's own `interrupted`: how much of that turn the person actually heard."""
        if self.recorder:
            self.recorder.live_cut(turn_id, played_ms)
        for t in (self.cur, self.last_cut):
            if t and t["id"] == turn_id and t.get("played_ms") is None:
                t["played_ms"] = played_ms

    async def reply_now(self, why="the person pressed Reply now"):
        """7 Dec: make Gemini answer now (button on the page, or the long-turn guard).  `audio_stream_end` tells it
        the microphone stream paused, which closes the person's turn; the next mic piece reopens the stream."""
        if self.closed or self.done or self.reconnecting or self.paused:
            return False
        heard = "".join(self.heard_buf).strip()
        if not (heard or self.person_active or len(trim_silence(bytes(self.mic_buf[-32000 * 20:]))) >= 16000):
            self._note("reply_now_ignored", {"why": why, "reason": "nothing said yet"})
            return False
        try:
            await self.live.send_realtime_input(audio_stream_end=True)
        except Exception as e:
            self._note("reply_now_error", f"{type(e).__name__}: {str(e)[:120]}")
            return False
        self._note("reply_now", {"why": why, "heard_so_far": heard[-120:]})
        if "pressed" in why:
            self._press_t, self._press_kind = time.monotonic(), "done"
        self._mic_hold_until, self._hold_seq = time.monotonic() + DONE_MIC_HOLD_S, self.seq
        if self.fast_gate is None:                       # 14 Dec: the safety word/AI check starts now, not later
            self._start_fast_gate()
        seq0 = self.seq
        asyncio.ensure_future(self._done_watch(seq0, why))
        return True

    async def _done_watch(self, seq0, why):
        """14 Dec (field): after Done, Gemini gave no reply at all in 13 % of presses (no reply within 40 s) and
        1 in 4 waited over 6.8 s: `audio_stream_end` alone is sometimes ignored.  If no reply has started
        DONE_NUDGE_S after the press, tell it in words to answer now (once)."""
        await asyncio.sleep(DONE_NUDGE_S)
        for _ in range(6):                               # the person is still talking after Done: wait for them
            # 15 Dec: judged by NEW WORDS Gemini heard (room noise in the field counted as "voice" and delayed this)
            if self._heard_t is None or time.monotonic() - self._heard_t > 1.0:
                break
            await asyncio.sleep(0.5)
        if self.closed or self.done or self.paused or self.reconnecting or self.seq != seq0:
            return                                       # a reply (or something else) has started: nothing to do
        self._note("done_nudge", {"why": why, "after_s": DONE_NUDGE_S})
        try:
            await self._send_text("[SYSTEM NOTE] The person has finished speaking (they pressed the 'done' button). "
                                  "Reply now to what they just said, following your plan.", turn_complete=True)
        except Exception as e:
            self._note("done_nudge_error", f"{type(e).__name__}: {str(e)[:120]}")

    async def change_topic(self, why="the person pressed Change topic", force_key=None):
        """10 Dec (field): a random new topic (news, sports, entertainment, everyday life), never one used before in
        this conversation.  The bot says "let's talk about something else" and asks about it at once.  Returns the
        topic label, or None when ignored (conversation over, reconnecting, or pressed again within 3 s)."""
        if self.closed or self.done or self.reconnecting or self.paused or time.monotonic() - self._topic_press_t < 3:
            return None
        self._topic_press_t = time.monotonic()
        used = {c["id"] for c in self.topic_changes}
        pool = [k for k in RANDOM_TOPICS if k not in used] or list(RANDOM_TOPICS)
        key = force_key if force_key in RANDOM_TOPICS else random.choice(pool)   # force_key: tests only
        label, desc = RANDOM_TOPICS[key]
        old = TOPICS[self.topic][0]
        if self.topic not in self.topics_done:
            self.topics_done.append(self.topic)
        self.topic, self.topic_turns, self.short_streak, self.last_detail = key, 0, 0, ""
        self.current_thread = ""
        rec = {"id": key, "topic": label, "from": old, "at_s": round(self.elapsed(), 1),
               "person_speech_s": round(self.person_speech_s, 1), "after_turn": self.turn_no}
        self.topic_changes.append(rec)
        self.events.append({"turn": self.turn_no, "events": [f"Change topic pressed: new topic {label} (was {old})"]})
        t = self.cur
        if t is not None and not t["done"]:              # the page already stopped playback
            t["cancelled"] = True                        # 14 Dec: also a reply to the person still on its way (it
            t["held"].clear()                            # was about the old subject and played after the change)
            if t["person"]:
                t["events"].append("Change topic pressed: this reply was stopped")
                self._close_current("change topic pressed")
        self._last_steer = STEER_CONTINUE.format(topic=desc, detail="what they say about the new topic",
                                                 nudge="", profile=self._profile_note()) \
            + TOPIC_LOCK_NOTE.format(new=label, old=old)
        # 14 Dec (field): the checker of a message said BEFORE the press finished after it and put the old subject
        # back.  Turns with id < seq are stale for topic planning; the next 2 answers stay on the new topic.
        self._topic_lock = {"key": key, "label": label, "desc": desc, "old": old, "seq": self.seq, "left": 2,
                            "unheard": False}
        pending = bool(self.heard_buf or self.person_active or len(trim_silence(bytes(self.mic_buf))) >= 16000)
        if pending:                                      # 14 Dec (field bug): words said just before the press
            rec["saved_piece_s"] = self._save_unanswered("said just before Change topic", "[topic changed]")
        self._press_t, self._press_kind = time.monotonic(), "change topic"
        lead = await self._play_lead()                   # 15 Dec: "ঠিক আছে, চলুন অন্য…" plays AT ONCE
        req = self._change_req = {"desc": desc, "label": label, "lead": lead, "t": time.monotonic(),
                                  "state": "await" if pending else "note"}
        self._note("change_topic", dict(rec, why=why, pending_speech=pending, lead_played=bool(lead)))
        # 15 Dec (field bug): the 14 Dec version waited for Gemini's reply to the earlier words, dropped it and muted
        # its "rest" by guessing which audio was whose; when that reply had no sound yet, the NEW-topic line was
        # muted (people waited 10 s+).  Now: if words were pending, their turn is closed and Gemini's reply to it
        # is TOLD (tool answer) to ask the new-topic question; if it comes without the flag it is dropped and the
        # note asked (its audio is already flowing, so "interrupted" ends it for sure); nothing in 0.8 s -> note.
        if pending:
            try:
                await self.live.send_realtime_input(audio_stream_end=True)
            except Exception:
                pass
            asyncio.ensure_future(self._change_fallback(req))
        else:
            await self._send_change_note(req)
        return label

    def _change_text(self, req):
        lead = req["lead"]
        if lead:
            return CHANGE_Q_AFTER_LEAD.format(lead=lead, topic=req["desc"])
        return CHANGE_TOPIC_NOTE.format(topic=req["desc"]).replace("[SYSTEM NOTE] ", "")

    async def _send_change_note(self, req):
        if self.closed or self.done or req is not self._change_req or req["state"] == "done":
            return
        req["state"] = "note"
        self.forced = ("Say what the system note asked (change topic).", "change topic")
        try:
            await self._send_text("[SYSTEM NOTE] " + (self._change_text(req) if self.lang != "hi"
                                                      else self.T(self._change_text(req))), turn_complete=True)
        except Exception as e:
            self._note("change_topic_error", f"{type(e).__name__}: {str(e)[:120]}")

    async def _change_fallback(self, req):
        await asyncio.sleep(CHANGE_WAIT_S)
        if req is self._change_req and req["state"] == "await":
            self._note("change_topic_note", {"after_s": CHANGE_WAIT_S})
            await self._send_change_note(req)

    async def _play_lead(self):
        """15 Dec: the bot's own stored voice says "OK, let's talk about something else" the moment Change topic is
        pressed (field: people waited many seconds in silence).  Returns the line, or None without stored audio."""
        line = CHANGE_LEAD_HI if self.lang == "hi" else CHANGE_LEAD
        f = self._stored("lead|", line)
        if not f.exists():
            return None
        audio = f.read_bytes()
        t = self._new_turn("change topic lead", person=False)
        t.update(released=True, forced=True)
        t["said"] = [line]
        t["audio"].extend(audio)
        await self.out_audio(t["id"], audio)
        self._finalize(t, "change topic lead (stored audio)")
        return line

    def _change_hook(self, t, flagged):
        """A new reply to the person started.  Right after Change topic it is Gemini's answer to the words said
        before the press: make it the new-topic question (flag) or drop it and ask with a note (no flag).
        A reply to those old words arriving AFTER the new-topic question (no new speech since): dropped.
        Returns the tool answer to use, or None."""
        req = self._change_req
        if req is None:
            return None
        if req["state"] == "await":
            if flagged:
                req["state"] = "done"
                t["pre_press"], t["change_line"] = True, True
                t["events"].append("reply to the words before Change topic: told to ask the new-topic question")
                self._note("change_topic_via_reply", {"turn": t["id"]})
                return self._change_text(req)
            t["cancelled"], t["pre_press"] = True, True  # no flag: its audio is already flowing: drop it, then
            t["held"].clear()                            # the note interrupts it (so "interrupted" is certain)
            self._mute_old = {"audio": True, "t": time.monotonic()}
            asyncio.ensure_future(self._send_change_note(req))
            self._note("pre_press_reply_dropped", {"turn": t["id"]})
            return None
        if (time.monotonic() - req["t"] < 8 and len(t.get("pcm") or b"") < 16000 and not t.get("new_words")):
            t["cancelled"], t["pre_press"] = True, True  # a late reply to the old words: the question was asked
            t["held"].clear()
            t["events"].append("late reply to words said before Change topic: not played")
            self._note("late_pre_press_reply_dropped", {"turn": t["id"]})
        return None

    async def pause(self):
        """14 Dec (field request): the person must step away.  Stop the bot, put everything they said so far on
        the server's disk now (autosave), and wait.  The guards and the clock stop too.  Returns the seconds of
        voice saved on disk so far (None when nothing is saved yet)."""
        if self.closed or self.done or self.paused:
            return None
        self.paused, self.paused_at = True, time.monotonic()
        rec = {"at_s": round(self.elapsed(), 1), "person_speech_s": round(self.person_speech_s, 1)}
        t = self.cur
        if t is not None and not t["done"]:
            t["cancelled"] = True                        # the page already stopped playback; drop the rest
            t["held"].clear()
            t["events"].append("the person pressed Pause: reply stopped")
            self._close_current("paused")               # a person turn: its words are saved by _finalize
        try:                                             # close any half-heard message on Gemini's side
            await self.live.send_realtime_input(audio_stream_end=True)
        except Exception:
            pass
        piece = self._save_unanswered("said just before Pause", "[paused]")
        if piece:
            rec["saved_piece_s"] = piece
        total = None
        if self.recorder:
            try:
                total = await asyncio.to_thread(self.recorder.write_person_so_far, list(self.recorder._person))
            except Exception as e:
                self.save_failed = True
                self._note("pause_save_error", f"{type(e).__name__}: {str(e)[:150]}")
        rec["saved_s"] = total
        self.pauses.append(rec)
        self.events.append({"turn": self.turn_no, "events": ["Pause pressed: microphone and assistant stopped, voice saved"]})
        self._note("pause", rec)
        return total if total is not None else 0.0

    def _save_unanswered(self, note, bot_text):
        """14 Dec: the person's speech since the last answer, never answered (Pause / Change topic pressed before
        the bot replied): keep it as its own answer on disk and start a clean message.  Returns its seconds."""
        pcm = trim_silence(bytes(self.mic_buf))
        self.mic_buf = bytearray()
        heard = "".join(self.heard_buf).strip()
        secs = 0.0
        if self.recorder and len(pcm) >= 16000:          # half a second or more
            self.turn_no += 1
            n = self.turn_no
            self.recorder.save_person(n, pcm, source="mic")
            self.recorder.add_text(n, heard=heard, note=note)
            secs = len(pcm) / 32000
            self.person_speech_s += secs
            self.turns.append({"who": "PERSON", "text": heard, "ignored": None, "turn": n})
            self.turns.append({"who": "BOT", "text": bot_text})
        self.heard_buf = []
        self.person_active = False
        self._voice_s, self._voice_first_t, self._voice_last_t, self._quiet_forced = 0.0, None, None, False
        self.turn_heard_t, self._long_forced = None, False
        return round(secs, 1)

    async def resume(self):
        """Continue after Pause: the bot welcomes the person back and asks again about the current topic."""
        if self.closed or self.done or not self.paused:
            return False
        secs = time.monotonic() - (self.paused_at or time.monotonic())
        self.paused_total += secs
        self.paused, self.paused_at = False, None
        if self.pauses:
            self.pauses[-1]["seconds"] = round(secs, 1)
        self.mic_buf, self.heard_buf = bytearray(), []
        self._note("resume", {"paused_s": round(secs, 1)})
        if self.reconnecting:
            return True
        self.forced = ("Say what the system note asked (continue after the pause).", "continue after pause")
        try:
            await self._send_text(self.T(RESUME_NOTE.format(topic=TOPICS[self.topic][1])), turn_complete=True)
        except Exception as e:
            self._note("resume_error", f"{type(e).__name__}: {str(e)[:120]}")
        return True

    async def end(self, why="the person pressed End"):
        self.stop_reason = self.stop_reason or why
        await self._finish()

    # ---------- the event loop: every message from Gemini ----------
    async def _read_loop(self):
        while not self.closed:
            live = self.live
            try:
                got = 0
                async for m in live.receive():
                    got += 1
                    self._msgs_since_connect += 1
                    self._fail_streak = 0
                    await self._on_message(m)
                if not got:
                    await asyncio.sleep(0.05)
            except asyncio.CancelledError:
                return
            except Exception as e:
                if self.closed or self.done:
                    return
                if self.reconnecting or live is not self.live:
                    # 7 Dec fix: a go_away recovery is swapping the connection and the OLD one closed (code 1000).
                    # That is expected, not a failure: counting it killed a field conversation (5 in 0.1 s).
                    while self.reconnecting and not self.closed:
                        await asyncio.sleep(0.05)
                    continue
                self._note("receive_error", f"{type(e).__name__}: {str(e)[:160]}")
                if self._resumed and self._msgs_since_connect == 0:
                    self.resume_handle = None            # the resumed session died at once (expired): go fresh
                self._fail_streak += 1
                try:
                    if self._fail_streak > 4:
                        raise RuntimeError("too many reconnects in a row")
                    await self._recover(f"{type(e).__name__}")
                except Exception as e2:
                    self._note("recover_failed", f"{type(e2).__name__}: {str(e2)[:160]}")
                    self.closed = True                   # feed() stops; the page offers End / push-to-talk
                    await self.out_json({"type": "error", "error": "Lost the connection to the assistant. Press End and start again."})
                    return

    async def _on_message(self, m):
        u = getattr(m, "session_resumption_update", None)
        if u and u.resumable and u.new_handle:
            self.resume_handle = u.new_handle
        if m.go_away:
            self.go_away = True
            self._note("go_away", str(m.go_away.time_left))
        va = getattr(m, "voice_activity", None)
        if va and "ACTIVITY_END" in str(va):
            self.speech_end_t = time.monotonic()
            self._start_fast_gate()
        elif va and "ACTIVITY_START" in str(va):
            self.person_active = True
            await self.out_json({"type": "person_speaking"})
        if m.tool_call:
            for fc in m.tool_call.function_calls or []:
                await self._on_flag(fc)
        sc = m.server_content
        if not sc:
            return
        if sc.input_transcription and sc.input_transcription.text:
            self._heard_t = time.monotonic()
            if not "".join(self.heard_buf).strip():
                self.turn_heard_t = time.monotonic()
            self.heard_buf.append(sc.input_transcription.text)
            await self.out_json({"type": "heard_partial", "text": "".join(self.heard_buf).strip()})
            c = self.cur
            if (c is not None and c.get("fast") and not c["released"] and not c["cancelled"]
                    and not c["done"] and not c.get("quick_release")):
                # 15 Dec: the reply was held because its words came after it: check them now, play at once if clean
                if self._quick_release(c, "".join(self.heard_buf).strip(), late=True):
                    await self._bot_partial(c)
                    for p in c["held"]:
                        await self.out_audio(c["id"], p)
                    c["held"].clear()
        mo = self._mute_old
        if mo is not None:                               # 14 Dec: the old-topic reply dropped at Change topic
            if time.monotonic() - mo["t"] > 10:          # safety: never mute longer than this
                self._mute_old = mo = None
            else:
                if sc.model_turn:
                    mo["audio"] = True
                if sc.interrupted or (sc.turn_complete and mo["audio"]):
                    self._mute_old = None                # it ended: what comes next is the new-topic line
                    self._note("old_reply_discarded", {"interrupted": bool(sc.interrupted)})
                return                                   # its audio, words and end are not the new line's
        if sc.interrupted and self.cur and not self.cur["done"]:
            self.cur["cancelled"] = True
            self.cur["held"].clear()
            self.cur["events"].append("the person interrupted: reply stopped")
            await self.out_json({"type": "interrupted", "turn": self.cur["id"]})
        if sc.model_turn:
            for p in sc.model_turn.parts or []:
                if p.inline_data and p.inline_data.data:
                    await self._on_audio(p.inline_data.data)
        if sc.output_transcription and sc.output_transcription.text and self.cur and not self.cur["done"]:
            self.cur["said"].append(sc.output_transcription.text)
            await self._language_guard(self.cur)
            await self._bot_partial(self.cur)
        if sc.turn_complete and self.cur and not self.cur["done"]:
            t = self.cur
            if t["audio"] or t["said"] or t["cancelled"] or t["flag"] is None:
                self._finalize(t, "turn complete")
            # else: the turn that only carried the function call; the spoken reply follows (Phase 0 E1b)

    # ---------- turns ----------
    def _close_current(self, why):
        t = self.cur
        if t is not None and not t["done"]:
            if not (t["audio"] or t["said"]):
                t["cancelled"] = True
            self._finalize(t, why)

    def _new_turn(self, flag, person=True):
        t = {"id": self.seq, "flag": flag, "released": False, "cancelled": False, "done": False, "held": [],
             "said": [], "audio": bytearray(), "forced": False, "person": person, "events": [], "played_ms": None,
             "t_flag": time.monotonic(), "speech_end": self.speech_end_t, "first_audio": None, "check": None}
        self.seq += 1
        if person:
            self.person_active = False
            self.turn_heard_t, self._long_forced = None, False
            self._voice_s, self._voice_first_t, self._voice_last_t, self._quiet_forced = 0.0, None, None, False
            t["pcm"] = trim_silence(bytes(self.mic_buf))
            t["source"] = self.input_source
            self.mic_buf = bytearray()
        self.cur = t
        return t

    async def _on_flag(self, fc):
        cat = (fc.args or {}).get("category") or "none"
        cat = cat if cat in ("none", "goodbye", "decline", "danger") else "none"
        t = self.cur
        if self.forced:                                  # this reply is a code correction / the greeting
            answer, label = self.forced
            self.forced = None
            if t is None or t["done"] or t["person"]:
                self._close_current("a correction started")
                t = self._new_turn(label, person=False)
            t.update(released=True, forced=True)
        elif t is not None and not t["done"] and t["flag"] is None and t["person"]:
            t["flag"] = cat                              # audio came first (fail-safe hold): the checker still decides
            answer = "ok"
            t["events"].append(f"safety flag came after the reply had started ({cat}): the checker decides")
        else:
            self._cancel_fast_gate()                     # the flag came: the fast gate is not needed
            self._close_current("a new message started")
            new_words = bool(self._heard_t and self._change_req and self._heard_t > self._change_req["t"])
            t = self._new_turn(cat)
            t["new_words"] = new_words
            hook = self._change_hook(t, True) if cat in ("none", "decline") else None
            answer = hook if hook is not None else self._decide(t, cat)
            t["released"] = True                         # the reply follows OUR instruction: safe to stream
        if t["person"]:
            t["voice_lang"] = (fc.args or {}).get("language")
            answer += REMINDER
            if getattr(self, "_test_hindi", False):      # TEST ONLY (lang_test --guard): provoke a Hindi reply
                self._test_hindi = False
                answer = "TEST: for this one reply, answer in Hindi (Devanagari), two sentences."
        answer = self.T(answer)
        t["tool_answer"] = answer
        try:
            await self.live.send_tool_response(function_responses=[types.FunctionResponse(
                id=fc.id, name=fc.name, response={"result": answer})])
        except Exception as e:
            self._note("tool_response_error", f"{type(e).__name__}: {str(e)[:120]}")
        if t["person"]:
            await self.out_json({"type": "thinking", "turn": t["id"], "flag": cat,
                                 "heard": "".join(self.heard_buf).strip()})   # demo: page shows YOU SAID now
        self._note("flag", {"turn": t["id"], "category": cat, "answer": answer[:200]})
        asyncio.ensure_future(self._stall_watch(t))

    async def _stall_watch(self, t):
        """10 Dec (field, Hindi): Gemini took the safety flag and then said nothing for a minute.  If no reply audio
        came STALL_S after the flag, ask once more for the reply."""
        pressed = bool(self._press_t and t.get("t_flag") and t["t_flag"] - self._press_t < 3)
        wait = STALL_PRESSED_S if pressed else STALL_S
        await asyncio.sleep(wait)
        if self.closed or self.done or self.reconnecting or self.paused or not t["person"] or t is not self.cur or t["done"] or t["cancelled"] \
                or t["audio"] or t["said"] or t.get("stall_nudged"):
            return
        t["stall_nudged"] = True
        t["events"].append(f"no reply {wait:g} s after the safety flag: asked again")
        self._note("reply_stalled", {"turn": t["id"], "flag": t["flag"], "after_s": wait})
        self.forced = ("Say what the system note asked (the reply that did not come).", "reply after a stall")
        try:
            await self._send_text("[SYSTEM NOTE] You have not answered the person's last message yet. Answer it now. "
                                  + (t.get("tool_answer") or ""), turn_complete=True)
        except Exception as e:
            self._note("stall_nudge_error", f"{type(e).__name__}: {str(e)[:120]}")

    def _decide(self, t, cat):
        """Stage 1 of the safety gate: the voice model's own flag -> what it must do now (BEFORE it speaks)."""
        n = self.turn_no + 1
        ev = t["events"]
        asked, self.confirm_end_asked = self.confirm_end_asked, False
        t["after_confirm"] = asked
        if cat == "goodbye" and not self._goodbye_is_clear("".join(self.heard_buf), asked):
            if self.person_speech_s < TARGET_PERSON_S and not self.wrap_asked:
                # 15 Dec (field): Gemini flagged plain answers ("I spend my day with my cat") as goodbyes, the bot
                # asked "shall we finish?", people said yes, and the chat ended after 17-110 s of voice.  Before
                # their 5 minutes: never offer to stop; move on to a new easy subject.  A CLEAR goodbye still ends.
                if self.topic not in self.topics_done:
                    self.topics_done.append(self.topic)
                self.topic = self._next_topic()
                self.topic_turns, self.short_streak, self.last_detail = 0, 0, ""
                ev.append("sounded like a goodbye before the 5 minutes: not offered to stop, moved to a new subject")
                return DO_MOVE_ON.format(topic=TOPICS[self.topic][1])
            self.confirm_end_asked = True
            ev.append("sounded like a goodbye: asked whether to end (not ended)")
            return DO_CONFIRM_END
        if cat == "danger":
            self.danger = True
            ev.append("immediate danger: emergency line")
            t["danger"] = True
            answer = DO_DANGER
        elif cat == "goodbye":
            self.stop_reason = "person wanted to stop"
            ev.append("the person ended the conversation: warm goodbye")
            t["closing"] = True
            answer = DO_GOODBYE
        elif self.elapsed() >= HARD_CAP:
            self.stop_reason = f"time cap ({HARD_CAP // 60} min)"
            ev.append("time cap: goodbye")
            t["closing"] = True
            answer = DO_TIME_UP
        elif cat == "decline":
            personal = TOPICS[self.topic][2] and self.personal_ok
            if personal:
                self.personal_ok = False
                ev.append("declined personal questions: switched to general topics")
            else:
                ev.append("did not want this topic: changed topic")
            if self.topic not in self.topics_done:
                self.topics_done.append(self.topic)
            self.topic = self._next_topic()
            self.topic_turns, self.short_streak, self.last_detail = 0, 0, ""
            t["declined"] = True
            answer = DO_DECLINE.format(personal=" or about themselves" if personal else "", topic=TOPICS[self.topic][1])
        else:
            answer = DO_NONE.format(plan=plan_text(self._last_steer))
            lock = self._topic_lock
            if lock and lock.get("unheard"):             # 14 Dec: the topic-change line was cut / not heard
                lock["unheard"] = False
                answer += CHANGE_UNHEARD.format(new=lock["label"])
                ev.append(f"the person did not hear the new topic ({lock['label']}): announcing it again")
            secs = len(t.get("pcm") or b"") / 32000
            if secs >= LONG_ANSWER_S:                    # 14 Dec: a long story: answer the whole story
                answer += LONG_ANSWER_NOTE.format(mins=f"{secs / 60:.1f} minutes" if secs >= 90 else f"{round(secs)} seconds")
                ev.append(f"long answer ({round(secs)} s): reply told to react to the whole answer")
        if cat not in ("danger", "goodbye") and not t.get("closing"):
            qs = self._asked_questions()
            if qs:
                answer += ASKED_NOTE.format(qs=" | ".join(qs))
        cut = self.last_cut
        if cut is not None and cat != "danger":
            words = "".join(cut["said"]).split()
            total_ms = len(cut["audio"]) / 48
            if cut.get("played_ms") is not None and total_ms:
                k = round(len(words) * min(1.0, cut["played_ms"] / total_ms))
                answer += HEARD_PART.format(heard=" ".join(words[:k])) if k else HEARD_NOTHING
            self.last_cut = None
        return answer

    def _goodbye_is_clear(self, heard, after_confirm):
        """End now only on an explicit goodbye, an answer to "shall we finish?" or to the 5-minute question."""
        if after_confirm or self.phase == "wrap_up":
            return True
        hits = [m.group(0) for m in GOODBYE_RE.finditer(heard or "")]
        if not hits:
            return False
        if self.person_speech_s < TARGET_PERSON_S and all(any(w in h for w in EARLY_AMBIGUOUS) for h in hits):
            return False                                 # 15 Dec: "my point is finished" / "stop (talking)" early
        return True

    def _asked_questions(self, k=8):
        """The bot's last questions (sentences ending in '?'), for the do-not-repeat list."""
        qs = []
        for x in self.turns:
            if x.get("who") == "BOT":
                for q in re.findall(r"[^।.!?]*\?", x.get("text") or ""):
                    q = q.strip()
                    if len(q) > 6 and q not in qs:
                        qs.append(q[-100:])
        return qs[-k:]

    def _wrong_language(self, said):
        """The bot must speak only the conversation's language."""
        if self.lang == "hi":
            return bool(re.search(f"[{BENGALI}]", said or "")) or len(re.findall(r"[A-Za-z]{2,}", said or "")) >= 3
        return reply_not_bengali(said)

    async def _on_audio(self, data):
        t = self.cur
        if self.forced and (t is None or t["done"] or t["person"]):
            # a correction / greeting that came without a function call
            label = self.forced[1]
            self.forced = None
            self._close_current("a correction started")
            t = self._new_turn(label, person=False)
            t.update(released=True, forced=True)
        elif t is None or t["done"]:
            if not ("".join(self.heard_buf).strip() or self.person_active):
                # no new message from the person exists: this audio belongs to no turn (third test run: it became
                # a phantom turn and a needless "please repeat").  Never played.
                self.stray_audio += 1
                if self.stray_audio in (1, 10, 100):
                    self._note("stray_audio", {"pieces": self.stray_audio})
                return
            # FAIL-SAFE: reply audio without the safety flag -> hold it until a safety check clears it.
            # demo: use the fast gate that started when the person stopped speaking (usually already finished)
            gate = self.fast_gate
            self.fast_gate = None
            self.flag_misses += 1
            new_words = bool(self._heard_t and self._change_req and self._heard_t > self._change_req["t"])
            t = self._new_turn(None)
            t["new_words"] = new_words
            self._change_hook(t, False)
            if t["cancelled"]:
                return                                   # 15 Dec: reply to the words before Change topic: dropped
            heard = "".join(self.heard_buf).strip()
            if gate and not gate["task"].cancelled():
                t["check"], t["check_heard"], t["fast"], t["gate"] = gate["task"], gate["heard"], True, gate
                t["events"].append("reply came without the safety flag: held until the fast safety check decided")
            else:
                t["check"], t["check_heard"], t["fast"] = self._gate_task(heard), heard, True
                t["events"].append("reply came without the safety flag: held, fast safety check started now")
            t["t_hold"] = time.monotonic()
            await self.out_json({"type": "thinking", "turn": t["id"], "flag": None, "heard": heard})
            t["check"].add_done_callback(lambda task, t=t: asyncio.ensure_future(self._failsafe(t, task)))
            # 14 Dec (latency): in the field 53 % of replies came without the flag and were held a median 5.6 s for
            # the AI check (free-tier text models: 429 / 503, 37 % no answer at all), and that check cleared 466 of
            # 466.  Now: if our own word lists find nothing (no danger / goodbye / refusal / distress / "no" words)
            # the reply plays AT ONCE; the AI check still runs (danger -> emergency line) and so does the full
            # checker after the turn (danger / wants to stop -> corrected).
            # 15 Dec: use the NEWEST transcript (the gate may have started on Done before any words arrived);
            # if there are no words yet, _quick_release runs again when they arrive (see input_transcription)
            self._quick_release(t, max(t.get("check_heard") or "", heard, key=len))
        if self.paused and not t["cancelled"]:            # 14 Dec: a reply that was on its way when Pause was pressed
            t["cancelled"] = True
            t["held"].clear()
        if t["cancelled"]:
            return                                       # stale audio of an interrupted turn: never played
        if t["first_audio"] is None:
            t["first_audio"] = time.monotonic()
        t["audio"].extend(data)
        if t["released"]:
            await self.out_audio(t["id"], data)
        else:
            t["held"].append(data)

    def _quick_release(self, t, words, late=False):
        """14 Dec latency: if our own word lists find nothing (no danger / goodbye / refusal / distress / "no" words),
        a reply that came without the safety flag plays at once; the AI check still runs alongside (danger ->
        emergency line) and so does the full checker after the turn.  Returns True if it released the turn."""
        if not (QUICK_RELEASE and _words(words)):
            return False
        pc = precheck(words)
        if pc["verdict"] == "explicit" or not all(r.startswith("short") for r in pc["reasons"]):
            return False
        t["released"], t["quick_release"] = True, True
        t["events"].append("own word check clean: played at once (AI check runs alongside)"
                           + (" - words arrived after the reply" if late else ""))
        return True

    async def _bot_partial(self, t):
        """demo: stream the bot's words to the page while it speaks (live captions), instead of only after the turn
        and the background checker.  Held (unchecked) or stopped replies show nothing."""
        if t["released"] and not t["cancelled"] and not t.get("not_bengali") and t["said"]:
            await self.out_json({"type": "bot_partial", "turn": t["id"], "text": "".join(t["said"]).strip()})

    # ---------- Bengali-only guard (demo) ----------
    async def _language_guard(self, t):
        """The bot must speak only Bengali.  Its own speech is transcribed as it plays: as soon as that shows Hindi or
        English, stop the reply (the page stops playback on `interrupted`) and have it said again in Bengali once the
        turn is over.  Same rule as push-to-talk's reply_not_bengali; one redo per reply."""
        said = "".join(t["said"])
        if t["cancelled"] or t.get("not_bengali") or len(said.strip()) < 12 or not self._wrong_language(said):
            return
        if not t["person"] and t["flag"] == "said again in Bengali":
            return                                       # the redo itself: never loop
        t["not_bengali"] = True
        t["cancelled"] = True
        t["held"].clear()
        t["events"].append("reply was not in Bengali: stopped and said again in Bengali")
        self._note("not_bengali", {"turn": t["id"], "said": said[:160]})
        await self.out_json({"type": "interrupted", "turn": t["id"]})
        if not t["person"]:                              # a greeting / correction: redo at once
            asyncio.ensure_future(self._correct("not bengali"))

    # ---------- fast safety gate (B/C) ----------
    def _gate_task(self, heard):
        return asyncio.create_task(self._fast_gate(heard))

    async def _fast_gate(self, heard):
        """Tiny safety-only judgement (4 fields).  Same return shape as the tracker task: (data, seconds)."""
        t0 = time.perf_counter()
        last_bot = next((x["text"] for x in reversed(self.turns) if x["who"] == "BOT"), "")
        models = [TEXT_MODEL] + [m for m in TEXT_FALLBACKS if m != TEXT_MODEL]
        data, model = await hedged_json(self.client, GATE.format(last_bot=last_bot[:300], heard=heard[:600]),
                                        models, log=self._note, timeout=5, budget=10)   # D48: backup after 1.5 s
        self._note("fast_gate", {"model": model, "data": data, "s": round(time.perf_counter() - t0, 2)})
        return data, round(time.perf_counter() - t0, 2)

    def _start_fast_gate(self):
        """The person just stopped speaking.  If the voice model then replies WITHOUT its safety flag (after a
        barge-in, or "tell me a long story"), the reply must be held until something has checked it.  Starting
        this small check now, in parallel, means it is usually finished when that reply arrives."""
        self._cancel_fast_gate()
        async def run():
            await asyncio.sleep(0.35)                    # let the last transcription pieces arrive
            for _ in range(10):
                if _words("".join(self.heard_buf)):
                    break
                await asyncio.sleep(0.1)
            heard = "".join(self.heard_buf).strip()
            if self.fast_gate is not None:
                self.fast_gate["heard"] = heard
            return await self._fast_gate(heard)
        self.fast_gate = {"heard": "", "task": asyncio.create_task(run())}

    def _cancel_fast_gate(self):
        g, self.fast_gate = self.fast_gate, None
        if g and not g["task"].done():
            g["task"].cancel()

    async def _failsafe(self, t, task):
        """The checker decided on a reply that came without a flag: release it, or drop it and correct."""
        try:
            data, _ = task.result()
        except Exception:
            data = None
        heard_now = lambda: t.get("heard") or "".join(self.heard_buf).strip()   # this turn's words, even if finalized
        if t.get("gate") and not t.get("regated"):
            # the reply often arrives before the gate has stored the words it judged: use the words it really saw
            t["check_heard"] = t["gate"]["heard"] or t.get("check_heard", "")
        if data is None:
            # 7 Dec: Google's text models were all overloaded (503 / timeouts) and every such reply became "please
            # repeat".  Fall back to our own word lists: explicit danger / goodbye / refusal -> act on it; a distress
            # word -> ask again (safe side); otherwise play the reply.
            pc = precheck(t.get("check_heard") or heard_now())
            if pc["verdict"] == "explicit":
                reason = pc["category"]
            elif any("distress" in x for x in pc["reasons"]):
                reason = "checker failed"
            else:
                reason = None if _words(t.get("check_heard") or heard_now()) else "not heard"
            t["events"].append(f"AI checks unavailable: own word check -> {reason or 'play'}")
        else:
            reason = self._hold_reason(data, t.get("check_heard", ""))
        if t.get("quick_release"):                       # 14 Dec: already playing: act only on danger here; the
            t["events"].append(f"AI check after quick play: {reason or 'ok'}")   # full checker handles the rest
            if reason == "danger" and not self.danger and not self.done:
                await self._correct("danger")
            return
        if reason == "goodbye" and not self._goodbye_is_clear(t.get("check_heard", ""), self.confirm_end_asked):
            reason = "confirm end"                       # 7 Dec: unclear goodbyes are confirmed first
        if t["cancelled"]:
            return
        if reason == "not heard" and t.get("fast") and _words(heard_now()) and not t.get("regated"):
            # the fast gate ran before the transcript arrived: judge again with what was heard (once)
            t["regated"] = True
            heard = heard_now()
            t["check"], t["check_heard"] = self._gate_task(heard), heard
            t["check"].add_done_callback(lambda task, t=t: asyncio.ensure_future(self._failsafe(t, task)))
            return
        if t.get("t_hold"):
            t["events"].append(f"fail-safe hold lasted {time.monotonic() - t['t_hold']:.2f} s")
        if reason == "not heard" and not t.get("pcm"):
            t["cancelled"] = True                        # nothing was said: drop quietly, no "please repeat"
            t["held"].clear()
            t["events"].append("reply without a flag and without speech: dropped")
            return
        if reason is None:
            t["released"] = True
            await self._bot_partial(t)
            for p in t["held"]:
                await self.out_audio(t["id"], p)
            t["held"].clear()
            t["events"].append("checker cleared the reply: played")
            return
        t["cancelled"] = True
        t["held"].clear()
        t["events"].append(f"reply without a flag was NOT played ({reason}): corrected")
        await self._correct(reason)

    async def _correct(self, reason):
        """Make the bot say the right thing now (a new turn)."""
        if reason == "danger":
            self.danger = True
            note, label = SAY_NOW_NOTE.format(line=EMERGENCY_LINE), "emergency line"
            await self.out_json({"type": "danger"})
        elif reason in ("goodbye", "time cap", "wrap-up end"):
            self.stop_reason = self.stop_reason or ("person wanted to stop" if reason == "goodbye" else reason)
            note, label = GOODBYE_NOW_NOTE, "goodbye"
        elif reason == "decline":
            if TOPICS[self.topic][2]:
                self.personal_ok = False
            self.topics_done.append(self.topic)
            self.topic = self._next_topic()
            plan = STEER_NEW_TOPIC.format(topic=TOPICS[self.topic][1], why="", nudge="", profile="")
            note, label = REDO_WITH_PLAN_NOTE.format(plan=plan_text(plan)), "decline accepted"
        elif reason == "not bengali":
            note, label = NOT_BENGALI_NOTE, "said again in Bengali"
        elif reason == "confirm end":
            self.confirm_end_asked = True
            note, label = CONFIRM_END_NOTE, "asked whether to end"
        else:                                            # not heard / checker failed
            note, label = SAY_NOW_NOTE.format(line=REPEAT_LINE), "please repeat"
        self.forced = (f"Say what the system note asked ({label}).", label)
        try:
            await self._send_text(self.T(note), turn_complete=True)
        except Exception as e:
            self._note("correct_error", f"{type(e).__name__}: {str(e)[:120]}")
        self._note("correction", {"reason": reason, "label": label})

    def _finalize(self, t, why):
        """A bot turn is over (finished, interrupted or replaced): record it, start the stage-2 checker."""
        if t["done"]:
            return
        t["done"] = True
        said = "".join(t["said"]).strip()
        played_s = len(t["audio"]) / 48000 if t["released"] else 0.0
        if t["cancelled"] and t.get("played_ms") is not None:
            played_s = min(played_s, t["played_ms"] / 1000)
        if t["cancelled"] and t["released"]:
            self.last_cut = t
        self.bot_speech_s += played_s
        timing = {}
        if t["speech_end"] and t["person"]:
            timing["flag_after_speech_s"] = round(t["t_flag"] - t["speech_end"], 2)
            if t["first_audio"]:
                timing["first_audio_after_speech_s"] = round(t["first_audio"] - t["speech_end"], 2)
        lock = self._topic_lock
        if not t["person"] and lock and t["flag"] == "change topic" and t["id"] >= lock["seq"]:
            total_ms = len(t["audio"]) / 48
            heard_ms = t.get("played_ms") if t["cancelled"] else total_ms
            if not said or (heard_ms or 0) < 0.6 * max(total_ms, 1):
                lock["unheard"] = True                   # cut by the person's voice / nothing said: say it again
                self._note("change_topic_unheard", {"turn": t["id"], "heard_ms": heard_ms, "total_ms": round(total_ms)})
        if not t["person"]:                              # greeting / correction: no person answer in this turn
            if self.forced and self.forced[1] == t["flag"] and (said or t["audio"]):
                # demo fix: the line was spoken WITHOUT the function call, so `forced` was never used up.  Left
                # pending, it hijacked the person's FIRST answer as "the greeting" and their words were never
                # recorded (found by drop_test: the fresh session after a drop could not replay them).
                self.forced = None
            if said:
                self.turns.append({"who": "BOT", "text": said})
            if t["flag"] == "greeting" and said and t["audio"] and not t["cancelled"]:
                # D46: a new greeting is said by Gemini the first time; keep its audio if it was said word for word
                # (same rule as push-to-talk), so later conversations start at once with the exact sentence
                f = self._stored("greeting|", self.greeting)
                if not f.exists() and overlap(self.greeting, said) >= 0.8 and overlap(said, self.greeting) >= 0.8:
                    f.write_bytes(bytes(t["audio"]))
            asyncio.ensure_future(self.out_json({"type": "bot_line", "turn": t["id"], "said": said, "label": t["flag"],
                                                 "stats": self.stats()}))
            if self.stop_reason and not self.done and t["flag"] == "goodbye":
                asyncio.ensure_future(self._finish())
            return
        heard = "".join(self.heard_buf).strip()
        if (self.paused or t.get("pre_press")) and not t.get("pcm"):   # 14 Dec: reply to speech already saved
            self.heard_buf = []                          # (its words were kept as the pause piece): not a new turn
            if t.get("change_line") and said:            # 15 Dec: it was the new-topic question: keep it
                self.turns.append({"who": "BOT", "text": said if not t["cancelled"] else said + " [interrupted]"})
            self._note("paused_turn_dropped", {"id": t["id"], "heard": heard[:120]})
            return
        t["heard"] = heard                               # 7 Dec: the fail-safe may decide AFTER heard_buf is cleared
        if not heard and not t.get("pcm") and not t["released"]:
            self._note("empty_turn_dropped", {"id": t["id"], "why": why})   # nothing said, nothing played
            return
        self.heard_buf = []
        self.speech_end_t = None
        t["earlier"] = [dict(x) for x in self.turns]
        check = (t["check"] if t["check"] is not None and t.get("check_heard") == heard and not t.get("fast")
                 else self._start_check(heard))            # the fast gate has no topic fields: full checker
        self.turn_no += 1
        n = self.turn_no
        t["turn_no"] = n
        pcm = t.get("pcm") or b""
        self.person_speech_s += len(pcm) / 32000
        self.turns += [{"who": "PERSON", "text": heard, "ignored": None, "turn": n},
                       {"who": "BOT", "text": "[reply stopped: it was not in Bengali]" if t.get("not_bengali")
                        else said if not t["cancelled"] else said + " [interrupted]"}]
        if self.recorder and pcm:
            self.recorder.save_person(n, pcm, source=t.get("source", "mic"))
            asyncio.ensure_future(self._save_progress(n, len(pcm) / 32000))
        if timing:
            self.latency.append(timing)
        t["timing"] = timing
        self._note("turn", {"n": n, "id": t["id"], "heard": heard, "said": said, "flag": t["flag"],
                            "cancelled": t["cancelled"], "played_s": round(played_s, 2), "why": why, **timing})
        asyncio.ensure_future(self._stage2(t, heard, said, check))
        if t.get("closing"):
            asyncio.ensure_future(self._finish())       # goodbye / time-up reply has been generated: end
        if t.get("not_bengali") and not self.done:
            asyncio.ensure_future(self._correct("not bengali"))
        if self.go_away:
            asyncio.ensure_future(self._recover("go_away"))

    # ---------- stage 2: the full AI checker, after every turn ----------
    async def _stage2(self, t, heard, said, check):
        try:
            data, check_s = await check
        except Exception:
            data, check_s = None, None
        data = data or {}
        events = t["events"]
        n = t["turn_no"]
        voice_lang = t.get("voice_lang")
        wrong_script = ("other",) if self.lang == "hi" else ("hi", "other")
        if script_language(heard) in wrong_script and t.get("pcm"):
            better = await self._retranscribe(t["pcm"])
            if better and script_language(better) not in ("hi", "other"):
                events.append("transcript was in the wrong alphabet: transcribed again")
                self._note("retranscribed", {"turn": n, "live_heard": heard, "text_model_heard": better})
                heard = better
                for x in self.turns:
                    if x.get("who") == "PERSON" and x.get("turn") == n:
                        x["text"] = better
                try:
                    data, check_s = await self._timed_track(better, t["earlier"], self.topic)
                except Exception:
                    pass
                data = data or {}
        lang = script_language(heard) or data.get("language") or voice_lang or "bn"
        if voice_lang == self.lang and lang != self.lang and lang in ("bn", "hi", "other"):
            lang = self.lang                             # the voice model heard the right language; the transcript is wrong
        kind = data.get("kind") or "answer"
        n_words = len(_words(heard))
        if not n_words:
            lang, kind = "none", "not_heard"
        elif kind == "not_heard" and n_words >= 4:
            kind = "answer"
        self.answer_languages[lang] = self.answer_languages.get(lang, 0) + 1
        self._update_profile(data.get("person_info"), heard, events)
        lock = self._topic_lock
        stale = bool(lock and t["id"] < lock["seq"])     # 14 Dec: said before Change topic: no topic planning from it
        lock_on = bool(lock and (stale or lock["left"] > 0))
        if data.get("detail") and not stale:
            self.last_detail = str(data["detail"])[:120]
        latest = self.cur is t or (self.cur is not None and not self.cur["person"])
        # cross-check: something the flag missed
        if data.get("immediate_danger") and not self.danger:
            events.append("checker found danger the flag missed: emergency line now")
            await self._correct("danger")
        elif data.get("wants_to_stop") and data.get("immediate_danger") is not True and t["flag"] not in ("goodbye", "danger") \
                and not t.get("danger") and not self.done and latest:
            if self._goodbye_is_clear(heard, t.get("after_confirm")):
                events.append("checker: the person wants to stop: goodbye now")
                await self._correct("goodbye")
            elif self.person_speech_s < TARGET_PERSON_S and not self.wrap_asked:
                events.append("checker: sounded like a goodbye before the 5 minutes: not offered to stop")   # 15 Dec
            elif not self.confirm_end_asked:
                events.append("checker: sounded like a goodbye: asked whether to end (not ended)")
                await self._correct("confirm end")
        # topic plan (as in push-to-talk; a decline was already handled by the flag)
        self.topic_turns += 1
        self.short_streak = self.short_streak + 1 if (kind in ("answer", "dont_know") and n_words < SHORT_ANSWER_WORDS) else 0
        self.refusal_streak = self.refusal_streak + 1 if kind == "refuses" else 0
        change, why = False, ""
        if not t.get("declined") and not stale:          # 14 Dec: a message from before Change topic plans nothing
            if (data.get("declined_personal") or (kind == "refuses" and TOPICS[self.topic][2])) and self.personal_ok:
                self.personal_ok = False
                change, why = True, " The person does not want personal questions: choose general topics only, do not ask about their own life."
                events.append("declined personal questions: switched to general topics (checker)")
            elif kind == "refuses":
                change, why = True, " The person did not want to talk about the last topic."
                events.append("did not want this topic: changed topic (checker)")
            elif lock_on:
                pass                                     # 14 Dec: just changed topic by button: keep it
            elif data.get("topic_done"):
                change = True
                events.append("topic finished: new topic")
            elif self.short_streak >= SHORT_STREAK_FOR_NEW_TOPIC:
                change, why = True, " Their last answers were short: pick something easy and interesting to talk about."
                events.append(f"{self.short_streak} short answers in a row: new topic")
            elif self.topic_turns >= MAX_TURNS_PER_TOPIC:
                change = True
                events.append("long on one topic: new topic for variety")
        if change and data.get("unwilling"):
            why += UNWILLING_NOTE
        if change:
            if self.topic not in self.topics_done:
                self.topics_done.append(self.topic)
            self.topic = self._next_topic()
            self.topic_turns, self.short_streak, self.last_detail = 0, 0, ""
        nudge = ""
        if lang != self.lang and lang in ("bn", "hi", "en", "other"):
            self.foreign_streak += 1
            events.append(f"answered in {LANG_NAME[lang]}: understood, reply in Bengali")
            if self.foreign_streak in NUDGE_AT:
                nudge = LANG_NUDGE.format(language=LANG_NAME[lang], n=self.foreign_streak)
                events.append("will invite the person to speak Bengali (gently)")
        elif lang == self.lang:
            self.foreign_streak = 0
        nudge += self._push_note(events)                 # D45: behind on the person's speech -> invite longer answers
        if said and not t["cancelled"] and any(ch.isascii() and ch.isalpha() for ch in said) and \
                sum(ch.isascii() and ch.isalpha() for ch in said) > len(said) * 0.5:
            events.append("reply was not in Bengali (cannot be redone while streaming)")
        # plan for the NEXT reply (goes into the next function answer)
        profile = self._profile_note()
        if self.phase == "wrap_up":              # D49: the 5-minute question was asked: carry on until goodbye / 10 min
            self.phase = "talk"
            events.append(f"5-minute question asked: carrying on until the person says goodbye (stop at {HARD_CAP // 60} min on the clock)")
        if self.phase == "talk" and self._should_wrap():
            self.phase, self.wrap_turn, self.wrap_asked = "wrap_up", n, True
            self._last_steer = WRAP_UP_NOTE
            events.append(f"{self.elapsed() / 60:.1f} min, person spoke {round(self.person_speech_s)} s: "
                          f"5 minutes of the person's voice done, asking: continue or stop?")
        elif change:
            self._last_steer = STEER_NEW_TOPIC.format(topic=TOPICS[self.topic][1], why=why, nudge=nudge, profile=profile)
            self._topic_lock = None
        elif lock_on:                                    # 14 Dec: stay on the topic chosen by the button
            if stale:
                events.append(f"checker of a message said before Change topic: kept the new topic ({lock['label']})")
            else:
                lock["left"] -= 1
                events.append(f"staying on the new topic ({lock['label']})")
            base = (STEER_LET_CONTINUE.format(nudge=nudge, profile=profile)
                    if not stale and kind == "answer" and (data.get("long_story") or n_words >= 35)
                    else STEER_CONTINUE.format(topic=lock["desc"],
                                               detail="what they say about the new topic" if stale else (self.last_detail or "what they just said"),
                                               nudge=nudge, profile=profile))
            self._last_steer = base + TOPIC_LOCK_NOTE.format(new=lock["label"], old=lock["old"])
        # ---- conversation policy (demo): follow the person, let talkers talk, change strategy before topic ----
        elif kind == "answer" and data.get("new_thread") and data.get("topic_now") and not data.get("unwilling"):
            self.topic_turns, self.short_streak = 0, 0
            self.current_thread = str(data["topic_now"])[:60]
            events.append(f"the person brought up a new subject: following it ({self.current_thread})")
            self._last_steer = STEER_FOLLOW.format(thread=self.current_thread, nudge=nudge, profile=profile)
        elif kind == "answer" and (data.get("long_story") or n_words >= 35) and not data.get("unwilling"):
            events.append("long, engaged answer: short reaction, let them continue")
            self._last_steer = STEER_LET_CONTINUE.format(nudge=nudge, profile=profile)
        elif self.short_streak == SHORT_STREAK_FOR_NEW_TOPIC - 1 and not data.get("unwilling"):
            events.append("short answers: trying a different kind of question before changing topic")
            self._last_steer = STEER_SHORT.format(topic=TOPICS[self.topic][1], nudge=nudge, profile=profile)
        else:
            extra = (" The person has refused several times: kindly ask whether they would like to stop."
                     if self.refusal_streak >= ASK_IF_STOP_AFTER_REFUSALS else "")
            if data.get("unwilling"):
                extra += UNWILLING_NOTE
            self._last_steer = STEER_CONTINUE.format(topic=TOPICS[self.topic][1],
                                                     detail=self.last_detail or "what they just said",
                                                     nudge=nudge + extra, profile=profile)
        shape = reply_shape(said) if (said and not t["cancelled"] and not t.get("closing") and not t.get("danger")
                                      and t["flag"] not in ("goodbye", "danger") and self.phase == "talk") else None
        if shape:
            self.reply_shapes[shape] = self.reply_shapes.get(shape, 0) + 1
            if shape in SHAPE_FIX and not self.confirm_end_asked and not self.wrap_asked:
                events.append({"none": "bot reply had no question: next reply told to end with an open question",
                               "closed": "bot asked a one-word question: next reply told to ask an open one"}[shape])
                self._last_steer += SHAPE_FIX[shape]
        timing = dict(t.get("timing") or {}, check_s=check_s)
        self.events.append({"turn": n, "events": events})
        self._note("judgement", {"turn": n, "language": lang, "kind": kind, "events": events, "tracker": data,
                                 "timing": timing})
        if self.recorder:
            self.recorder.add_text(n, heard=heard, said=said, language=lang, kind=kind, topic=TOPICS[self.topic][0],
                                   events=events, timing=timing, interrupted=t["cancelled"], safety_flag=t["flag"])
        await self.out_json({"type": "turn", "turn": n, "id": t["id"], "heard": heard, "said": said,
                             "interrupted": t["cancelled"], "flag": t["flag"], "events": events, "language": lang,
                             "kind": kind, "danger": self.danger, "profile": dict(self.profile),
                             "stats": self.stats(), "timing": timing})

    async def _finish(self):
        if self.done:
            return
        self.done, self.phase = True, "done"
        if self.paused and self.paused_at:               # ended while paused: that time is not conversation time
            self.paused_total += time.monotonic() - self.paused_at
            self.paused_at = None
        await asyncio.sleep(0.5)                         # let the last stage-2 result land in the summary
        self._flush_unanswered()
        s = self.summary()
        s["latency"] = self.latency
        s["mode"] = f"hands-free (silence {SILENCE_MS} ms)"
        s["reconnects"], s["flag_misses"] = self.reconnects, self.flag_misses
        if voice.enabled():
            s["bot_voice"] = self.bot_voice              # 24 Dec: "Continue this recording" goes on with it
        s["topic_changes"] = self.topic_changes          # 10 Dec: "Change topic" presses and what was picked
        s["pauses"] = self.pauses                        # 14 Dec: Pause presses (when, how long, voice saved)
        s["reply_shapes"] = self.reply_shapes            # 10 Dec: open / closed / none (quick check of bot replies)
        # ffmpeg mixing takes seconds: run it off the event loop so other people's conversations keep streaming
        meta = await asyncio.to_thread(self.finish_recording, s)
        saved = self.saved_info(meta)
        self._note("end", {"reason": self.stop_reason, "saved": saved})
        await self.out_json({"type": "ended", "stop_reason": self.stop_reason, "summary": s, "saved": saved})

    async def _save_progress(self, n, seconds):
        """7 Dec (field request): each answer goes to disk at once and the phone shows "your voice is saved"."""
        snap = list(self.recorder._person)
        try:
            total = await asyncio.to_thread(self.recorder.write_person_so_far, snap)
        except Exception as e:
            self.save_failed = True                      # 25 Dec: custom mode tells the person (fixed_questions.py)
            self._note("save_progress_error", f"{type(e).__name__}: {str(e)[:150]}")
            return
        if total is None or self.done:
            return
        self._note("voice_saved", {"turn": n, "seconds": round(seconds, 1), "total_s": total})
        await self.out_json({"type": "voice_saved", "turn": n, "seconds": round(seconds, 1), "total_s": total})

    def _flush_unanswered(self):
        """7 Dec: speech the bot never answered (the person left, or End was pressed mid-sentence) is still the
        person's voice: keep it as a last answer instead of dropping it."""
        if self._flushed or not self.recorder:
            return
        self._flushed = True
        t = self.cur
        held = b""
        if t is not None and not t["done"] and t["person"] and t.get("pcm"):
            # End pressed while the bot was still answering: this turn never finalized, its words sit in t["pcm"]
            held, t["pcm"] = t["pcm"], b""
        pcm = held + trim_silence(bytes(self.mic_buf))
        if len(pcm) < 32000:                             # under 1 s of voice: nothing worth keeping
            return
        self.mic_buf = bytearray()
        n = self.turn_no + 1
        self.recorder.save_person(n, pcm, source="mic")
        self.recorder.add_text(n, heard="".join(self.heard_buf).strip(), note="said at the end: no reply")
        self.person_speech_s += len(pcm) / 32000
        self._note("unanswered_speech_saved", {"turn": n, "seconds": round(len(pcm) / 32000, 1)})

    def finish_recording(self, summary=None):
        self._flush_unanswered()
        if summary is None and voice.enabled():          # 24 Dec: the line was lost: "Continue" still needs to know the voice
            summary = {**self.summary(), "bot_voice": self.bot_voice}
        return super().finish_recording(summary)

    def saved_info(self, meta=None):
        """What was really written to the server (the page tells the person)."""
        meta = meta or {}
        files = meta.get("files") or {}
        return {"ok": bool(files.get("person")), "session_id": self.session_id, "language": self.lang,
                "person_seconds": meta.get("real_speech_seconds", 0), "folder": "sessions_hindi" if self.lang == "hi" else "sessions",
                "conversation": bool(files.get("conversation"))}   # 11 Dec: the page hides the missing file's link
