"""Unit tests for the translation checks, the glossary rules and the
recorded HeyGen language data. No workspace, no HeyGen."""
from __future__ import annotations

import pytest

from gvlib import glossary as gl
from gvlib import langsupport
from gvlib import translation as tr

TK = tr.TRANSLATABLE["lesson"]


def gloss(terms=(), dnt=("TheGradVault",)):
    return {"do_not_translate": list(dnt), "terms": list(terms)}


def term(tid, en, state="approved", text=None, variants=(), proposed=None):
    appr = {"text": text, "variants": list(variants)} if state == "approved" and text else None
    return {"id": tid, "term": en, "state": state, "approved": appr,
            "proposed": proposed and {"text": proposed, "variants": []}, "lessons": []}


# ---------------------------------------------------------------- parity

def test_parity_passes_when_only_wording_changes():
    en = {"id": "L-1", "title": "Why it matters", "sections": [{"id": "s1", "heading": "Fit", "claims": ["C1"]}]}
    fr = {"id": "L-1", "title": "Pourquoi c'est important", "sections": [{"id": "s1", "heading": "Adéquation",
                                                                          "claims": ["C1"]}]}
    errs, pairs = tr.parity(en, fr, TK)
    assert errs == []
    assert ("title", "Why it matters", "Pourquoi c'est important") in pairs
    assert ("sections[s1].heading", "Fit", "Adéquation") in pairs


@pytest.mark.parametrize("change,needle", [
    (lambda d: d["sections"][0].__setitem__("claims", ["C2"]), "must stay"),
    (lambda d: d["sections"].append({"id": "s2", "heading": "x", "claims": []}), "must have 1 item"),
    (lambda d: d.__setitem__("extra", "x"), "a translation adds nothing"),
    (lambda d: d["sections"][0].pop("claims"), "missing (the source has it)"),
    (lambda d: d.__setitem__("title", ""), "needs translated text"),
    (lambda d: d.__setitem__("id", "L-2"), "must stay 'L-1'"),
])
def test_parity_refuses_structure_changes(change, needle):
    en = {"id": "L-1", "title": "Why it matters", "sections": [{"id": "s1", "heading": "Fit", "claims": ["C1"]}]}
    fr = {"id": "L-1", "title": "Pourquoi", "sections": [{"id": "s1", "heading": "Adéquation", "claims": ["C1"]}]}
    change(fr)
    errs, _ = tr.parity(en, fr, TK)
    assert any(needle in e for e in errs), errs


def test_parity_keeps_verbatim_quotes_in_the_source_language():
    """A source quote is not a translatable key: changing it breaks traceability."""
    en = {"claims": [{"id": "C1", "text": "Committees judge fit.", "quote": "they judge fit"}]}
    fr = {"claims": [{"id": "C1", "text": "Les comités jugent l'adéquation.", "quote": "ils jugent"}]}
    errs, _ = tr.parity(en, fr, TK)
    assert any("claims[C1].quote" in e for e in errs)
    fr["claims"][0]["quote"] = "they judge fit"
    assert tr.parity(en, fr, TK)[0] == []


def test_parity_ignores_top_level_fields_the_tool_sets():
    en = {"id": "L-1", "title": "A", "version": 1, "status": "approved"}
    fr = {"id": "L-1", "title": "B", "language": "fr", "translated_from": {"version": 1}, "revision": 2}
    assert tr.parity(en, fr, TK)[0] == []


def test_list_keys_use_ids_in_paths():
    en = {"scenes": [{"id": "SC01", "narration": "Hello there."}]}
    fr = {"scenes": [{"id": "SC01", "narration": ""}]}
    errs, _ = tr.parity(en, fr, tr.TRANSLATABLE["storyboard"])
    assert errs == ["scenes[SC01].narration: needs translated text"]


# ---------------------------------------------------------------- text checks

def test_numbers_must_survive():
    errs, _, _ = tr.text_checks([("p", "Name 2 or 3 professors.", "Nommez deux ou trois professeurs.")],
                                "fr", gloss(), "lesson")
    assert any("number(s) 2, 3 missing" in e for e in errs)
    errs, _, _ = tr.text_checks([("p", "Name 2 or 3 professors.", "Nommez 2 ou 3 professeurs.")],
                                "fr", gloss(), "lesson")
    assert errs == []


