# DADA — imatge del backend per a Railway (ADR 0011). Context de build: l'ARREL del repositori (no `backend/`):
# el backend llegeix `config/` i `data/fixtures/` al costat de `backend/` (vegeu `core/config.py::ROOT`).
#
# Base: imatge oficial de Python 3.14 (slim) fixada per digest. Les dependències són les de `requirements.lock.txt`
# (versions exactes ja revisades amb `guardian`; aquí no se n'afegeix cap de nova) i només s'instal·len rodes binàries.
FROM python:3.14-slim@sha256:22eafb370920ad8b429e0aec3fff433e0669968519f5d60469d83729c138b28b

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY backend/requirements.lock.txt backend/requirements.lock.txt
# Les eines de test i lint (pytest, ruff, respx i les seves dependències) són al lock però no a la imatge: menys mida i superfície.
RUN grep -viE '^(pytest|pytest-asyncio|respx|ruff|iniconfig|pluggy|pygments|colorama)==' backend/requirements.lock.txt > /tmp/runtime.txt \
    && pip install --only-binary=:all: -r /tmp/runtime.txt && pip check && rm /tmp/runtime.txt

COPY backend/alembic.ini backend/alembic.ini
COPY backend/alembic backend/alembic
COPY backend/src backend/src
COPY config config
COPY data/fixtures data/fixtures
COPY scripts/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

# L'usuari sense privilegis és el que corre l'app. El volum de Railway es munta com a root: l'entrypoint hi fa `chown` i baixa privilegis.
RUN useradd --system --uid 10001 --user-group --no-create-home dada \
    && mkdir -p /data/cache && chown -R dada:dada /data \
    && chmod +x /usr/local/bin/docker-entrypoint.sh

# Valors per defecte d'aquesta imatge. Els secrets (ADMIN_TOKEN, APP_SECRET) i els dominis (ALLOWED_HOSTS, CORS_ORIGINS) NO hi són:
# es posen al panell de Railway i, si falten, l'app es nega a arrencar (és el que es vol).
ENV PYTHONPATH=/app/backend/src \
    DADA_DEPLOYMENT=remote \
    DADA_MODE=demo \
    AI_PROVIDER=rules \
    DATABASE_URL=sqlite:////data/dada.db \
    CACHE_DIR=/data/cache

EXPOSE 8000
ENTRYPOINT ["docker-entrypoint.sh"]
