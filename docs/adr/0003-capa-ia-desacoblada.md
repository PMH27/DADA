# ADR 0003 — Capa d'IA desacoblada (`AIProvider`)

**Estat:** acceptat · **Data:** 2026-11-26

**Decisió.** El nucli només coneix la interfície `AIProvider` (`classify_claims`, `extract_slots`, `score_framing`, `stance`).
Implementacions: `RulesProvider` (per defecte, sense dependències), `OllamaProvider` (models locals de 2B–4B), `OpenAICompatibleProvider`
(`LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`) i `AnthropicProvider`. Se selecciona amb `AI_PROVIDER`; si la configuració és incompleta, cau a `rules`
amb avís. Els proveïdors LLM usen `httpx` directament (sense SDK addicionals).

**Detalls.** El framing és sempre determinista (regles) perquè sigui comparable entre mitjans. Si un LLM falla, la sortida és la de regles
i queda marcada `rules_fallback`. `AuditedProvider` registra cada crida a `ai_decision_log` i només marca `ai_assisted` quan hi ha intervingut un LLM.

**Conseqüències.** (+) Funciona sense claus ni GPU; canviar de model no toca el nucli. (−) Cal vigilar què s'envia a tercers amb els proveïdors remots.