def test_decimal_comma_counts_as_the_same_number():
    errs, warns, _ = tr.text_checks([("p", "It takes 1.5 hours to draft it.", "Il faut 1,5 heure pour la rédiger.")],
                                    "fr", gloss(), "lesson")
    assert errs == [] and not any("number" in w for w in warns)


@pytest.mark.parametrize("en,tx,ok", [
    ("It takes 1.5 hours.", "Il faut 15 heures.", False),          # a lost decimal point is a changed number
    ("It takes 1.5 hours.", "Il faut 1,5 heure.", True),
    ("It takes 1.5 hours.", "Il faut 1,25 heure.", False),
    ("About 1,000 students apply.", "Environ 1\u00a0000 étudiants postulent.", True),   # thousands with a space
    ("About 1,000 students apply.", "Etwa 1.000 Studierende bewerben sich.", True),
    ("About 1,000 students apply.", "Environ 1 étudiant postule.", False),
    ("Apply by 2027 with 10 pages.", "قدّم قبل ٢٠٢٧ مع ١٠ صفحات.", True),             # Arabic-Indic digits
    ("Apply by 2027.", "تا ۲۰۲۷ اقدام کنید.", True),                                  # Persian digits
    ("It costs 3.50 dollars.", "Cuesta 3,5 dólares.", True),
])
def test_numbers_match_by_value(en, tx, ok):
    errs, _, _ = tr.text_checks([("p", en, tx)], "fr", gloss(), "lesson")
    assert (not any("number" in e for e in errs)) is ok, errs


def test_changed_counts_in_words_are_warned():
    _, warns, _ = tr.text_checks([("p", "Name three professors.", "Nommez deux professeurs.")], "fr", gloss(), "lesson")
    assert any("counts differ" in w for w in warns)
    _, warns, _ = tr.text_checks([("p", "Name three professors.", "Nommez trois professeurs.")], "fr", gloss(),
                                 "lesson")
    assert not any("counts differ" in w for w in warns)
    _, warns, _ = tr.text_checks([("p", "Name three professors.", "Nombra tres profesores.")], "es", gloss(), "lesson")
    assert not any("counts differ" in w for w in warns)


def test_text_that_reads_as_english_is_caught():
    en = ["Why you, why this program and why now.", "Committees read for fit and for evidence.",
          "Name the professors whose work you want to join.", "Close with what you will do in the program.",
          "Show the work you have done, not what you are."]
    english = [(f"p{i}", t, "[yo] " + t) for i, t in enumerate(en)]
    errs, _, _ = tr.text_checks(english, "yo", gloss(), "lesson")
    assert any("read as English" in e for e in errs), errs
    one = [english[0]] + [(f"q{i}", t, "Ọ̀rọ̀ àpẹẹrẹ Yorùbá kan nìkan fún ìdánwò.") for i, t in enumerate(en[1:])]
    errs, warns, _ = tr.text_checks(one, "yo", gloss(), "lesson")
    assert not any("English" in e for e in errs) and any("reads as English" in w for w in warns)
    fr = [(f"p{i}", t, x) for i, (t, x) in enumerate(zip(en, [
        "Pourquoi vous, pourquoi ce programme et pourquoi maintenant.",
        "Les comités lisent pour l'adéquation et pour les preuves.",
        "Nommez les professeurs dont vous voulez rejoindre le travail.",
        "Terminez par ce que vous ferez dans le programme.",
        "Montrez le travail que vous avez fait, pas ce que vous êtes."]))]
    errs, warns, _ = tr.text_checks(fr, "fr", gloss(), "lesson")
    assert errs == [] and not any("English" in w for w in warns)


def test_do_not_translate_names_stay_exact():
    errs, _, _ = tr.text_checks([("p", "Welcome to TheGradVault lessons.", "Bienvenue au Coffre des diplômés.")],
                                "fr", gloss(), "lesson")
    assert any("keep 'TheGradVault'" in e for e in errs)


def test_approved_glossary_term_is_enforced_with_variants():
    t = term("T001", "statement of purpose", text="lettre de motivation", variants=["déclaration d'intention"])
    errs, _, stats = tr.text_checks([("p", "Your statement of purpose matters.", "Votre exposé compte beaucoup.")],
                                    "fr", gloss([t]), "lesson")
    assert any("approved 'lettre de motivation'" in e for e in errs)
    assert stats["glossary_terms_used"] == {"T001": "approved"}
    ok, _, _ = tr.text_checks([("p", "Your statement of purpose matters.",
                                "Votre déclaration d'intention compte beaucoup.")], "fr", gloss([t]), "lesson")
    assert ok == []


