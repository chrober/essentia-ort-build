FROM ubuntu:24.04@sha256:b70dd3c4c01054b2d52f59986b17a9b070612a0a8eee1bc8a8dde885bd120e18

RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    ca-certificates git curl build-essential gcc-14 g++-14 cmake ninja-build \
    python3 python3-packaging python3-yaml pkg-config binutils file patch \
    && rm -rf /var/lib/apt/lists/*

ENV CC=gcc-14 CXX=g++-14 PYTHONDONTWRITEBYTECODE=1
WORKDIR /work
