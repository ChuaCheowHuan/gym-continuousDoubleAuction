# The image for `isolation.backend: docker` (cda_rsi #26): Python 3.12, torch, gym-CDA and
# cda_rsi installed in editable mode at /opt/src, where the sandbox mounts the host's checkouts
# read-only at run time, so the code a candidate trains with is the host's.
#
# Build from the gym-continuousDoubleAuction checkout (on Windows, in PowerShell or cmd):
#
#   docker build -f packages/cda_rsi/docker/sandbox.Dockerfile -t cda-rsi-sandbox \
#       --build-arg GYM_CDA_DIR=. --build-arg CDA_RSI_DIR=packages/cda_rsi .
#
# GPU: --build-arg TORCH_INDEX=https://download.pytorch.org/whl/cu128 and `gpu: true`.
# Rebuild after a dependency changes; a source change needs no rebuild.
FROM python:3.12-slim

ARG CDA_RSI_DIR=cda_rsi
ARG GYM_CDA_DIR=gym-continuousDoubleAuction
ARG TORCH_INDEX=https://download.pytorch.org/whl/cpu

RUN pip install --no-cache-dir --index-url ${TORCH_INDEX} "torch>=2.13,<3"
COPY ${GYM_CDA_DIR}/ /opt/src/gym-CDA/
RUN pip install --no-cache-dir -r /opt/src/gym-CDA/requirements.txt -e /opt/src/gym-CDA
COPY ${CDA_RSI_DIR}/ /opt/src/cda_rsi/
RUN pip install --no-cache-dir -e /opt/src/cda_rsi

# Never root inside; nothing in the image is writable by this user.
RUN useradd --uid 1000 --no-create-home sandbox
USER sandbox
ENV HOME=/tmp PYTHONDONTWRITEBYTECODE=1
WORKDIR /tmp