def test_glossary_term_matches_whole_words_only():
    t = term("T002", "fit", text="adéquation")
    errs, _, stats = tr.text_checks([("p", "Write a fitting conclusion now.", "Écrivez une conclusion adaptée.")],
                                    "fr", gloss([t]), "lesson")
    assert errs == [] and stats["glossary_terms_used"] == {}


def test_glossary_terms_match_whole_words_whatever_the_encoding():
    t = term("T002", "fit", text="adéquation")
    errs, _, _ = tr.text_checks([("p", "Committees judge fit.", "Les comités jugent l'inadéquation.")], "fr",
                                gloss([t]), "lesson")
    assert any("approved 'adéquation'" in e for e in errs), "a longer word is not the term"
    for tx in ("Les comités jugent l'ade\u0301quation.", "Les comités jugent l’ADÉQUATION."):
        errs, _, _ = tr.text_checks([("p", "Committees judge fit.", tx)], "fr", gloss([t]), "lesson")
        assert errs == [], tx
    c = term("T003", "admissions committee", text="comité d'admission")
    errs, _, stats = tr.text_checks([("p", "The Admissions Committee reads it.", "Le comité d’admission le lit.")],
                                    "fr", gloss([c]), "lesson")
    assert errs == [] and stats["glossary_terms_used"] == {"T003": "approved"}


@pytest.mark.parametrize("state", ["changed-since-approval", "deleted-since-approval"])
def test_an_approved_term_stays_enforced_after_the_file_changes(state):
    t = term("T002", "fit", text="adéquation")
    t["state"] = state
    errs, warns, _ = tr.text_checks([("p", "Committees judge fit.", "Les comités jugent la cohérence.")], "fr",
                                    gloss([t]), "lesson")
    assert any("approved 'adéquation'" in e for e in errs)
    assert any("edited in the file since" in w for w in warns)


def test_proposed_term_only_warns():
    t = term("T002", "fit", state="proposed", proposed="adéquation")
    errs, warns, _ = tr.text_checks([("p", "Committees judge fit carefully.", "Les comités jugent la cohérence.")],
                                    "fr", gloss([t]), "lesson")
    assert errs == []
    assert any("proposed 'adéquation'" in w for w in warns)
    assert any("no approved fr translation yet" in w for w in warns)


def test_placeholders_and_bullet_markers_are_kept():
    errs, _, _ = tr.text_checks([("p", "{name}, line {a}", "{nom}, ligne {a}")], "fr", gloss(), "labels")
    assert any("placeholders" in e for e in errs)
    errs, _, _ = tr.text_checks([("p", "- Opening: a moment", "Ouverture : un moment")], "fr", gloss(), "lesson")
    assert any("leading '- '" in e for e in errs)


def test_untranslated_share_is_an_error_above_a_fifth():
    pairs = [(f"p{i}", f"This sentence number {i} is English.", f"This sentence number {i} is English.")
             for i in range(3)]
    pairs += [(f"q{i}", f"Another plain English sentence {i}.", f"Une autre phrase française {i}.") for i in range(3)]
    errs, _, _ = tr.text_checks(pairs, "fr", gloss(), "lesson")
    assert any("3 of 6 text fields are still in the source language" in e for e in errs)
    # one identical field out of six is only a warning (names, titles of works)
    pairs[1] = ("p1", pairs[1][1], "Phrase traduite 1.")
    pairs[2] = ("p2", pairs[2][1], "Phrase traduite 2.")
    errs, warns, _ = tr.text_checks(pairs, "fr", gloss(), "lesson")
    assert errs == [] and any("identical to the source" in w for w in warns)


def test_brand_only_strings_are_not_counted_as_untranslated():
    pairs = [(f"p{i}", "TheGradVault", "TheGradVault") for i in range(6)]
    errs, warns, _ = tr.text_checks(pairs, "fr", gloss(), "lesson")
    assert errs == [] and not any("identical" in w for w in warns)


