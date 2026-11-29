FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update \
    && apt-get install --no-install-recommends --yes ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

COPY main.py .
COPY src ./src

RUN useradd --create-home --uid 10001 botuser \
    && chown -R botuser:botuser /app

USER botuser

# Why at startup: YouTube changes break older yt-dlp releases often, so every container start
# installs the latest one into the user site, which Python loads ahead of the pinned copy.
# If PyPI is unreachable the bot still starts with the pinned version.
CMD ["sh", "-c", "python -m pip install --user --upgrade --quiet --no-cache-dir --disable-pip-version-check --no-warn-script-location --timeout 10 --retries 1 yt-dlp || echo 'yt-dlp update failed; using pinned version'; exec python main.py"]
