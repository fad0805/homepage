#!/bin/sh
set -eu

# Temporary bridge until Docker Hub publishes the node:22.24.0 images.
# Installs the official Node.js binary release on top of the base image.
# If the base image already has the target line and version, it is a no-op.
#
# Usage: install-node.sh <version> <glibc-x64-sha256> <musl-x64-sha256>

version="${1:?Node.js version required}"
glibc_sha="${2:?glibc checksum required}"
musl_sha="${3:?musl checksum required}"

if [ "$(uname -m)" != "x86_64" ]; then
  echo "install-node.sh: unsupported architecture: $(uname -m)" >&2
  exit 1
fi

current="$(node -p 'process.versions.node')"
current_major="${current%%.*}"
target_major="${version%%.*}"

if [ "$current_major" != "$target_major" ]; then
  echo "install-node.sh: expected Node ${target_major}.x, found ${current}" >&2
  exit 1
fi

if node -e '
  const current = process.versions.node.split(".").map(Number);
  const target = process.argv[1].split(".").map(Number);
  if (current[1] > target[1]) process.exit(0);
  if (current[1] < target[1]) process.exit(1);
  if (current[2] >= target[2]) process.exit(0);
  process.exit(1);
' "$version"; then
  echo "Node.js ${current} already satisfies >= ${version}"
  node -v
  exit 0
fi

if [ -f /etc/alpine-release ]; then
  variant="linux-x64-musl"
  sha="$musl_sha"

  if ! command -v xz >/dev/null 2>&1; then
    apk add --no-cache xz ca-certificates
  fi

  fetch() {
    wget -qO "$1" "$2"
  }
else
  variant="linux-x64"
  sha="$glibc_sha"

  if ! command -v xz >/dev/null 2>&1 || ! command -v curl >/dev/null 2>&1; then
    apt-get update
    apt-get install -y --no-install-recommends xz-utils ca-certificates curl
  fi

  fetch() {
    curl -fsSL "$2" -o "$1"
  }
fi

url="https://nodejs.org/dist/v${version}/node-v${version}-${variant}.tar.xz"
archive="/tmp/node.tar.xz"

fetch "$archive" "$url"
echo "${sha}  ${archive}" | sha256sum -c -
xz -d "$archive"
tar -xf "/tmp/node.tar" -C /usr/local --strip-components=1
rm -f "/tmp/node.tar"
node -v