def test_length_ratio_and_script_warnings():
    _, warns, _ = tr.text_checks([("p", "A reasonably long English sentence for the ratio check.", "Court.")],
                                 "fr", gloss(), "lesson")
    assert any("length" in w for w in warns)
    _, warns, _ = tr.text_checks([("p", "Committees judge fit carefully.", "Committees judge fit, in Latin letters.")],
                                 "ja", gloss(), "lesson")
    assert any("Japanese script" in w for w in warns)
    _, warns, _ = tr.text_checks([("p", "Committees judge fit carefully.", "委員会は適合性を慎重に判断します。")],
                                 "ja", gloss(), "lesson")
    assert not any("script" in w for w in warns)


def test_caption_cues_may_not_break_the_srt():
    cues = [{"n": 1, "text": "Une ligne\nDeux lignes"}, {"n": 2, "text": "a --> b"}, {"n": 3, "text": "a\n\nb"},
            {"n": 4, "text": "fin\n"}]
    probs = tr.cue_problems(cues)
    assert not any(p.startswith("cue 1:") for p in probs)
    assert any(p.startswith("cue 2:") and "-->" in p for p in probs)
    assert any(p.startswith("cue 3:") and "blank line" in p for p in probs)
    assert any(p.startswith("cue 4:") for p in probs)


def test_caption_line_length_warning():
    _, warns, _ = tr.text_checks([("c", "Short line.", "Une ligne de sous-titre beaucoup trop longue pour l'écran")],
                                 "fr", gloss(), "captions")
    assert any("caption line of" in w for w in warns)


# ---------------------------------------------------------------- reviewers and glossary

@pytest.mark.parametrize("name", [
    "", " ", "x", "Claude", "claude", "AI", "assistant", "GPT-4", "gpt4o", "ChatGPT", "LLM", "machine",
    "${REVIEWER}", "Claude Opus", "Claude 3 Opus", "claude-3.5-sonnet", "Claude (Anthropic)", "machine translation",
    "Google Translate", "DeepL", "auto-translated", "Gemini", "Copilot", "OpenAI", "Bot", "MT", "TBD", "Reviewer",
    "user", "<your name>", "John Doe", "xxx", "n/a", "NA", "Demo Reviewer (synthetic test)",
    "\u0421laude",          # Cyrillic С: mixed writing systems
    "C\u200blaude",         # an invisible zero-width space
    "\uff23\uff4c\uff41\uff55\uff44\uff45",   # full-width letters
])
def test_assistant_engine_or_placeholder_is_never_a_reviewer(name):
    assert gl.reviewer_problem(name)


@pytest.mark.parametrize("name", ["Amina Bello", "Dr. Jean Dupont", "Claude Dubois", "Jean-Claude Mbeki",
                                  "Na Yeon-woo", "Adébáyọ̀ Ọlá", "山田 太郎", "محمد علي", "O'Brien",
                                  "Ada Synthetic (demo)"])
def test_named_people_are_reviewers(name):
    assert gl.reviewer_problem(name) is None


def test_reviewer_register_limits_who_may_approve_a_language():
    cfg = {"languages": {"default": "en", "enabled": ["en", "fr", "pt-BR"],
                         "reviewers": {"fr": ["Jean Dupont"], "pt": ["Ana Souza"]}}}
    assert "not on the fr reviewer register" in gl.reviewer_problem("Amina Bello", "fr", cfg)
    assert gl.reviewer_problem("  jean   DUPONT ", "fr", cfg) is None          # spacing and case
    assert gl.reviewer_problem("Ana Souza", "pt-BR", cfg) is None              # the base language's list
    assert gl.reviewer_problem("Jean Dupont", "pt-BR", cfg)
    assert gl.reviewer_problem("Amina Bello", "es", cfg) is None               # no register: any real name
    assert gl.reviewer_problem("Claude", "es", cfg)
    assert gl.clean_name("Ana\u200b  Souza") == "Ana Souza"


def test_register_names_are_checked_in_the_config():
    from gvlib import config

    cfg = config.deep_merge(config.DEFAULTS, {"languages": {"enabled": ["en", "fr"],
                                                            "reviewers": {"fr": ["Claude"], "en": ["Amy Lee"]}}})
    probs = "\n".join(config.problems(cfg))
    assert "languages.reviewers.fr" in probs and "not a fluent human reviewer" in probs
    assert "source language has no fluent review" in probs


