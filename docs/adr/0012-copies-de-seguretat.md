# ADR 0012 — Còpies de seguretat de la base de dades

**Estat:** acceptat (2026-11-28)

## Context
Al núvol, tota la informació de DADA és en un fitxer SQLite al volum `/data` de Railway. Les dades de demo es regeneren, però les revisions
humanes (contradiccions), el registre d'IA i, en mode live, l'històric de titulars no. No hi havia cap còpia.

## Decisió
1. **Còpia de l'aplicació**, diària, després de la purga de retenció (03:30 UTC): API de backup de SQLite (consistent amb WAL i l'app en marxa),
   `PRAGMA integrity_check`, gzip, escriptura atòmica (temporal + reanomenar) i permisos `600`. Es guarden les 7 més recents (`BACKUP_KEEP`).
2. **Administració** (`Authorization: Bearer <ADMIN_TOKEN>`): `GET /api/admin/backups`, `POST /api/admin/backups` (còpia ara, p. ex. abans d'una migració)
   i `GET /api/admin/backups/{nom}` (descàrrega; només noms amb el format exacte, res de camins).
3. **Còpies del volum de Railway** (si el pla les permet), com a segona capa davant de la pèrdua del volum.

## Conseqüències
- Protegeix d'errors humans, migracions i purges equivocades. La pèrdua del volum només la cobreixen les còpies de Railway o una descàrrega guardada fora.
- RGPD: una dada purgada pot durar fins a 7 dies més en una còpia (documentat a `docs/rgpd/retencio.md`).
- Amb PostgreSQL no es fa res: cal `pg_dump` o les còpies del proveïdor.
- Restaurar: aturar el servei, descomprimir la còpia sobre el fitxer de la BD (esborrant `-wal` i `-shm`) i tornar a arrencar.
