"""
15 Dec: store the bot's own voice for the "Change topic" lead-in lines (played at once when the button is pressed).
Gemini Live says each line once; the audio is kept only if it said the line word for word (same rule as the
greeting: overlap >= 0.8 both ways).  Writes interview/out/audio_cache/<hash>.pcm (24 kHz mono 16-bit).
  .venv/bin/python field_tools/make_lead_audio.py [--out <server>/interview/out]   (default: this checkout)
"""
import argparse, asyncio, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import interview.session as S                           # noqa: E402
from interview.run_interview import load_key            # noqa: E402
from interview.handsfree import HandsFree, CHANGE_LEAD, CHANGE_LEAD_HI, SAY_NOW_NOTE   # noqa: E402
from interview.session import overlap                   # noqa: E402


async def make(key, lang, line, tries=3):
    for attempt in range(tries):
        got = {"audio": bytearray(), "said": None}
        done = asyncio.Event()

        async def out_audio(tid, pcm):
            if tid == got.get("tid"):
                got["audio"].extend(pcm)

        async def out_json(m):
            if m.get("type") == "bot_line" and m.get("label") == "lead":
                got["said"] = m.get("said") or ""
                done.set()

        hf = HandsFree(key, out_audio, out_json, lang=lang, record=False)
        await hf.__aenter__()
        try:
            hf.reader = asyncio.create_task(hf._read_loop())
            hf.t_start = __import__("time").monotonic()
            got["tid"] = hf.seq                         # the forced turn gets the next id
            hf.forced = ("Say what the system note asked (lead).", "lead")
            await hf._send_text(SAY_NOW_NOTE.format(line=line).replace("Bengali", "Hindi" if lang == "hi" else "Bengali"),
                                turn_complete=True)
            try:
                await asyncio.wait_for(done.wait(), 30)
            except asyncio.TimeoutError:
                pass
        finally:
            await hf.__aexit__(None, None, None)
        said = got["said"] or ""
        ok = said and got["audio"] and overlap(line, said) >= 0.8 and overlap(said, line) >= 0.8
        print(f"{lang} try {attempt + 1}: said={said!r} audio={len(got['audio']) / 48000:.1f}s ok={bool(ok)}")
        if ok:
            return bytes(got["audio"])
    return None


async def main(a):
    if a.out:
        S.AUDIO_CACHE_DIR = Path(a.out) / "audio_cache"
    S.AUDIO_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    key = load_key()
    for lang, line in (("bn", CHANGE_LEAD), ("hi", CHANGE_LEAD_HI)):
        f = S._cache_file(S.LIVE_MODEL, "lead|" + line)
        f = S.AUDIO_CACHE_DIR / f.name
        if f.exists() and not a.force:
            print(lang, "already stored:", f)
            continue
        audio = await make(key, lang, line)
        if audio:
            f.write_bytes(audio)
            print(lang, "stored:", f)
        else:
            print(lang, "NOT stored (Gemini did not say it word for word)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    ap.add_argument("--force", action="store_true")
    asyncio.run(main(ap.parse_args()))