def _cfg():
    return {"languages": {"default": "en", "enabled": ["en", "fr"]},
            "brand": {"name_written": "TheGradVault", "name_spoken": "The Grad Vault"}}


def test_glossary_problems():
    data = gl.empty(_cfg())
    assert "TheGradVault" in data["do_not_translate"]
    data["terms"] = [
        {"id": "T001", "term": "fit", "translations": {"fr": {"text": "adéquation"}}},
        {"id": "T001", "term": "Fit", "translations": {"en": {"text": "fit"}}},
        {"id": "T002", "term": "TheGradVault", "translations": {}},
    ]
    errs, warns = gl.problems(data, _cfg())
    joined = "\n".join(errs + warns)
    assert "duplicate term id T001" in joined
    assert "fit" in joined.lower() and "en" in joined   # duplicate term and a source-language translation
    assert "TheGradVault" in joined                     # a term that is also do-not-translate


def test_glossary_brand_missing_from_dnt_warns():
    data = gl.empty(_cfg())
    data["do_not_translate"] = []
    errs, warns = gl.problems(data, _cfg())
    assert errs == [] and any("TheGradVault" in w for w in warns)


# ---------------------------------------------------------------- recorded HeyGen language data

def test_language_data_is_dated_and_shaped():
    d = langsupport.data()
    assert d["checked"] == "2026-12-23"
    assert len(d["voice_engines"]["heygen_voice"]) == 39
    assert len(d["dubbing"]["available_on_current_plan"]) == 30
    assert len(d["dubbing"]["all_names"]) == 187


@pytest.mark.parametrize("lang,ok", [("fr", True), ("es", True), ("de", True), ("zh", True), ("pt-BR", True),
                                     ("yo", False), ("ha", False), ("ig", False), ("sw", False)])
def test_own_voice_support(lang, ok):
    assert langsupport.voice(lang)["supported"] is ok


def test_yoruba_lists_other_engines_only():
    v = langsupport.voice("yo")
    assert v["listed"] and not v["supported"] and set(v["other_engines"]) >= {"elevenlabs"}


def test_only_heygen_voice_is_the_users_own_voice():
    fr = langsupport.voice("fr")
    assert fr["own_voice"] and not fr["unverified"]
    yo = langsupport.voice("yo", "elevenlabs")
    assert yo["supported"] and not yo["own_voice"] and yo["unverified"]
    routes = " ".join(langsupport.summary("yo", "elevenlabs")["routes"])
    assert "NOT verified" in routes and "with your voice" not in routes
    assert langsupport.summary("ha")["unverified_engines"] == ["elevenlabs"]
    assert set(langsupport.summary("sw")["unverified_engines"]) == {"elevenlabs", "fish"}


def test_dubbing_lookup():
    assert langsupport.dubbing("fr")["on_plan"]
    yo = langsupport.dubbing("yo")
    assert not yo["on_plan"]
    unknown = langsupport.dubbing("xx", "Klingon (Qo'noS)")
    assert not unknown["known"] and not unknown["on_plan"]


def test_every_dubbing_name_belongs_to_a_language():
    names = langsupport.data()["dubbing"]["all_names"]
    assert all(langsupport.name_language(n) for n in names), [n for n in names if not langsupport.name_language(n)]


@pytest.mark.parametrize("lang,name,ok", [
    ("fr", "French", True), ("fr-CA", "French (Canada)", True), ("pt-BR", "Portuguese (Brazil)", True),
    ("zh", "Mandarin", True), ("zh-HK", "Chinese (Cantonese, Traditional)", True), ("nb", "Norwegian Bokmål (Norway)", True),
    ("yo", "French", False), ("es", "French", False), ("fil", "Filipino (Cebuano)", False), ("sw", "Swahili (Kenya)", True),
])
def test_a_dubbing_name_must_belong_to_the_language(lang, name, ok):
    assert langsupport.dubbing(lang, name)["matches"] is ok


def test_scripts_and_direction():
    assert langsupport.script_of("ar") == "Arabic" and "ar" in langsupport.RTL
    assert langsupport.script_of("ru") == "Cyrillic"
    assert langsupport.script_of("fr") == "Latin"
    assert langsupport.script_share("ru", "Привет, дорогой мир") == pytest.approx(1.0)
    assert langsupport.script_share("ru", "Hello there, dear world") == pytest.approx(0.0)
    assert langsupport.script_share("ru", "Привет") is None          # too few letters to judge


