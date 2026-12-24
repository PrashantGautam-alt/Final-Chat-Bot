"""
Voice clips for the human-like test (human.mjs): each answer is built the way people really talk - fillers, thinking
pauses in the middle of a sentence, long stories, quiet voices with a fan, phone-quality sound.  FICTIONAL content.

  field_tools/.venv/bin/python field_tools/human_test/make_clips.py      # -> human_test/clips/*.pcm + clips.json
"""
import asyncio, json, math, random, struct, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import load_test as L                                   # tts() with a disk cache

BN = ["bn-IN-TanishaaNeural", "bn-IN-BashkarNeural"]
HI = ["hi-IN-SwaraNeural", "hi-IN-MadhurNeural"]
OUT = HERE / "clips"


def sil(s):
    return b"\x00\x00" * int(s * 16000)


def samples(pcm):
    return list(struct.unpack(f"<{len(pcm) // 2}h", pcm))


def pack(x):
    return struct.pack(f"<{len(x)}h", *(max(-32767, min(32767, int(v))) for v in x))


def gain(pcm, g):
    return pack([v * g for v in samples(pcm)])


def fan(seconds, level=900, seed=1):
    """Steady fan / traffic hum: low-passed noise plus a 120 Hz hum."""
    rnd = random.Random(seed)
    n, y, out = int(seconds * 16000), 0.0, []
    for i in range(n):
        y = 0.97 * y + 0.03 * rnd.uniform(-1, 1)
        out.append(level * (6 * y + 0.25 * math.sin(2 * math.pi * 120 * i / 16000)))
    return out


def phone_quality(pcm):
    """Cheap phone line: 300-3400 Hz band, 8 kHz, a little clipping (ffmpeg)."""
    p = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "s16le", "-ar", "16000", "-ac", "1", "-i", "-",
                        "-af", "highpass=f=300,lowpass=f=3400,aresample=8000,volume=1.6,alimiter=limit=0.6,aresample=16000",
                        "-f", "s16le", "-ar", "16000", "-ac", "1", "-"], input=pcm, capture_output=True, check=True)
    return p.stdout


async def say(parts, voice):
    """parts: text pieces and pause seconds (float).  Returns (pcm, voiced seconds)."""
    pcm, voiced = bytearray(), 0.0
    for p in parts:
        if isinstance(p, (int, float)):
            pcm += sil(p)
        else:
            a = await (L.tts(p[0], p[1]) if isinstance(p, tuple) else L.tts(p, voice))   # (text, other voice)
            pcm += a
            voiced += len(a) / 32000
    return bytes(pcm), voiced


