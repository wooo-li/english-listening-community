FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /opt/english-listening
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg tzdata && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /opt/english-listening/requirements.txt
ARG PIP_INDEX_URL=https://pypi.org/simple
RUN pip install --no-cache-dir --disable-pip-version-check -r /opt/english-listening/requirements.txt
COPY cuckoocue /opt/english-listening/cuckoocue
COPY listening /opt/english-listening/listening
RUN python -m listening --check-audio
COPY LICENSE COPYING LICENSING.md NOTICE THIRD_PARTY_NOTICES.md /opt/english-listening/
# The application version comes from listening.__version__; no local checkout
# path or personal configuration is embedded in the image.
LABEL org.english-listening.mac-wifi="1"
EXPOSE 8098
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 CMD ["python", "-IS", "/opt/english-listening/listening/healthcheck.py"]
CMD ["python", "-m", "listening", "--config", "/data/config.json"]
