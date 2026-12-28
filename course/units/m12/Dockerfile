FROM openpolicyagent/opa:1.23.2-static AS opa
FROM python:3.12.10-slim-bookworm
COPY --from=opa /opa /usr/local/bin/opa
