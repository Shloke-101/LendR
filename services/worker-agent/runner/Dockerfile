# LendR runner image: the sandbox in which lenders' machines run Blender and FFmpeg.
#
#   docker build -t lendr/runner:latest services/worker-agent/runner
#
# The worker starts it per task with no network, a read-only root filesystem, all
# Linux capabilities dropped, a process limit, and only the task's scratch folder
# mounted at /work (see services/worker-agent/sandbox.py).
FROM debian:bookworm-slim

ARG BLENDER_VERSION=4.2.3
ARG BLENDER_SERIES=4.2

RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl xz-utils ffmpeg \
      libx11-6 libxi6 libxxf86vm1 libxfixes3 libxrender1 libxkbcommon0 libsm6 libgl1 libegl1 \
 && curl -fsSL "https://download.blender.org/release/Blender${BLENDER_SERIES}/blender-${BLENDER_VERSION}-linux-x64.tar.xz" \
      | tar -xJ -C /opt \
 && ln -s "/opt/blender-${BLENDER_VERSION}-linux-x64/blender" /usr/local/bin/blender \
 && apt-get purge -y curl xz-utils && apt-get autoremove -y && rm -rf /var/lib/apt/lists/*

RUN useradd --uid 10002 --create-home runner
USER runner
WORKDIR /work
