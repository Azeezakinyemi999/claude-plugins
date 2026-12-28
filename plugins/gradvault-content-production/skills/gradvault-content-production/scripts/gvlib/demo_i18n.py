"""Synthetic French and Spanish translations of the demo lesson L-01-01,
its assessment and storyboard, the interface labels and the glossary, for
`gv.py demo --stage translate` and the tests.

They stand in for what Claude would draft and a fluent reviewer would
approve. Like everything in demo.py they are SYNTHETIC test material, not
real guidance, and the reviewer recorded for them is a test name.
"""
from __future__ import annotations

import copy
from typing import Any, Dict

DEMO_REVIEWER = "Ada Synthetic (demo)"
DEMO_LANGUAGES = ("fr", "es")


def enable_languages(toml_text: str) -> str:
    """The demo's gradvault.toml: French, Spanish and Yoruba enabled, and a
    reviewer register naming the synthetic reviewer for French and Spanish
    (so only that name can approve them, as a real register would)."""
    import re

    text = re.sub(r'(?m)^enabled = \[[^\]]*\]', 'enabled = ["en", "fr", "es", "yo"]', toml_text, count=1)
    lines = "".join(f'{lang} = ["{DEMO_REVIEWER}"]\n' for lang in DEMO_LANGUAGES)
    if re.search(r"(?m)^\[languages\.reviewers\]\s*$", text):
        return re.sub(r"(?m)^\[languages\.reviewers\]\s*\n", lambda m: m.group(0) + lines, text, count=1)
    return text.rstrip("\n") + "\n\n[languages.reviewers]\n" + lines


GLOSSARY = {
    "statement of purpose": {"fr": ("lettre de motivation", ["lettres de motivation"]),
                             "es": ("declaración de propósito", ["declaraciones de propósito"])},
    "fit": {"fr": ("adéquation", []), "es": ("afinidad", [])},
    "admissions committee": {"fr": ("comité d'admission", ["comités d'admission"]),
                             "es": ("comité de admisiones", ["comités de admisiones"])},
    "generic praise": {"fr": ("éloge générique", ["éloges génériques"]),
                       "es": ("elogio genérico", ["elogios genéricos"])},
}

