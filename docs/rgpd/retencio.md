# Retenció i exercici de drets

## Retenció automàtica
`compliance/retention.py` s'executa cada dia a les 03:30 (UTC) i és configurable amb variables d'entorn:

| Dades | Variable | Per defecte | Què s'esborra |
|---|---|---|---|
| Titulars | `RETENTION_DAYS` | 90 | articles + framing + temes orfes |
| Textos enganxats i verificacions | `SEGMENT_RETENTION_DAYS` | 30 | segments + afirmacions + evidències + veredictes |
| Informes del Validador | `SEGMENT_RETENTION_DAYS` | 30 | `ValidationRun` + `ValidationClaimRef` + afirmacions (el cos de la notícia/transcripció no es desa mai) |
| Registre de decisions d'IA | `AI_LOG_RETENTION_DAYS` | 365 | entrades antigues del registre (les del validador no hi porten cap frase de tercers: només longitud + sha256) |

Declaracions i votacions d'actors públics **no** es purguen (informació pública amb finalitat periodística); s'esborren a mà.
`POST /api/compliance/retention/run` fa una **simulació** per defecte (`dry_run=true`); `?dry_run=false` l'aplica. La pàgina Transparència mostra la simulació.

## Esborrat a mà (drets de supressió/rectificació)
```powershell
backend\.venv\Scripts\python scripts\delete_actor.py SLUG          # simulació
backend\.venv\Scripts\python scripts\delete_actor.py SLUG --yes    # esborra actor, declaracions, votacions i contradiccions
```
Els triggers mantenen l'índex FTS5 al dia. Per esborrar-ho tot, atureu l'app i elimineu `data/dada.db*` i `data/cache/`.

## Còpies de seguretat (ADR 0012)
Cada dia, **després** de la purga, es fa una còpia consistent i comprimida de la BD a `<carpeta de la BD>/backups/` (al núvol, el volum `/data`).
Se'n guarden les **7** més recents (`BACKUP_KEEP`), amb permisos només per a l'usuari del servei. Conseqüència: una dada purgada pot
sobreviure com a molt **7 dies més** dins d'una còpia. Un esborrat a mà (drets de supressió) també ha d'esborrar les còpies o esperar que
caduquin (7 dies): cal dir-ho a la persona interessada. Les còpies descarregades per l'administrador (`/api/admin/backups/{nom}`) s'han de
guardar xifrades i esborrar quan ja no calguin.