def test_summary_routes_for_an_unsupported_voice():
    s = langsupport.summary("yo")
    text = " ".join(s["routes"])
    assert "captions" in text and "your voice" not in text.lower().replace("not in your voice", "")


# ---------------------------------------------------------------- versions

def test_detect_kind_and_content_sha():
    assert tr.detect_kind({"cues": []}) == "captions"
    assert tr.detect_kind({"scenes": []}) == "storyboard"
    assert tr.detect_kind({"items": []}) == "assessment"
    assert tr.detect_kind({"sections": []}) == "lesson"
    with pytest.raises(tr.TranslationError):
        tr.detect_kind({"x": 1})
    a = {"title": "x", "version": 1, "status": "draft", "revision": 1}
    b = {"title": "x", "version": 1, "status": "approved", "revision": 3}
    assert tr.content_sha(a) == tr.content_sha(b)
    assert tr.content_sha(a) != tr.content_sha({**a, "title": "y"})


def test_latest_and_approved_record():
    recs = {"1.1": {"version": 1, "revision": 1, "status": "superseded"},
            "1.2": {"version": 1, "revision": 2, "status": "approved"},
            "1.3": {"version": 1, "revision": 3, "status": "draft"},
            "2.1": {"version": 2, "revision": 1, "status": "draft"}}
    assert tr.latest(recs)["revision"] == 1 and tr.latest(recs)["version"] == 2
    assert tr.latest(recs, "approved")["revision"] == 2
    assert tr.latest(recs, version=1)["revision"] == 3
    m = {"translations": {"lesson": {"L": {"fr": {"versions": recs}}}}}
    assert tr.approved_record(m, "lesson", "L", "fr")["revision"] == 2
    assert tr.approved_record(m, "lesson", "L", "es") is None


def test_require_language():
    cfg = _cfg()
    with pytest.raises(tr.TranslationError, match="source language"):
        tr.require_language(cfg, "en")
    with pytest.raises(tr.TranslationError, match="languages.enabled"):
        tr.require_language(cfg, "yo")
    tr.require_language(cfg, "fr")


# ---------------------------------------------------------------- placeholders in other languages

@pytest.mark.parametrize("text,lang,hit", [
    ("Revisa todo el borrador.", "es", False),        # Spanish "todo" = all
    ("TODO: add the example", "es", True),
    ("[TBD] fecha", "es", True),
    ("Lorem ipsum dolor", "fr", True),
    ("{{name}}", "fr", True),
    ("Check todo items", "en", True),
    ("todo", None, True),
])
def test_placeholder_rule_depends_on_the_language(text, lang, hit):
    from gvlib import lesson as ls

    assert bool(ls.placeholder(text, lang)) is hit


# ---------------------------------------------------------------- scripts the PDF engines can draw

def test_combining_marks_left_after_composition_need_libreoffice():
    from gvlib.pdf_render import simple_script

    assert simple_script("a\u0300 la carte")            # composes to à: reportlab draws it
    assert simple_script("Ọmọ ṣíṣe")                   # precomposed Yoruba letters
    assert not simple_script("ẹ̀kọ́")                    # tone mark on a dotted vowel: no precomposed form
    assert not simple_script("مرحبا")                  # Arabic needs shaping and right-to-left layout


def test_readback_ignores_how_accents_are_encoded():
    from gvlib.docqa import squash

    assert squash("Re\u0301sume\u0301") == squash("Résumé") == "resume"
    assert squash("ﬁt") == squash("fit")


def test_diagram_flow_runs_right_to_left_for_rtl_languages():
    from gvlib import diagrams

    d = {"id": "D1", "type": "process", "title": "x", "nodes": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}
    brand = {"primary": "#1F3A5F", "accent": "#F5E6C8", "text": "#222222", "muted": "#666666"}
    assert "rankdir=LR" in diagrams.dot_source(d, brand)
    assert "rankdir=RL" in diagrams.dot_source(d, brand, rtl=True)


# ---------------------------------------------------------------- narration length by script

