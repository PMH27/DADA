// Esborra la BD de l'E2E abans de cada execució perquè els tests partin sempre de la demo neta.
import { rmSync } from "node:fs";
import { resolve } from "node:path";

const root = resolve(import.meta.dirname, "..", "..");
for (const f of ["e2e.db", "e2e.db-wal", "e2e.db-shm"]) rmSync(resolve(root, "data", f), { force: true });
rmSync(resolve(root, "data", "cache-e2e"), { recursive: true, force: true });
