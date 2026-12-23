FROM python:3.14-slim-trixie AS build
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_NO_DEV=1 UV_PYTHON_DOWNLOADS=0
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked

FROM python:3.14-slim-trixie
WORKDIR /app
COPY --from=build /app/.venv .venv
COPY yomilamp yomilamp
RUN .venv/bin/python -m compileall -q yomilamp
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 YOMILAMP_DATA=/data HOME=/tmp
# Only for docker or podman: a new named volume copies the owner of this folder.
RUN install -d -o 1000 -g 1000 /data
USER 1000:1000
EXPOSE 8770
ENTRYPOINT ["python", "-m", "yomilamp"]
CMD ["serve", "--host", "0.0.0.0"]
