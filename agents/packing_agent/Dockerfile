FROM python:3.11-slim

LABEL agent="packing-agent"
LABEL version="1.0.0"

RUN useradd -m -u 1000 agentuser

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY common/ ./common/
COPY packing_agent.py .

USER agentuser

EXPOSE 8113

HEALTHCHECK --interval=10s --timeout=5s --start-period=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8113/health')"

CMD ["python", "-m", "uvicorn", "packing_agent:app", "--host", "0.0.0.0", "--port", "8113"]