def test_scripts_without_spaces_are_timed_by_characters():
    from gvlib import storyboard as sbm

    en = sbm.speech_seconds("Why you, why this program and why now.", 150)
    assert en == pytest.approx(8 / 150 * 60)
    zh = sbm.speech_seconds("为什么是你，为什么是这个项目，为什么是现在。", 150)
    assert 3.5 < zh < 5.0, zh                    # 18 characters at about 4.5 a second, not one "word"
    th = sbm.speech_seconds("ทำไมต้องเป็นคุณ ทำไมต้องเป็นโปรแกรมนี้", 150)
    assert 1.5 < th < 4.0, th
    ja = sbm.speech_seconds("なぜあなたなのか。", 150)
    assert ja == pytest.approx(8 / 6.0, rel=0.01)
    assert sbm.speech_seconds("为什么" * 10, 75) == pytest.approx(2 * sbm.speech_seconds("为什么" * 10, 150))
    sb = {"scenes": [{"narration": "为什么是你。" * 40, "visual": {"kind": "avatar"}}]}
    assert sbm.narration_seconds(sb, 144) > 30


def test_check_script_times_scripts_the_same_way(tmp_path):
    import json
    import subprocess
    import sys

    from conftest import VIDEO_SCRIPTS
    from gvlib import storyboard as sbm

    text = "为什么是你，为什么是这个项目，为什么是现在。" * 12
    f = tmp_path / "script.txt"
    f.write_text(text, encoding="utf-8")
    r = subprocess.run([sys.executable, str(VIDEO_SCRIPTS / "check_script.py"), str(f), "--wpm", "144",
                        "--max-seconds", "30", "--json"], capture_output=True, text=True)
    rep = json.loads(r.stdout)
    assert rep["est_seconds"] == round(sbm.speech_seconds(text, 144), 1)
    assert r.returncode == 1 and any("characters" in x for x in rep["fail"])
    sys.path.insert(0, str(VIDEO_SCRIPTS))
    import check_script

    assert [(p.pattern, r) for p, r in check_script.CHAR_RATES] == [(p.pattern, r) for p, r in sbm.CHAR_RATES]


# ---------------------------------------------------------------- diagram fallback

def test_diagram_fallback_refuses_letters_it_cannot_draw(tmp_path, monkeypatch):
    from gvlib import diagrams

    brand = {"primary": "#1F3A5F", "accent": "#F5E6C8", "text": "#222222", "muted": "#666666"}
    d = {"id": "D1", "type": "process", "title": "x", "nodes": [{"id": "a", "label": "写开头"}, {"id": "b", "label": "B"}]}
    monkeypatch.setattr(diagrams, "_system_font", lambda text: None)
    with pytest.raises(diagrams.DiagramError, match="Graphviz"):
        diagrams._pillow(d, brand, tmp_path / "x.png")


def test_diagram_fallback_wraps_long_labels_instead_of_cutting_them(tmp_path):
    from PIL import Image, ImageDraw, ImageFont

    from gvlib import diagrams

    label = "Name two or three professors whose recent work matches the research you plan to do there"
    font = ImageFont.load_default(size=30)
    lines = diagrams._wrap(ImageDraw.Draw(Image.new("RGB", (10, 10))), label, font, 840)
    assert len(lines) > 1 and " ".join(lines) == label
    brand = {"primary": "#1F3A5F", "accent": "#F5E6C8", "text": "#222222", "muted": "#666666"}
    short = {"id": "D1", "type": "process", "title": "x", "nodes": [{"id": "a", "label": "Short"}]}
    long_ = {"id": "D1", "type": "process", "title": "x", "nodes": [{"id": "a", "label": label}]}
    diagrams._pillow(short, brand, tmp_path / "s.png")
    diagrams._pillow(long_, brand, tmp_path / "l.png")
    assert diagrams.size(tmp_path / "l.png")[1] > diagrams.size(tmp_path / "s.png")[1]


# ---------------------------------------------------------------- revisions after an interrupted save

def test_a_leftover_revision_file_is_adopted_or_stepped_over(tmp_path):
    import json

    body = {"title": "x", "language": "fr"}
    sha = tr.content_sha(body)
    (tmp_path / "r2.json").write_text(json.dumps({**body, "version": 1, "revision": 2, "status": "draft"}))
    assert tr._free_revision(tmp_path, 1, sha) == (2, True, [])
    (tmp_path / "r3.json").write_text("{not json")
    assert tr._free_revision(tmp_path, 1, tr.content_sha({"title": "y"})) == (4, False, ["r2.json", "r3.json"])
