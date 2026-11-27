"""Informació de transparència (AI Act, art. 50) i protecció de dades (RGPD) per a la pàgina «Transparència»."""

from sqlmodel import Session, col, func, select

from dada.ai.factory import select_provider
from dada.connectors.official.registry import load_indicators
from dada.core.analysis_config import blindspot_config, clustering_config, framing_config, verdict_rules
from dada.core.config import get_settings
from dada.domain.models import AIDecisionLog, Contradiction, Outlet, Verdict

PRINCIPLES = [
    "La IA només classifica frases i extreu camps estructurats; mai genera xifres oficials ni veredictes.",
    "Les xifres oficials surten sempre de connectors a fonts primàries (INE, Idescat, Eurostat, Banc d'Espanya, BOE, DOGC).",
    "El veredicte el calcula un motor determinista de regles amb toleràncies públiques i configurables.",
    "Els mitjans els classifiquen persones, amb justificació i fonts; cap IA classifica mitjans.",
    "Les possibles contradiccions queden sempre «pendents de revisió humana»; DADA no les afirma automàticament.",
    "Cada sortida d'IA es registra (proveïdor, model, versió del prompt, entrada i sortida) i es pot exportar.",
    "El Validador no desa el text de les notícies ni de les transcripcions (drets d'autor): només afirmacions verificables, veredictes, metadades públiques i un resum extractiu de ≤ 3 frases.",
]

STORES = [
    {"name": "Titulars", "contents": "Titular, entradeta (màx. 400 caràcters), URL, data i mitjà. Mai el text complet.",
     "personal_data": "No (contingut públic de mitjans)", "retention": "articles_days"},
    {"name": "Textos enganxats i afirmacions", "contents": "Text que l'usuari envia al Verificador, afirmacions, evidències i veredicts.",
     "personal_data": "Possible (si l'usuari hi enganxa dades personals)", "retention": "segments_days"},
    {"name": "Informes del Validador (notícies i vídeos)",
     "contents": "Afirmacions verificables (una frase literal cadascuna) amb veredicte, font oficial i segon del vídeo; metadades públiques (títol, mitjà, URL) i un resum extractiu de ≤ 3 frases. Mai el text de la notícia ni la transcripció.",
     "personal_data": "Possible: orador atribuït (persona pública de l'Hemeroteca) i el que hi hagi a les frases citades", "retention": "segments_days"},
    {"name": "Declaracions i votacions", "contents": "Declaracions públiques i vots d'actors amb rellevància pública, amb la font.",
     "personal_data": "Sí: dades de persones amb rellevància pública (finalitat periodística, art. 85 RGPD)",
     "retention": "indefinida (esborrable a mà)"},
    {"name": "Registre de decisions d'IA", "contents": "Proveïdor, model, versió del prompt, entrada i sortida de cada decisió d'IA.",
     "personal_data": "Només el que hi hagi al text d'entrada", "retention": "ai_log_days"},
]

LIMITATIONS = [
    "El framing es calcula amb llistes de paraules: pot errar amb ironia, cites o contextos.",
    "El Blindspot només veu els titulars dels feeds RSS: no veure un tema no vol dir que no s'hagi cobert.",
    "El clustering és lèxic (TF-IDF); en feeds reals pot separar o ajuntar temes de manera imperfecta.",
    "La detecció de contradiccions és heurística i produeix falsos positius: per això és sempre revisió humana.",
    "Només es poden verificar afirmacions sobre els indicadors del catàleg i sobre normes del BOE/DOGC.",
    "Les classificacions dels mitjans són judicis editorials humans i revisables (estat «revisat» no vol dir objectiu); la propietat no contrastada i la fiabilitat factual queden marcades com a tals.",
    "El Validador no baixa subtítols de YouTube: la transcripció l'aporta la persona. L'orador es detecta amb una heurística de nom complet + verb de citació i pot errar (es pot indicar a mà).",
    "El Validador només llegeix la part pública d'una notícia (sense saltar murs de pagament) i s'atura davant bloquejos o robots.txt: pot no poder analitzar certs mitjans.",
    "El resum del Validador és extractiu (TextRank): tria frases literals; no és un resum fet per una persona ni per una IA generativa i pot no recollir el més important.",
    "No és assessorament jurídic: la documentació de compliment és orientació tècnica.",
]


def build_overview(session: Session) -> dict:
    s = get_settings()
    sel = select_provider(s)
    p = sel.provider
    f, c, b, v = framing_config(), clustering_config(), blindspot_config(), verdict_rules()
    total = session.exec(select(func.count()).select_from(AIDecisionLog)).one()
    assisted = session.exec(select(func.count()).select_from(AIDecisionLog).where(col(AIDecisionLog.ai_assisted).is_(True))).one()
    return {
        "ai": {
            "requested": sel.requested, "effective": sel.effective, "model": p.model, "prompt_version": p.prompt_version,
            "generative": p.generative, "warning": sel.warning, "decisions_logged": total, "ai_assisted_decisions": assisted,
            "providers": [
                {"id": "rules", "description": "Regles i lèxics ca/es; sense xarxa ni IA generativa (per defecte)."},
                {"id": "ollama", "description": "Models locals quantitzats de 2B-4B via Ollama; les dades no surten de la màquina."},
                {"id": "openai_compatible", "description": "API compatible amb OpenAI (Groq, Together, Scaleway...); el text s'envia a un tercer."},
                {"id": "anthropic", "description": "API de Claude; el text s'envia a un tercer."},
            ],
        },
        "methodology": {
            "framing": f.model_dump(),
            "clustering": c.model_dump(),
            "blindspot": b.model_dump(),
            "verdict_rules": v.model_dump(),
            "indicators": [{"id": i.id, "name": i.name, "source": i.source, "live": i.live} for i in load_indicators(s)],
        },
        "data_protection": {
            "mode": s.dada_mode,
            "retention": {"articles_days": s.retention_days, "segments_days": s.segment_retention_days, "ai_log_days": s.ai_log_retention_days},
            "stores": STORES,
            "local_only": (
                "Aquest és un servidor remot: el text que s'hi envia surt del teu dispositiu cap al servidor de DADA (Railway) i es processa allà. "
                "Només s'hi conserven les afirmacions verificables, els veredictes i les metadades públiques (el text sencer i les opinions no es desen) "
                "durant el període de retenció. Sense analítica ni seguiment de tercers."
                if s.is_remote
                else "Tot s'executa en local. Sense analítica ni seguiment de tercers."
            ),
        },
        "human_oversight": {
            "pending_contradictions": session.exec(
                select(func.count()).select_from(Contradiction).where(Contradiction.status == "pendent_revisio")).one(),
            "verdicts_needing_review": session.exec(
                select(func.count()).select_from(Verdict).where(col(Verdict.needs_review).is_(True))).one(),
            "outlets_provisional": session.exec(select(func.count()).select_from(Outlet).where(Outlet.status == "provisional")).one(),
            "outlets_total": session.exec(select(func.count()).select_from(Outlet)).one(),
        },
        "principles": PRINCIPLES,
        "limitations": LIMITATIONS,
    }
