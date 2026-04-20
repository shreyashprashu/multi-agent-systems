FROM python:3.11-slim

LABEL agent="weather-agent"
LABEL version="2.0.0"

# Create non-root user
RUN useradd -m -u 1000 agentuser

WORKDIR /app

# Install dependencies first (layer cache)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy shared common module
COPY common/ ./common/

# Copy the agent entrypoint
COPY weather_agent.py .

# Switch to non-root
USER agentuser

EXPOSE 8112

# Healthcheck so docker compose / kubernetes knows when the agent is ready
HEALTHCHECK --interval=10s --timeout=5s --start-period=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8112/health')"

CMD ["python", "-m", "uvicorn", "weather_agent:app", "--host", "0.0.0.0", "--port", "8112"]