# English -> (French, Spanish)
_T = {
    # lesson L-01-01
    "What a statement of purpose is for": ("À quoi sert une lettre de motivation",
                                           "Para qué sirve una declaración de propósito"),
    "Prospective graduate students (synthetic)": ("Futurs étudiants de cycle supérieur (synthétique)",
                                                  "Futuros estudiantes de posgrado (sintético)"),
    "SYNTHETIC. A statement of purpose answers why you, why this program and why now. This lesson explains what "
    "committees look for and a four-part structure for writing one.":
        ("SYNTHÉTIQUE. Une lettre de motivation explique pourquoi vous, pourquoi ce programme et pourquoi maintenant. "
         "Cette leçon explique ce que recherchent les comités et propose une structure en quatre parties pour la "
         "rédiger.",
         "SINTÉTICO. Una declaración de propósito responde por qué usted, por qué este programa y por qué ahora. Esta "
         "lección explica qué buscan los comités y una estructura de cuatro partes para redactarla."),
    "Explain the three questions a statement of purpose answers.":
        ("Expliquer les trois questions auxquelles répond une lettre de motivation.",
         "Explicar las tres preguntas que responde una declaración de propósito."),
    "Outline a statement of purpose with an opening, fit, evidence and close.":
        ("Esquisser une lettre de motivation avec une ouverture, l'adéquation, des preuves et une conclusion.",
         "Esbozar una declaración de propósito con una apertura, la afinidad, evidencias y un cierre."),
    "Statement of purpose": ("Lettre de motivation", "Declaración de propósito"),
    "A document that answers why you, why this program and why now.":
        ("Un document qui répond à : pourquoi vous, pourquoi ce programme et pourquoi maintenant.",
         "Un documento que responde por qué usted, por qué este programa y por qué ahora."),
    "Fit": ("Adéquation", "Afinidad"),
    "How well your goals match the program's strengths.":
        ("Le degré de correspondance entre vos objectifs et les points forts du programme.",
         "Qué tan bien coinciden sus objetivos con las fortalezas del programa."),
    "What the statement is for": ("À quoi sert la lettre", "Para qué sirve la declaración"),
    "Why you?": ("Pourquoi vous ?", "¿Por qué usted?"),
    "Why this program?": ("Pourquoi ce programme ?", "¿Por qué este programa?"),
    "Why now?": ("Pourquoi maintenant ?", "¿Por qué ahora?"),
    "Committees judge fit: your goals and the program's strengths":
        ("Les comités jugent l'adéquation : vos objectifs et les points forts du programme",
         "Los comités juzgan la afinidad: sus objetivos y las fortalezas del programa"),
    "A statement of purpose answers three questions: why you, why this program, and why now.":
        ("Une lettre de motivation répond à trois questions : pourquoi vous, pourquoi ce programme et pourquoi "
         "maintenant.",
         "Una declaración de propósito responde tres preguntas: por qué usted, por qué este programa y por qué ahora."),
    "Committees use it to judge fit: how your goals line up with what the program does well.":
        ("Les comités s'en servent pour juger l'adéquation : vos objectifs face aux points forts du programme.",
         "Los comités la usan para juzgar la afinidad: cómo encajan sus objetivos con lo que el programa hace bien."),
    "A four-part structure": ("Une structure en quatre parties", "Una estructura de cuatro partes"),
    "Opening: a specific research moment": ("Ouverture : un moment de recherche précis",
                                            "Apertura: un momento de investigación concreto"),
    "Fit: two or three faculty, and how": ("Adéquation : deux ou trois professeurs, et comment",
                                           "Afinidad: dos o tres profesores, y cómo"),
    "Evidence: projects and results": ("Preuves : projets et résultats", "Evidencias: proyectos y resultados"),
    "Close: plans in and after the program": ("Conclusion : projets pendant et après le programme",
                                              "Cierre: planes durante y después del programa"),
    "Build it in four parts.": ("Construisez-la en quatre parties.", "Constrúyala en cuatro partes."),
    "- Opening: a specific moment that shaped your research question.":
        ("- Ouverture : un moment précis qui a façonné votre question de recherche.",
         "- Apertura: un momento concreto que dio forma a su pregunta de investigación."),
    "- Fit: two or three faculty whose work connects to your question, and how.":
        ("- Adéquation : deux ou trois professeurs dont les travaux rejoignent votre question, et comment.",
         "- Afinidad: dos o tres profesores cuyo trabajo se conecta con su pregunta, y cómo."),
    "- Evidence: the projects and results that show you can do the work.":
        ("- Preuves : les projets et les résultats qui montrent que vous pouvez faire ce travail.",
         "- Evidencias: los proyectos y resultados que muestran que puede hacer el trabajo."),
    "- Close: what you will do in the program and after it.":
        ("- Conclusion : ce que vous ferez pendant le programme et après.",
         "- Cierre: lo que hará durante el programa y después."),
    "Opening: before and after": ("Ouverture : avant et après", "Apertura: antes y después"),
    "Before: a childhood story about loving the subject.":
        ("Avant : un souvenir d'enfance sur l'amour de la matière.",
         "Antes: una historia de infancia sobre el amor por la materia."),
    "After: the specific moment that shaped your research question.":
        ("Après : le moment précis qui a façonné votre question de recherche.",
         "Después: el momento concreto que dio forma a su pregunta de investigación."),
    "Repeating the CV line by line.": ("Répéter le CV ligne par ligne.", "Repetir el CV línea por línea."),
    "Pick the evidence that supports your question.": ("Choisissez les preuves qui étayent votre question.",
                                                       "Elija las evidencias que respaldan su pregunta."),
    "Praising the university in general terms.": ("Faire l'éloge de l'université en termes généraux.",
                                                  "Elogiar a la universidad en términos generales."),
    "Name faculty and say how their work connects.": ("Nommez des professeurs et dites en quoi leurs travaux sont liés.",
                                                      "Nombre a profesores y diga cómo se conecta su trabajo."),
    "Passion without evidence.": ("De la passion sans preuves.", "Pasión sin evidencias."),
    "Show it with projects and results.": ("Montrez-la avec des projets et des résultats.",
                                           "Demuéstrela con proyectos y resultados."),
    "Keep it to about two pages unless the program says otherwise.":
        ("Limitez-la à environ deux pages, sauf indication contraire du programme.",
         "Manténgala en unas dos páginas, salvo que el programa indique otra cosa."),
    "Name two or three faculty and say how their work connects to yours.":
        ("Nommez deux ou trois professeurs et dites en quoi leurs travaux rejoignent les vôtres.",
         "Nombre a dos o tres profesores y diga cómo se conecta su trabajo con el suyo."),
    "A statement of purpose answers three questions: why you, why this program, why now.":
        ("Une lettre de motivation répond à trois questions : pourquoi vous, pourquoi ce programme, pourquoi "
         "maintenant.",
         "Una declaración de propósito responde tres preguntas: por qué usted, por qué este programa, por qué ahora."),
    "Committees read it to judge fit between the applicant's goals and the program's strengths.":
        ("Les comités la lisent pour juger l'adéquation entre les objectifs du candidat et les points forts du "
         "programme.",
         "Los comités la leen para juzgar la afinidad entre los objetivos del candidato y las fortalezas del "
         "programa."),
    "Open with a specific moment that shaped the research question, not a childhood story.":
        ("Commencer par un moment précis qui a façonné la question de recherche, pas par un souvenir d'enfance.",
         "Empezar con un momento concreto que dio forma a la pregunta de investigación, no con una historia de "
         "infancia."),
    "Name two or three faculty whose work connects to the question, and say how.":
        ("Nommer deux ou trois professeurs dont les travaux rejoignent la question, et dire comment.",
         "Nombrar a dos o tres profesores cuyo trabajo se conecta con la pregunta, y decir cómo."),
    "Close with plans in the program and after it.": ("Conclure avec ses projets pendant le programme et après.",
                                                      "Cerrar con los planes durante el programa y después."),
    "A four-part structure: opening, fit, evidence, close.":
        ("Une structure en quatre parties : ouverture, adéquation, preuves, conclusion.",
         "Una estructura de cuatro partes: apertura, afinidad, evidencias, cierre."),
    "Common mistakes: repeating the CV, generic praise of the university, passion without evidence.":
        ("Erreurs fréquentes : répéter le CV, l'éloge générique de l'université, la passion sans preuves.",
         "Errores frecuentes: repetir el CV, el elogio genérico de la universidad, la pasión sin evidencias."),
    "The Example University deadline is December 1, 2021.":
        ("La date limite de l'Example University est le 1er décembre 2021.",
         "La fecha límite de Example University es el 1 de diciembre de 2021."),
    "dated (2021) and time-sensitive in the source": ("daté (2021) et susceptible de changer dans la source",
                                                      "fechado (2021) y sujeto a cambios en la fuente"),
    "the current deadline from the official program page":
        ("la date limite actuelle, sur la page officielle du programme",
         "la fecha límite actual en la página oficial del programa"),
    "Synthetic test material, not real guidance.": ("Matériel de test synthétique, pas de vrais conseils.",
                                                    "Material de prueba sintético, no son consejos reales."),
    "Programs set their own length and prompts; their instructions come first.":
        ("Les programmes fixent leur propre longueur et leurs sujets ; leurs consignes priment.",
         "Los programas fijan su propia extensión y sus temas; sus instrucciones van primero."),
    "statement of purpose": ("lettre de motivation", "declaración de propósito"),
    "fit": ("adéquation", "afinidad"),
    "admissions committee": ("comité d'admission", "comité de admisiones"),
    "Four-part structure": ("Structure en quatre parties", "Estructura de cuatro partes"),
    "Opening": ("Ouverture", "Apertura"),
    "a specific research moment": ("un moment de recherche précis", "un momento de investigación concreto"),
    "faculty and resources": ("professeurs et ressources", "profesores y recursos"),
    "Evidence": ("Preuves", "Evidencias"),
    "projects and results": ("projets et résultats", "proyectos y resultados"),
    "Close": ("Conclusion", "Cierre"),
    "plans in and after the program": ("projets pendant et après le programme",
                                       "planes durante y después del programa"),
    "How long should it be?": ("Quelle longueur doit-elle avoir ?", "¿Qué extensión debe tener?"),
    "About two pages, unless the program says otherwise.":
        ("Environ deux pages, sauf indication contraire du programme.",
         "Unas dos páginas, salvo que el programa indique otra cosa."),
    "Staring at a blank page?": ("Vous avez du mal à commencer ?",
                                            "¿No sabe cómo empezar?"),
    "Open with a specific moment, not a childhood story.":
        ("Commencez par un moment précis, pas par un souvenir d'enfance.",
         "Empiece con un momento concreto, no con una historia de infancia."),
    "Outline your four parts before you write a full draft.":
        ("Esquissez vos quatre parties avant d'écrire un brouillon complet.",
         "Esboce sus cuatro partes antes de escribir un borrador completo."),
    # assessment
    "What a statement of purpose is for: check your understanding":
        ("À quoi sert une lettre de motivation : vérifiez votre compréhension",
         "Para qué sirve una declaración de propósito: compruebe lo que ha entendido"),
    "SYNTHETIC. Answer every question. The answer key is a separate file.":
        ("SYNTHÉTIQUE. Répondez à toutes les questions. Le corrigé est un fichier séparé.",
         "SINTÉTICO. Responda todas las preguntas. La clave de respuestas es un archivo aparte."),
    "Which three questions does a statement of purpose answer?":
        ("À quelles trois questions répond une lettre de motivation ?",
         "¿Qué tres preguntas responde una declaración de propósito?"),
    "What, where and when": ("Quoi, où et quand", "Qué, dónde y cuándo"),
    "Why you, why this program and why now": ("Pourquoi vous, pourquoi ce programme et pourquoi maintenant",
                                              "Por qué usted, por qué este programa y por qué ahora"),
    "Your grades, your scores and your awards": ("Vos notes, vos scores et vos prix",
                                                 "Sus notas, sus puntuaciones y sus premios"),
    "Who pays, how much and for how long": ("Qui paie, combien et pendant combien de temps",
                                            "Quién paga, cuánto y durante cuánto tiempo"),
    "Your grades show how you did. These questions help a reader see how your plans fit the program.":
        ("Vos notes indiquent vos résultats. Ces questions aident à évaluer l'adéquation entre vos projets et le programme.",
         "Las notas muestran su rendimiento. Estas preguntas ayudan a evaluar la afinidad entre sus planes y el programa."),
    "Committees read a statement of purpose mainly to check grades.":
        ("Les comités lisent une lettre de motivation surtout pour vérifier les notes.",
         "Los comités leen una declaración de propósito sobre todo para revisar las notas."),
    "Committees read it to judge fit between your goals and the program's strengths.":
        ("Les comités la lisent pour juger l'adéquation entre vos objectifs et les points forts du programme.",
         "Los comités la leen para juzgar la afinidad entre sus objetivos y las fortalezas del programa."),
    "Name the four parts of the structure from this lesson, in order.":
        ("Nommez, dans l'ordre, les quatre parties de la structure de cette leçon.",
         "Nombre, en orden, las cuatro partes de la estructura de esta lección."),
    "Opening, fit, evidence, close.": ("Ouverture, adéquation, preuves, conclusion.",
                                       "Apertura, afinidad, evidencias, cierre."),
    "names the opening and the close": ("nomme l'ouverture et la conclusion", "nombra la apertura y el cierre"),
    "names fit and evidence": ("nomme l'adéquation et les preuves", "nombra la afinidad y las evidencias"),
    "puts them in that order": ("les place dans cet ordre", "las pone en ese orden"),
    "A draft opens with a childhood story about loving the subject.":
        ("Un brouillon commence par un souvenir d'enfance sur l'amour de la matière.",
         "Un borrador empieza con una historia de infancia sobre el amor por la materia."),
    "What would this lesson suggest the writer open with instead?":
        ("Par quoi cette leçon suggère-t-elle de commencer à la place ?",
         "¿Con qué sugeriría esta lección empezar en su lugar?"),
    "A specific moment that shaped their research question.":
        ("Un moment précis qui a façonné sa question de recherche.",
         "Un momento concreto que dio forma a su pregunta de investigación."),
    "a specific moment rather than a general story": ("un moment précis plutôt qu'une histoire générale",
                                                      "un momento concreto en lugar de una historia general"),
    "linked to the research question": ("lié à la question de recherche",
                                        "vinculado a la pregunta de investigación"),
    "Which of the four parts will be hardest for you to write, and why?":
        ("Laquelle des quatre parties sera la plus difficile à écrire pour vous, et pourquoi ?",
         "¿Cuál de las cuatro partes le costará más escribir, y por qué?"),
    "Use your answer to decide where to start your draft.":
        ("Servez-vous de votre réponse pour décider par où commencer votre brouillon.",
         "Use su respuesta para decidir por dónde empezar su borrador."),
    # storyboard
    "Build it in four parts: opening, fit, evidence and close.":
        ("Construisez-la en quatre parties : ouverture, adéquation, preuves et conclusion.",
         "Constrúyala en cuatro partes: apertura, afinidad, evidencias y cierre."),
    "Open with a specific moment that shaped your research question, not a childhood story. Then name two or three "
    "faculty whose work connects to your question, and say how.":
        ("Commencez par un moment précis qui a façonné votre question, pas par un souvenir d'enfance. Puis nommez "
         "deux ou trois professeurs liés à votre question, et dites comment.",
         "Empiece con un momento concreto que dio forma a su pregunta, no con una historia de infancia. Luego nombre "
         "a dos o tres profesores ligados a su pregunta, y diga cómo."),
    "Watch for three mistakes: repeating the CV, praising the university in general terms, and passion without "
    "evidence.":
        ("Attention à trois erreurs : répéter le CV, l'éloge vague de l'université, et la passion sans preuves.",
         "Cuidado con tres errores: repetir el CV, elogiar a la universidad en general, y la pasión sin evidencias."),
    "Close with what you will do in the program and after it.":
        ("Concluez avec ce que vous ferez pendant le programme et après.",
         "Cierre con lo que hará durante el programa y después."),
    "Synthetic screen recording standing in for the creator's outline walk-through":
        ("Enregistrement d'écran synthétique remplaçant la démonstration du plan",
         "Grabación de pantalla sintética en lugar de la demostración del esquema"),
    "Synthetic recording with its own sound (a test tone)":
        ("Enregistrement synthétique avec son propre son (une tonalité de test)",
         "Grabación sintética con su propio sonido (un tono de prueba)"),
    "Summary": ("Résumé", "Resumen"),
    "Why you, why this program, why now": ("Pourquoi vous, pourquoi ce programme, pourquoi maintenant",
                                           "Por qué usted, por qué este programa, por qué ahora"),
    "Opening, fit, evidence, close": ("Ouverture, adéquation, preuves, conclusion",
                                      "Apertura, afinidad, evidencias, cierre"),
    "Specific moments, named faculty, real results": ("Moments précis, professeurs nommés, résultats réels",
                                                      "Momentos concretos, profesores nombrados, resultados reales"),
}

