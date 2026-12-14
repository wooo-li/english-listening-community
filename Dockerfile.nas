# Optional compatibility build reusing a cached upstream audio runtime.
# This image includes upstream third-party components; consult THIRD_PARTY_NOTICES.md
# before redistributing a built image. The project publishes source, not this image.
# The entry point runs only the independent listening service, not another MA server.
FROM ghcr.io/music-assistant/server@sha256:4ac0d5844363fbbefd6a61251df09d96cd546e05e01b8c1cc1a28803f0935e07
USER root
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /opt/english-listening
COPY cuckoocue /opt/english-listening/cuckoocue
COPY listening /opt/english-listening/listening
COPY LICENSE COPYING LICENSING.md NOTICE THIRD_PARTY_NOTICES.md /opt/english-listening/
ENTRYPOINT []
EXPOSE 8098
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 CMD python -c "import json,urllib.request; c=json.load(open('/data/config.json')); urllib.request.urlopen('http://127.0.0.1:'+str(c.get('port',8098))+'/health',timeout=3).read()"
CMD ["python", "-m", "listening", "--config", "/data/config.json"]
