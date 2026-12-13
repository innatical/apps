FROM alpine:3.25.0@sha256:69447917796609cfd4bc55d0e4989e311549510ca3c5ee4eb768e25dce5f78bc

ARG PB_VERSION=0.40.6
ARG PB_SHA256_AMD64=0e1f609158ed945f809f8a02ae012aa0427129c66ebb63c1aee76f2c0309373f
ARG PB_SHA256_ARM64=d22c66ceb67ca92b7d767f36d826e848a276bcfa3c197ead20bf87c42208984f
ARG TARGETARCH

RUN apk add --no-cache ca-certificates unzip \
    && adduser -D -H -u 1000 pocketbase

ADD https://github.com/pocketbase/pocketbase/releases/download/v${PB_VERSION}/pocketbase_${PB_VERSION}_linux_${TARGETARCH}.zip /tmp/pb.zip

RUN case "$TARGETARCH" in \
        amd64) sum="$PB_SHA256_AMD64" ;; \
        arm64) sum="$PB_SHA256_ARM64" ;; \
        *) echo "unsupported architecture $TARGETARCH" >&2; exit 1 ;; \
    esac \
    && echo "$sum  /tmp/pb.zip" | sha256sum -c - \
    && unzip /tmp/pb.zip pocketbase -d /pb \
    && rm /tmp/pb.zip \
    && mkdir /pb/pb_data /pb/pb_public /pb/pb_hooks /pb/pb_migrations \
    && chown -R pocketbase:pocketbase /pb

COPY --chmod=755 start.sh /pb/start.sh
COPY --chown=1000:1000 index.html /pb/pb_public/index.html

USER pocketbase
WORKDIR /pb
EXPOSE 8080
ENTRYPOINT ["/pb/start.sh"]
