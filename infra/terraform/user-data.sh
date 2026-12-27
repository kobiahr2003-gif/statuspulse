#!/bin/bash
set -euo pipefail

# Install k3s: a lightweight, single-binary Kubernetes
curl -sfL https://get.k3s.io | sh -
