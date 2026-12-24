"""Consolidated Bengali hours of the chatbot field recordings (all days), person's voice only.
Kept: >= 60 s of the person's voice AND Bengali by two independent checks with IndicCanary (not Whisper):
  1. language ID per 10 s stretch -> share of the time that is Bengali (bn + dialect labels)
  2. transcription (IndicCanary ASR, language chosen by the model itself) -> share of letters in Bengali script
A recording counts as Bengali when both shares are >= 0.5 (some Hindi/English mixed in is fine)."""
import sys, os, json, glob, re, datetime as dt
import numpy as np, torch
SNAP = glob.glob("/home/llm/Navneet/Ucharan_Combined/modelweights/hf/hub/models--spark-ux--indic-transcribe-core/snapshots/*/")[0]
sys.path.insert(0, SNAP)
sys.path.insert(0, "/home/llm/Navneet/Ucharan_Combined/services/language-check")
from indic_transcribe import IndicTranscribe
import server
OUT = "/home/llm/Navneet/chatbot_store/interview/out"
IST = dt.timedelta(hours=5, minutes=30)
asr = IndicTranscribe.from_pretrained(SNAP, device="cuda:1")
BN = server.BENGALI_LABELS
RES = "/home/llm/Navneet/chatbot_store/field_tools/results/bengali_count_20261214.jsonl"   # rows already here are skipped
done = {}                                                # sid -> speech seconds when it was counted
if os.path.exists(RES):
    for l in open(RES):
        r = json.loads(l)
        done[r["sid"]] = r.get("speech_s")             # 17 Dec: a CONTINUED recording grows: counted again (the
                                                       # newest row for a sid is the one that counts)
dirs = sorted(glob.glob(f"{OUT}/old_recordings_until_2026-12-07/sessions/*") + glob.glob(f"{OUT}/sessions/*")
              + glob.glob(f"{OUT}/sessions_hindi/*"))
for d in dirs:
    sid = os.path.basename(d)
    if not os.path.isfile(f"{d}/session.json") or not os.path.isfile(f"{d}/person_16k.wav"):
        continue
    j = json.load(open(f"{d}/session.json"))
    sp = j.get("real_speech_seconds") or 0
    if sid in done and done[sid] == sp:
        continue
    st = dt.datetime.strptime(j["started"], "%Y-%m-%d %H:%M:%S") + IST
    row = {"sid": sid, "folder": "hindi" if "sessions_hindi" in d else ("archive" if "old_recordings" in d else "bengali"),
           "date_ist": st.strftime("%Y-%m-%d %H:%M"), "speech_s": sp}
    if sp >= 60:
        pcm = server.decode(f"{d}/person_16k.wav")
        sr = 16000
        lid_bn = lid_all = 0.0
        texts = []
        for a in range(0, len(pcm), 20 * sr):            # 20 s pieces: ID + transcript
            piece = pcm[a:a + 20 * sr]
            if len(piece) < sr:
                continue
            sec = len(piece) / sr
            probs = dict(asr.identify(piece, topk=10))
            best = max(probs.items(), key=lambda kv: kv[1])[0]
            lid_all += sec
            lid_bn += sec if best in BN else 0
            try:
                texts.append(asr.transcribe(piece))
            except Exception as e:
                texts.append("")
        text = " ".join(t if isinstance(t, str) else str(t) for t in texts)
        bn_letters = len(re.findall(r"[ঀ-৿]", text))
        letters = bn_letters + len(re.findall(r"[ऀ-ॿ]", text)) + len(re.findall(r"[A-Za-z]", text))
        row.update(lid_bengali_share=round(lid_bn / lid_all, 3) if lid_all else 0,
                   script_bengali_share=round(bn_letters / letters, 3) if letters else 0,
                   transcript_start=text[:160])
        row["bengali"] = row["lid_bengali_share"] >= 0.5 and row["script_bengali_share"] >= 0.5
    with open(RES, "a") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(sid, row.get("bengali"), row.get("lid_bengali_share"), row.get("script_bengali_share"), flush=True)
print("DONE", flush=True)
