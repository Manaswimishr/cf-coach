# Built from the root of the project, because the image also holds ml/ and scripts/.
FROM python:3.13-slim
WORKDIR /app

COPY backend/requirements.txt backend/
COPY ml/requirements.txt ml/
# XGBoost installs a 300 MB library for graphics cards, which we do not use.
RUN pip install --no-cache-dir -r backend/requirements.txt -r ml/requirements.txt \
    && pip freeze | grep -o "^nvidia[^=]*" | xargs --no-run-if-empty pip uninstall -y

COPY backend backend
COPY ml ml
COPY scripts scripts

# Not root. The number is written out because no such user has to exist.
USER 10001:10001
WORKDIR /app/backend
# One process, because the limits in app/api/limits.py are counted in its memory. Only our web server
# can reach this port, so its X-Forwarded-For header, with the visitor's address, can be trusted.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-access-log --proxy-headers --forwarded-allow-ips='*'"]
