FROM python:3.11-slim

LABEL agent="coordinator-agent"
LABEL version="3.0.0"

RUN useradd -m -u 1000 agentuser

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY common/ ./common/
COPY coordinator_agent.py .

USER agentuser

EXPOSE 8110

HEALTHCHECK --interval=10s --timeout=5s --start-period=10s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8110/health')"

CMD ["python", "-m", "uvicorn", "coordinator_agent:app", "--host", "0.0.0.0", "--port", "8110"]
