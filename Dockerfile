FROM python:3.13-slim-trixie AS runtime

ARG VERSION
ARG BUILD_DATE=unknown
ARG VCS_REF=unknown

LABEL org.opencontainers.image.title="Xelavie Burner" \
      org.opencontainers.image.description="Weboberfläche für ISO-Dateien auf DVD, Blu-ray und USB" \
      org.opencontainers.image.source="https://github.com/Xelator23/xelavie-burner" \
      org.opencontainers.image.url="https://github.com/Xelator23/xelavie-burner" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.revision="${VCS_REF}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    ISO_ROOT=/isos \
    DATA_ROOT=/data \
    OPTICAL_DEVICES=/dev/sr0 \
    USB_DEVICES="" \
    USB_SERIALS="" \
    HOST_MOUNTINFO=/host/mountinfo \
    HOST_SWAPS=/host/swaps \
    HOST_DISKS_INI=/host/emhttp/disks.ini \
    TZ=Europe/Berlin \
    BUILD_DATE="${BUILD_DATE}" \
    VCS_REF="${VCS_REF}"

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       ca-certificates dosfstools dvd+rw-tools eject exfatprogs fdisk \
       7zip mount tzdata udev util-linux wimtools xorriso \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /isos /data /host

WORKDIR /opt/burner
COPY VERSION ./VERSION
COPY LICENSE ./LICENSE
RUN test -z "$VERSION" || test "$(cat VERSION)" = "$VERSION"
COPY app ./app
COPY docs/assets ./docs/assets
COPY scripts/container_smoke.py ./scripts/container_smoke.py

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8080')+'/healthz',timeout=3).read()"
STOPSIGNAL SIGTERM
CMD ["python", "-m", "app.server"]

FROM runtime AS test
COPY tests ./tests
COPY scripts ./scripts
RUN python -m unittest discover -s tests -v

FROM runtime AS final
