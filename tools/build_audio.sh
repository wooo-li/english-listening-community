#!/usr/bin/env bash
# Run inside a fresh, verified FFmpeg source tree. No host codecs or network.
set -eu
./configure --disable-autodetect --disable-everything --disable-network \
  --disable-gpl --disable-nonfree --disable-version3 --disable-shared --enable-static \
  --disable-doc --disable-debug --disable-asm --disable-avdevice --disable-swscale \
  --disable-ffplay --enable-ffmpeg --enable-ffprobe --enable-small \
  --enable-protocol=file,pipe --enable-demuxer=mp3 --enable-parser=mpegaudio \
  --enable-decoder=mp3float --enable-encoder=pcm_s16le --enable-muxer=pcm_s16le,null \
  --enable-filter=aresample,anull,aformat,atrim,asetpts "$@"
make -j4
