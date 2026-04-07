FROM mcr.microsoft.com/playwright/python:v1.55.0-jammy

WORKDIR /workspace

# Keep Python output visible in container logs and avoid .pyc clutter in the mounted repo.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# Install the small set of runtime deps currently imported by the repo.
RUN pip install --no-cache-dir \
    pydantic \
    openai \
    playwright \
    requests

# Ensure Chromium is available for the local Curator path.
RUN python -m playwright install chromium

# The repo will normally be bind-mounted at /workspace from a self-hosted Linux runtime.
CMD ["bash", "-lc", "cd /workspace && sleep infinity"]
