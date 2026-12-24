"""
24 Dec: the male voice's own fixed lines for generic mode (greeting and Change topic, Bengali and Hindi), read by Gemini
Live with the same checks as custom mode.  Writes interview/voice_clips/*.pcm (24 kHz mono 16-bit).  Existing files stay.
A long line that Gemini keeps cutting off is read sentence by sentence and joined with a short pause.
  .venv/bin/python field_tools/make_voice_clips.py          uses 1 Gemini Live connection
"""
import array, asyncio, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from google import genai                                 # noqa: E402
from interview import voice                              # noqa: E402
from interview.handsfree import CHANGE_LEAD, CHANGE_LEAD_HI     # noqa: E402
from interview.prompts import GREETING, GREETING_HI      # noqa: E402
from interview.run_interview import load_key             # noqa: E402
from interview.session import LIVE_MODEL                 # noqa: E402

LINES = {"greeting_bengali": GREETING, "greeting_hindi": GREETING_HI, "change_topic_bengali": CHANGE_LEAD, "change_topic_hindi": CHANGE_LEAD_HI}


PAUSE_S = 0.45                                           # between two sentences, as in the clips read in one go


def trim(pcm):
    """Without the silence before and after the words (0.05 s kept)."""
    a = array.array("h", pcm)
    loud = [i for i, x in enumerate(a) if abs(x) > 300]
    return a[max(0, loud[0] - 1200):loud[-1] + 1200].tobytes()


async def by_sentence(s, line):
    parts = re.findall(r"[^।!?]+[।!?]+", line)
    parts = [parts[0] + parts[1]] + parts[2:]            # the hello belongs to the first sentence
    assert "".join(parts) == line
    clips = []
    for p in parts:
        for left in (1, 0):                              # say() tries twice: at most four times in all
            try:
                clips.append(trim(await s.say(p.strip()))); break
            except voice.NoVoice as e:
                if e.code != "failed" or not left:
                    raise
    return (b"\0\0" * int(24000 * PAUSE_S)).join(clips)


async def main():
    voice.CLIPS.mkdir(exist_ok=True)
    s = voice.Speaker(genai.Client(api_key=load_key(), http_options={"api_version": "v1beta"}), LIVE_MODEL, "male", print)
    for name, line in LINES.items():
        f = voice.clip("male", line)
        if not f.exists():
            try:
                try:
                    pcm = await s.say(line)
                except voice.NoVoice as e:
                    if e.code != "failed" or len(line) < 100:
                        raise
                    print(name, "cut off twice: now sentence by sentence")
                    pcm = await by_sentence(s, line)
                f.write_bytes(pcm)
            except voice.NoVoice as e:
                print(name, "NOT made:", e.code); continue
        print(name, f.name, f"{f.stat().st_size / 48000:.1f} s")
    await s.close()


if __name__ == "__main__":
    asyncio.run(main())