# answers per scenario: list of parts (text / pause seconds)
SCRIPTS = {
    "hesitant": (BN[0], [
        ["উম্‌...", 1.2, "আজ সকালে আমি", 2.8, "মানে, বাজারে গিয়েছিলাম, মাছ কিনতে।"],
        ["হ্যাঁ, আমার মা খুব ভালো রান্না করেন।", 3.0, "বিশেষ করে... ইলিশ মাছের ঝোল।"],
        ["আসলে", 2.5, "ছোটবেলায় আমরা পুকুরে সাঁতার কাটতাম,", 2.2, "খুব মজা হতো।"],
        ["আচ্ছা, আজ এখানেই থাক, অনেক ধন্যবাদ, পরে কথা হবে।"],
    ]),
    "storyteller": (BN[1], [
        ["গত বছর পুজোর সময় আমরা সবাই মিলে মামার বাড়ি গিয়েছিলাম।", 0.7,
         "ট্রেনে প্রায় আট ঘণ্টা লেগেছিল, জানালার পাশে বসে মাঠ আর নদী দেখতে দেখতে যাচ্ছিলাম।", 0.6,
         "মামার বাড়িতে পৌঁছে দেখি সবাই আমাদের জন্য অপেক্ষা করছে, দিদিমা নারকেল নাড়ু বানিয়ে রেখেছিলেন।", 0.8,
         "সন্ধ্যায় আমরা প্যান্ডেলে ঘুরতে গেলাম, ঢাকের আওয়াজ, আলো, ভিড়, সব মিলিয়ে দারুণ পরিবেশ।", 0.6,
         "আমার ছোট ভাই একটা বেলুন কিনেছিল, সেটা হাওয়ায় উড়ে গেল, ও খুব কাঁদছিল, তারপর মামা আরেকটা কিনে দিলেন।", 0.7,
         "নবমীর দিন বাড়িতে খিচুড়ি আর লাবড়া হয়েছিল, আমরা সবাই উঠোনে বসে একসাথে খেয়েছিলাম।", 0.6,
         "দশমীতে সিঁদুর খেলা দেখলাম, তারপর প্রতিমা বিসর্জনের সময় সবার মন একটু খারাপ হয়ে গেল।"],
        ["হ্যাঁ, আবার যাওয়ার ইচ্ছে আছে।"],
        ["আচ্ছা, আজ এখানেই থাক, অনেক ধন্যবাদ, পরে কথা হবে।"],
    ]),
    "quiet_fan": (BN[0], [
        ["আমি একটা ছোট দোকানে কাজ করি, সকাল দশটা থেকে সন্ধ্যা সাতটা পর্যন্ত।"],
        ["ছুটির দিনে বাড়িতে থাকি, টিভি দেখি আর ঘুমাই।"],
        ["আমার প্রিয় খাবার ভাত, ডাল আর আলু ভাজা।"],
        ["আচ্ছা, আজ এখানেই থাক, অনেক ধন্যবাদ, পরে কথা হবে।"],
    ]),
    "talk_over": (BN[1], [
        ["আমি রোজ সকালে হাঁটতে যাই, পার্কে অনেক লোক থাকে।"],
        ["না না, আমি বলছিলাম যে হাঁটার পরে চা খাই।"],
        ["আমার বন্ধুরাও আসে মাঝে মাঝে, গল্প হয়।"],
        ["আচ্ছা, আজ এখানেই থাক, অনেক ধন্যবাদ, পরে কথা হবে।"],
    ]),
    "done_button": (BN[0], [
        ["আমার বাড়ি নদীর ধারে, বিকেলে নদীর পাড়ে বসে থাকতে ভালো লাগে।"],
        ["বর্ষাকালে নদীতে অনেক জল হয়, নৌকা চলে।"],
        ["আমি মাছ ধরতেও ভালোবাসি।"],
    ]),
    "silent_then_talk": (BN[1], [
        ["আমি একটু ভাবছিলাম। আমার প্রিয় উৎসব হলো দুর্গাপুজো।"],
        ["নতুন জামা পরি, ঠাকুর দেখতে যাই।"],
        ["আচ্ছা, আজ এখানেই থাক, অনেক ধন্যবাদ, পরে কথা হবে।"],
    ]),
    "screen_lock": (BN[0], [
        ["আমি একটা স্কুলে পড়াই, বাচ্চাদের অঙ্ক শেখাই।"],
        ["বাচ্চারা খুব দুষ্টু, কিন্তু খুব মিষ্টি।"],
        ["ছুটিতে আমি গল্পের বই পড়ি।"],
        ["আচ্ছা, আজ এখানেই থাক, অনেক ধন্যবাদ, পরে কথা হবে।"],
    ]),
    "network_drop": (BN[1], [
        ["আমি কলকাতায় থাকি, এখানে খুব ভিড়, কিন্তু আমার ভালো লাগে।"],
        ["ট্রামে চড়তে আমার খুব ভালো লাগে।"],
        ["রাস্তার ফুচকা আমার সবচেয়ে প্রিয়।"],
    ]),
    "hindi_mixed": (HI[0], [
        ["मैं ऑफिस में काम करती हूँ, बहुत busy schedule रहता है।"],
        ["weekend पर मैं family के साथ बाहर खाना खाने जाती हूँ।"],
        [("আমার মা বাঙালি, তাই আমি একটু বাংলাও বলি।", BN[0])],
        ["ठीक है, आज इतना ही, बहुत-बहुत धन्यवाद, फिर बात करेंगे।"],
    ]),
    "phone_codec": (BN[0], [
        ["আমি গ্রামে থাকি, আমাদের ধানের জমি আছে।"],
        ["সকালে উঠে মাঠে যাই, দুপুরে বাড়ি ফিরে খাই।"],
        ["সন্ধ্যায় সবাই মিলে চায়ের দোকানে গল্প করি।"],
        ["আচ্ছা, আজ এখানেই থাক, অনেক ধন্যবাদ, পরে কথা হবে।"],
    ]),
}


async def main():
    OUT.mkdir(exist_ok=True)
    meta = {}
    for name, (voice, answers) in SCRIPTS.items():
        meta[name] = {"voice": voice, "answers": []}
        for k, parts in enumerate(answers):
            pcm, voiced = await say(parts, voice)
            if name == "quiet_fan":                     # far from the phone: quiet voice, fan in the room
                pcm = gain(pcm, 0.28)
            if name == "phone_codec":
                pcm = phone_quality(pcm)
            f = OUT / f"{name}_{k}.pcm"
            f.write_bytes(pcm)
            meta[name]["answers"].append({"file": f.name, "seconds": round(len(pcm) / 32000, 2), "voiced": round(voiced, 2),
                                          "text": " ".join(p if isinstance(p, str) else p[0] for p in parts if not isinstance(p, (int, float)))})
        print(name, [a["seconds"] for a in meta[name]["answers"]], flush=True)
    (OUT / "fan.pcm").write_bytes(pack(fan(30)))       # looped under the quiet_fan conversation
    (OUT / "clips.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