LABELS = {
    "fr": {
        "guide": "Guide", "handbook": "Manuel", "checklist": "Liste de contrôle", "worksheet": "Fiche d'exercices",
        "faq": "Questions fréquentes", "reference": "Aide-mémoire", "template": "Modèle", "slides": "Diapositives",
        "quiz": "Quiz", "answer_key": "Corrigé", "objectives": "Ce que vous allez apprendre",
        "before": "Avant cette leçon", "key_concepts": "Notions clés", "term": "Terme", "meaning": "Signification",
        "examples": "Exemples", "mistakes": "Erreurs fréquentes", "mistake": "Erreur", "fix": "À faire à la place",
        "recommendations": "Recommandations", "faq_short": "Questions", "limitations": "Limites",
        "sources": "Sources", "diagram": "Schéma", "contents": "Sommaire",
        "not_included": "Pas encore inclus (aucune version approuvée)",
        "built_from": "Établi à partir de {lesson} v{version}", "built_from_many": "Établi à partir de {lessons}",
        "page": "Page {n} sur {total}", "for": "Pour",
        "checklist_intro": "Cochez chaque point lorsqu'il s'applique à votre travail.", "do": "À faire",
        "avoid": "À éviter", "can_you": "Pouvez-vous le faire maintenant ?", "name": "Nom", "date": "Date",
        "worksheet_intro": "Travaillez chaque partie. Consultez le guide de la leçon en cas de difficulté.",
        "part": "Partie {n}.", "in_your_words_h": "Avec vos propres mots", "in_your_words": "Qu'est-ce que « {term} » ?",
        "plan": "Plan", "plan_intro": "Utilisez la structure « {title} » pour préparer la vôtre.", "step": "Partie",
        "prompt": "Consigne", "your_notes": "Vos notes", "reflect": "Réflexion", "check_yourself": "Vérifiez-vous",
        "avoided": "Mon brouillon évite ceci : {m}.",
        "template_intro": "Remplissez chaque partie, puis supprimez les consignes.",
        "prompt_line": "Consigne : {detail}", "summary": "Résumé", "next": "Ensuite", "question": "Question",
        "answer": "Réponse", "explanation": "Pourquoi", "objective": "Objectif", "true": "Vrai", "false": "Faux",
        "points": "points", "item_bank": "Banque de questions",
        "built_from_assessment": "Établi à partir de {lesson} v{version}, évaluation v{assessment}",
        "question_n": "Question {n}", "scenario": "Scénario", "circle_one": "Cochez une réponse.",
        "tick_all": "Cochez toutes les réponses qui s'appliquent.", "model_answer": "Réponse modèle",
        "rubric": "Une bonne réponse comprend", "guidance": "Conseils", "no_key": "Pas de réponse unique.",
        "point": "point", "line_one": "{name}, ligne {a}", "line_range": "{name}, lignes {a} à {b}"},
    "es": {
        "guide": "Guía", "handbook": "Manual", "checklist": "Lista de verificación", "worksheet": "Hoja de trabajo",
        "faq": "Preguntas frecuentes", "reference": "Referencia rápida", "template": "Plantilla",
        "slides": "Diapositivas", "quiz": "Cuestionario", "answer_key": "Clave de respuestas",
        "objectives": "Lo que aprenderá", "before": "Antes de esta lección", "key_concepts": "Conceptos clave",
        "term": "Término", "meaning": "Qué significa", "examples": "Ejemplos", "mistakes": "Errores frecuentes",
        "mistake": "Error", "fix": "Qué hacer en su lugar", "recommendations": "Recomendaciones",
        "faq_short": "Preguntas", "limitations": "Limitaciones", "sources": "Fuentes", "diagram": "Diagrama",
        "contents": "Contenido", "not_included": "Aún no incluido (sin versión aprobada)",
        "built_from": "Elaborado a partir de {lesson} v{version}", "built_from_many": "Elaborado a partir de {lessons}",
        "page": "Página {n} de {total}", "for": "Para",
        "checklist_intro": "Marque cada punto cuando se cumpla en su trabajo.", "do": "Hacer", "avoid": "Evitar",
        "can_you": "¿Puede hacerlo ahora?", "name": "Nombre", "date": "Fecha",
        "worksheet_intro": "Trabaje cada parte. Use la guía de la lección si se atasca.", "part": "Parte {n}.",
        "in_your_words_h": "Con sus propias palabras", "in_your_words": "¿Qué es «{term}»?", "plan": "Plan",
        "plan_intro": "Use la estructura «{title}» para planificar la suya.", "step": "Parte",
        "prompt": "Indicación", "your_notes": "Sus notas", "reflect": "Reflexione", "check_yourself": "Compruébelo",
        "avoided": "Mi borrador evita esto: {m}.",
        "template_intro": "Complete cada parte y luego borre las indicaciones.", "prompt_line": "Indicación: {detail}",
        "summary": "Resumen", "next": "Siguiente", "question": "Pregunta", "answer": "Respuesta",
        "explanation": "Por qué", "objective": "Objetivo", "true": "Verdadero", "false": "Falso", "points": "puntos",
        "item_bank": "Banco de preguntas",
        "built_from_assessment": "Elaborado a partir de {lesson} v{version}, evaluación v{assessment}",
        "question_n": "Pregunta {n}", "scenario": "Escenario", "circle_one": "Marque una.",
        "tick_all": "Marque todas las que correspondan.", "model_answer": "Respuesta modelo",
        "rubric": "Una buena respuesta incluye", "guidance": "Orientación",
        "no_key": "No hay una única respuesta correcta.", "point": "punto", "line_one": "{name}, línea {a}",
        "line_range": "{name}, líneas {a} a {b}"},
}


