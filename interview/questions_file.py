"""
Custom mode: the questions come from a .txt file (24 Dec).  Flag: CHATBOT_QUESTIONS_FILE=1 (off by default: the question
box stays).  Works only together with CHATBOT_CUSTOM=1.

    parse(raw bytes, file name, max_questions, max_chars)  ->  ["question 1", "question 2", ...]   or BadFile(code)

One question per line.  Blank lines, extra spaces, lines without any letter or digit ("-----") and a leading number or
bullet ("1.", "2)", "Q3:", "४.", "-") are removed.  Nothing is ever cut silently: too much of anything = a clear message.
Reads UTF-8 and UTF-16 (Notepad's "Unicode") with the line ends of Windows, Mac and phones.
The file itself is not kept, and neither its name nor its words are logged.
"""
import os, re, unicodedata

MAX_BYTES = 64 * 1024
LINE_END = re.compile("\r\n|[\n\r\x0b\x0c\x85\u2028\u2029]")
INVISIBLE = re.compile("[\ufeff\u200b\u200e\u200f\u202a-\u202e\u2060\u2066-\u2069\u00ad]")   # NOT U+200C / U+200D: Hindi needs them
BULLET = re.compile(r"(?:[*•·▪■◦‣●○►➤✓–—]|-(?!\d))\s*")
NUMBER = re.compile(r"[(\[]?(?:Q(?:uestion)?|सवाल|प्रश्न)?\s*\d{1,3}\s*(?:[.:।](?!\d)|[)\]][.:]?|[-–—](?=\s))\s*", re.I)   # not "2.5", "10:30", "10-year"

MESSAGES = {
    "en": {"type": "Please choose a plain text file whose name ends in .txt.",
           "large": "This file is too large (at most {kb} KB). Please keep only the questions in it.",
           "unreadable": "We could not read the text in this file. Please save it again as plain text (UTF-8) and try once more.",
           "empty": "We found no questions in this file. Please write one question on each line.",
           "many": "This file has {n} questions. The limit is {most}. Please remove some and try again.",
           "long": "Question {n} is too long (at most {most} letters). Please check that each question is on its own line."},
    "hi": {"type": "कृपया सादी टेक्स्ट फ़ाइल चुनें, जिसका नाम .txt पर ख़त्म होता हो।",
           "large": "यह फ़ाइल बहुत बड़ी है (ज़्यादा से ज़्यादा {kb} KB)। कृपया इसमें सिर्फ़ सवाल रखें।",
           "unreadable": "इस फ़ाइल का टेक्स्ट पढ़ा नहीं जा सका। कृपया इसे सादे टेक्स्ट (UTF-8) में फिर से सेव करें और दोबारा कोशिश करें।",
           "empty": "इस फ़ाइल में कोई सवाल नहीं मिला। कृपया हर लाइन में एक सवाल लिखें।",
           "many": "इस फ़ाइल में {n} सवाल हैं। सीमा {most} है। कृपया कुछ सवाल हटाकर फिर कोशिश करें।",
           "long": "सवाल {n} बहुत लंबा है (ज़्यादा से ज़्यादा {most} अक्षर)। कृपया देख लें कि हर सवाल अलग लाइन में हो।"}}
STATUS = {"type": 415, "large": 413}                     # the rest: 400


class BadFile(Exception):
    def __init__(self, code, **values):
        super().__init__(code)
        self.code, self.values, self.status = code, values, STATUS.get(code, 400)

    def message(self, lang):
        return MESSAGES.get(lang, MESSAGES["en"])[self.code].format(kb=MAX_BYTES // 1024, **self.values)


def enabled():
    return os.environ.get("CHATBOT_QUESTIONS_FILE") == "1"


def decode(raw):
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        kind = "utf-16"
    elif b"\0" in raw[:4000]:                            # UTF-16 without its mark: the zeros tell which half comes first
        kind = "utf-16-le" if raw[1:4000:2].count(0) >= raw[0:4000:2].count(0) else "utf-16-be"
    else:
        kind = "utf-8-sig"
    try:
        text = raw.decode(kind)
    except UnicodeDecodeError:
        raise BadFile("unreadable")
    text = INVISIBLE.sub("", text)
    # a picture, a Word file ... with the name .txt: control characters, or characters no text uses
    if any(c == "\ufffd" or unicodedata.category(c) in ("Cc", "Co", "Cs") for c in text if c not in "\t\n\r\x0b\x0c\x85"):
        raise BadFile("unreadable")
    return text


def clean(line):
    line, left = " ".join(line.split()), [BULLET, NUMBER]
    while True:                                          # at most one bullet and one number, in any order: "- 1. What ..."
        hit = next(((p, m) for p in left if (m := p.match(line))), None)
        if hit is None:
            return line if any(c.isalnum() for c in line) else ""
        left.remove(hit[0])
        line = line[hit[1].end():]


def parse(raw, name, max_questions, max_chars):
    if not str(name or "").strip().lower().endswith(".txt") or raw.lstrip()[:5] in (b"{\\rtf", b"%PDF-"):
        raise BadFile("type")                            # TextEdit on a Mac: an RTF file that was only renamed
    if len(raw) > MAX_BYTES:
        raise BadFile("large")
    questions = [q for q in map(clean, LINE_END.split(decode(raw))) if q]
    if not questions:
        raise BadFile("empty")
    if len(questions) > max_questions:
        raise BadFile("many", n=len(questions), most=max_questions)
    for i, q in enumerate(questions):
        if len(q) > max_chars:
            raise BadFile("long", n=i + 1, most=max_chars)
    return questions
