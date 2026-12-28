FROM maven:3.9.11-eclipse-temurin-21 AS jdk
FROM grafana/k6:2.1.0 AS k6

FROM python:3.11-bookworm AS tools
COPY --from=jdk /opt/java/openjdk /opt/java/openjdk
COPY --from=k6 /usr/bin/k6 /usr/local/bin/k6
COPY docker/entrypoint.py /opt/entrypoint.py
ENV JAVA_HOME=/opt/java/openjdk PATH="/opt/java/openjdk/bin:${PATH}" \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN mkdir -m 1777 /cache && git --version && java -version && k6 version
WORKDIR /workspace
ENTRYPOINT ["python3", "-I", "/opt/entrypoint.py"]
CMD ["python3", "docker/run.py", "doctor"]

FROM jdk AS build
WORKDIR /build
COPY app/pom.xml .
COPY app/src src
RUN --mount=type=cache,target=/root/.m2 mvn -B -ntp -DskipTests package

FROM eclipse-temurin:21-jre AS app
WORKDIR /app
COPY --from=build /build/target/notes-api-1.0.0.jar ./notes.jar
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=5s --timeout=3s --start-period=30s --retries=5 \
    CMD curl -fsS --max-time 2 http://127.0.0.1:8080/notes >/dev/null || exit 1
ENTRYPOINT ["java", "-jar", "notes.jar", "--server.address=0.0.0.0"]