def text(en: str, lang: str) -> str:
    """The synthetic translation of one source string (KeyError if the
    table lacks it, so a demo change cannot silently leave English)."""
    if en == "TheGradVault":
        return en
    return _T[en][("fr", "es").index(lang)]


def localize(draft: Dict[str, Any], lang: str, kind: str) -> Dict[str, Any]:
    """Fill a `translate new` draft with the synthetic translations."""
    from .translation import TRANSLATABLE

    keys = TRANSLATABLE[kind]

    def tx(v: Any) -> Any:
        if isinstance(v, str):
            return text(v, lang)
        if isinstance(v, list):
            return [tx(x) for x in v]
        if isinstance(v, dict):
            return walk(v)
        return v

    def walk(o: Any) -> Any:
        if isinstance(o, dict):
            return {k: (tx(v) if k in keys else walk(v)) for k, v in o.items()}
        if isinstance(o, list):
            return [walk(x) for x in o]
        return o

    top = {k: v for k, v in draft.items() if k not in ("language", "translated_from")}
    out = walk(copy.deepcopy(top))
    out["language"], out["translated_from"] = draft["language"], draft["translated_from"]
    return out


def fill_glossary(data: Dict[str, Any], langs=("fr", "es")) -> Dict[str, Any]:
    for t in data["terms"]:
        g = GLOSSARY.get(t["term"].casefold())
        if not g:
            continue
        for lang in langs:
            word, variants = g[lang]
            t["translations"][lang] = {"text": word, **({"variants": variants} if variants else {}),
                                       "note": "synthetic test translation"}
    return data
