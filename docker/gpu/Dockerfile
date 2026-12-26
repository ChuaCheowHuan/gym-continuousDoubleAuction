# GPU image for gym-CDA (JAX): training, evaluation and the benchmarks on an NVIDIA GPU.
#
# Build, from the repository root (the build context must be the root: `COPY .` copies the project):
#   docker build -f docker/gpu/Dockerfile -t gym-cda-gpu .
#
# Run the smoke check (random agents, then the devices JAX sees):
#   docker run --gpus all --rm gym-cda-gpu
#
# Train, with the run output kept on the host:
#   docker run --gpus all --rm -v "$PWD/runs:/workspace/code/runs" gym-cda-gpu \
#       python -m gym_continuousDoubleAuction_jax.train.cli
#   (PowerShell: -v "${PWD}/runs:/workspace/code/runs")
#
# Work on a live tree: mount the repository root over the baked copy, `-v "$PWD":/workspace/code`.
# The editable install records that path, so the mount's source is what imports.
#
# The CUDA libraries come with JAX's CUDA wheel (`jax[cuda12]`), so the base is plain Python: the host
# needs only the NVIDIA driver and the NVIDIA Container Toolkit (`--gpus all`). Under WSL2 that is the
# Windows driver; nothing CUDA is installed in the distro.
#
# The base is pinned by digest so a rebuild gets the same image; the tag is the readable name. To move it:
# docker pull the tag, then copy its RepoDigest here. python:3.12-slim-bookworm (Python 3.12, as CI and
# setup.py's python_requires).
FROM python@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    VIRTUAL_ENV=/opt/venv \
    PATH=/opt/venv/bin:$PATH

RUN python -m venv /opt/venv && pip install --upgrade pip

# The lock file on its own, so this layer is cached until the lock changes rather than on every source
# edit. Then the CUDA wheel of the lock's own jax over it: the version is read from the lock, so the pin
# has one value (CONTRIBUTING section 3), and a jax bump in the lock moves the image with it.
COPY requirements-lock.txt /tmp/requirements-lock.txt
RUN pip install -r /tmp/requirements-lock.txt && \
    JAX_VERSION="$(sed -n 's/^jax==//p' /tmp/requirements-lock.txt)" && \
    test -n "$JAX_VERSION" && \
    pip install "jax[cuda12]==${JAX_VERSION}"

# The project itself, editable and last, so a source edit rebuilds only this layer. --no-deps: the lock
# above already installed every requirement (and the `plot` extra's) at the versions CI tests.
# The run user is uid 1000; it owns /workspace, where a run writes (runs/), and the venv stays
# root-owned, so a process in the container cannot rewrite the installed packages.
COPY . /workspace/code
RUN pip install --no-deps -e /workspace/code && \
    useradd --create-home --uid 1000 cda && \
    mkdir -p /workspace/code/runs && \
    chown -R cda:cda /workspace
USER cda
WORKDIR /workspace/code

CMD ["sh", "-c", "python gym_continuousDoubleAuction_jax/CDA_rand.py && python -c 'import jax; print(jax.devices())'"]
