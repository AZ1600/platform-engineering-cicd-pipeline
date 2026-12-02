FROM nginx/nginx-unprivileged:mainline-alpine3.24@sha256:2f67b750ab262c5821e067286dd0dc1adaee0ee8418fbe4956e751ac614b668a

COPY --chown=101:101 src/ /usr/share/nginx/html/

USER 101:101

EXPOSE 8080