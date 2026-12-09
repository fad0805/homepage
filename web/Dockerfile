# Node 22.24.0 is the December 2026 security release. Docker Hub has not
# published the patched node:22 image yet, so the official binary is installed
# by web/docker/install-node.sh. Remove the install steps once
# node:22.24.0 / node:22.24.0-alpine are available.
ARG NODE_VERSION=22.24.0
ARG NODE_GLIBC_SHA256=d97f6cf3dcda8aac8401ffc168b0e6b6debb387a10816752e40e4bc88de33fa2
ARG NODE_MUSL_SHA256=c2f57509e3fc2d1582f2a5ce59c8bac8fbc09668ca1527e8568ecbcb7e32ee49

FROM --platform=linux/amd64 node:22 AS builder

ARG NODE_VERSION
ARG NODE_GLIBC_SHA256
ARG NODE_MUSL_SHA256

COPY docker/install-node.sh /usr/local/bin/install-node
RUN chmod +x /usr/local/bin/install-node && \
    install-node "$NODE_VERSION" "$NODE_GLIBC_SHA256" "$NODE_MUSL_SHA256" && \
    rm /usr/local/bin/install-node

# Installation of dependencies
RUN apt update && \
    apt install -y make g++

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm install
COPY . .

RUN npm run build

# Set runner image
FROM --platform=linux/amd64 node:22-alpine AS runner

ARG NODE_VERSION
ARG NODE_GLIBC_SHA256
ARG NODE_MUSL_SHA256

COPY docker/install-node.sh /usr/local/bin/install-node
RUN chmod +x /usr/local/bin/install-node && \
    install-node "$NODE_VERSION" "$NODE_GLIBC_SHA256" "$NODE_MUSL_SHA256" && \
    rm /usr/local/bin/install-node && \
    (apk del xz >/dev/null 2>&1 || true)

WORKDIR /app

COPY --from=builder /app/node_modules ./node_modules
COPY --from=builder /app/package.json ./package.json
COPY --from=builder /app/.next ./.next
COPY --from=builder /app/public ./public
COPY --from=builder /app/app ./app
COPY --from=builder /app/components ./components
COPY --from=builder /app/next.config.ts ./next.config.ts

RUN chown -R node:node /app
USER node

EXPOSE 3000

CMD ["npm", "start"]
