# ---- Build stage: install the locked production dependencies ----
FROM python:3.11-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock ./

# The app itself is copied into the runtime stage, so only its dependencies are installed here
ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
RUN uv sync --locked --no-install-project --no-cache

# ---- Runtime stage: lean production image ----
FROM python:3.11-slim AS runner

WORKDIR /app

# The app runs from the virtual env, so the base image's build tools are only attack surface
RUN python -m pip uninstall --yes setuptools wheel pip

# Copy virtual env from builder (no uv, no dev deps)
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Create non-root user for security
RUN groupadd --gid 1000 chemvision && \
    useradd --uid 1000 --gid chemvision --shell /bin/bash --create-home chemvision

# Copy application code
COPY app ./app

# Change ownership to non-root user
RUN chown -R chemvision:chemvision /app

# Switch to non-root user
USER chemvision

# Expose port
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"

# Run the application
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
