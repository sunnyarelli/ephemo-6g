# Copyright (c) 2026 Sunny Arelli
# SPDX-License-Identifier: Apache-2.0
#
# EPHEMO-6G (6G LEO NTN mobility) reproduction image with the package versions of the stored results.
#   docker build -t ephemo-6g .
#   docker run --rm -v "$PWD/out:/work/out" ephemo-6g            # quick smoke run of every script
#   docker run --rm -v "$PWD/out:/work/out" ephemo-6g --full     # full paper results (several hours)
FROM python:3.9.5-slim-buster
WORKDIR /work
COPY requirements-lock.txt .
RUN pip install --no-cache-dir -r requirements-lock.txt
COPY . .
RUN pip install --no-cache-dir --no-deps -e .
ENTRYPOINT ["bash", "reproduce.sh"]
