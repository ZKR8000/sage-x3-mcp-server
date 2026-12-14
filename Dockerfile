FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir . && useradd --create-home mcp
USER mcp
ENV SAGEX3_BACKEND=demo
# Streamable HTTP on port 8000. For stdio, run the container with `sage-x3-mcp` instead.
EXPOSE 8000
CMD ["sage-x3-mcp", "--http", "--host", "0.0.0.0"]
