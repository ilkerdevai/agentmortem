FROM python:3.12-slim

LABEL org.opencontainers.image.title="agentmortem" \
      org.opencontainers.image.description="Find out why your RAG pipeline answered wrong" \
      org.opencontainers.image.source="https://github.com/ilkerdevai/agentmortem" \
      org.opencontainers.image.licenses="MIT"

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install ".[server]" && useradd --create-home --uid 10001 agentmortem

USER agentmortem
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"
ENTRYPOINT ["agentmortem"]
CMD ["serve", "--host", "0.0.0.0", "--port", "8000"]
