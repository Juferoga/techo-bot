FROM python:3.12.16-slim-bookworm AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir --requirement requirements.txt

FROM base AS test
COPY requirements-test.txt ./
RUN pip install --no-cache-dir --requirement requirements-test.txt
COPY --chown=nobody:nogroup pytest.ini ./
COPY --chown=nobody:nogroup src src
COPY --chown=nobody:nogroup tests tests
COPY --chown=nobody:nogroup openapi openapi
RUN chown nobody:nogroup /app
USER nobody
RUN python -m pytest

FROM base AS runtime
RUN groupadd --system --gid 10001 techo \
    && useradd --system --uid 10001 --gid techo --no-create-home --shell /usr/sbin/nologin techo
COPY src /app/src
ENV PYTHONPATH=/app/src
USER 10001:10001
EXPOSE 8301
CMD ["python", "-m", "techo_bot"]
