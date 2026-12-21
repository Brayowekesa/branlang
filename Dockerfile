# BranLang web IDE for hosting where other people can reach it. See DEPLOY.md.
# Runs in safe mode (gunicorn is not `python app.py`, so branlang/app.py turns safe mode on), as a non-root user.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt requirements-deploy.txt ./
RUN pip install --no-cache-dir -r requirements-deploy.txt

COPY . .
# A user with no password, no shell and no home: programs run with as little access as possible.
RUN useradd --system --no-create-home --shell /usr/sbin/nologin branlang
USER branlang

EXPOSE 8000
# One worker process: the limit on programs running at once is kept per process.
# Threads let several visitors wait for a run slot at the same time.
CMD ["gunicorn", "--workers", "1", "--threads", "8", "--timeout", "60", "--no-control-socket", "--bind", "0.0.0.0:8000", "branlang.app:app"]
