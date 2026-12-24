"""
Builds one fake-microphone WAV per test phone (Chromium plays it as the phone's mic from the moment Start opens it).
Timeline: room noise while the greeting plays, then fictional Bengali answers with pauses for the bot's replies,
then a goodbye.  Voices: edge-tts (cached by ../load_test.py).  FICTIONAL content only.

  field_tools/.venv/bin/python field_tools/phone_test/make_phone_audio.py 4      # -> phone_test/audio/phone_1..4.wav
"""
import asyncio, random, struct, sys, wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import load_test as L                                   # tts(), ANSWERS, GOODBYE, VOICES (same fictional lines)
HI_VOICES = ["hi-IN-SwaraNeural", "hi-IN-MadhurNeural"]
HI_ANSWERS = ["आज सुबह मैं बाज़ार गई थी, वहाँ बहुत भीड़ थी, लेकिन ताज़ी सब्ज़ियाँ मिल गईं।",
              "मुझे बारिश के मौसम में गरम-गरम पकौड़े और चाय बहुत पसंद है।",
              "बचपन में हम गाँव में आम के पेड़ों के नीचे खेलते थे, बहुत मज़ा आता था।",
              "छुट्टी के दिन हम दोस्तों के साथ फ़िल्म देखने जाते हैं, फिर चाय पीते हुए गपशप करते हैं।"]
HI_GOODBYE = "ठीक है, आज इतना ही, बहुत-बहुत धन्यवाद, फिर बात करेंगे।"

FIRST_GAP = 12.0       # greeting plays first (~6-8 s)
REPLY_GAP = 17.0       # bot waits ~1.5 s, then speaks ~6-10 s; the page keeps the mic closed while it plays
ANSWERS_PER_PHONE = 3


def room(sec):
    n = int(sec * 16000)
    return struct.pack(f"<{n}h", *(random.randint(-30, 30) for _ in range(n)))


async def main(n, langs):
    out = HERE / "audio"
    out.mkdir(exist_ok=True)
    for i in range(1, n + 1):
        random.seed(i)
        lang = langs[(i - 1) % len(langs)]
        voices, answers, bye = (HI_VOICES, HI_ANSWERS, HI_GOODBYE) if lang == "hi" else (L.VOICES, L.ANSWERS, L.GOODBYE)
        voice = voices[(i - 1) // len(langs) % len(voices)]
        lines = random.sample(answers, ANSWERS_PER_PHONE)
        pcm = bytearray(room(FIRST_GAP + random.uniform(0, 1.5)))
        for t in lines:
            pcm += await L.tts(t, voice) + room(REPLY_GAP + random.uniform(0, 2))
        pcm += await L.tts(bye, voice) + room(25)
        f = out / f"phone_{i}.wav"
        with wave.open(str(f), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(bytes(pcm))
        print(f"{f.name}: {lang} {voice}, {len(pcm) / 32000:.0f} s", flush=True)


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 4, (sys.argv[2] if len(sys.argv) > 2 else "bn").split(",")))
