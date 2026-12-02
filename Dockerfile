FROM nginx/nginx-unprivileged:mainline-alpine3.24@sha256:2f67b750ab262c5821e067286dd0dc1adaee0ee8418fbe4956e751ac614b668a

USER root

RUN apk add --no-cache \
    'busybox>=1.37.0-r32' \
    'busybox-binsh>=1.37.0-r32' \
    'ssl_client>=1.37.0-r32' \
    'libcrypto3>=3.5.10-r0' \
    'libssl3>=3.5.10-r0'

COPY --chown=101:101 src/ /usr/share/nginx/html/

USER 101:101

EXPOSE 8080