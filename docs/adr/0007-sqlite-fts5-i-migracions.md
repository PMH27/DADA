# ADR 0007 — SQLite (WAL + FTS5), Alembic i hemeroteca amb revisió humana

**Estat:** acceptat · **Data:** 2026-11-26

**BD.** SQLite en mode WAL per defecte (local i gratuït); PostgreSQL possible via `DATABASE_URL`. Les migracions són d'Alembic i s'apliquen a l'arrencada.
`render_as_batch` permet `ALTER TABLE` a SQLite.

**FTS5.** Només s'usa per a les declaracions (`statement_fts`, taula d'*external content* amb triggers, `unicode61 remove_diacritics`): serveix per a la
cerca i per trobar parells candidats a contradicció entre temes diferents. Les taules FTS5 es creen a mà a la migració 0003 i `alembic/env.py` les exclou
de l'autogeneració. **Compte:** una migració que reconstrueixi `statement` (batch) ha de recrear els triggers. La cerca de titulars continua amb `LIKE`
(les cerques per subcadena són útils i el volum és petit).

**Hemeroteca.** `detect_contradictions` combina polaritat (regles) i solapament temàtic i només crea registres `pendent_revisio`. Una persona els
confirma o descarta (`PATCH /api/contradictions/{id}`); la detecció és idempotent i no toca mai els casos revisats. És heurística i produeix falsos positius
per disseny prudent: per això mai s'afirma automàticament.
