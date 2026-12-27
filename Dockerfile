# Standard library only, so there is nothing to pip install.
# Multi-arch base image: runs on Apple Silicon Macs, x86 PCs and a Raspberry Pi.
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SCHIT_DATA=/data
WORKDIR /app
COPY service.py sync.py routes.py trade.py refine.py guide.py halo.json refining.json ./
COPY web ./web

RUN useradd -r schit && mkdir /data && chown schit /data
USER schit
VOLUME /data
EXPOSE 8770
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8770/api/health')"]
CMD ["python", "service.py", "--host", "0.0.0.0"]
