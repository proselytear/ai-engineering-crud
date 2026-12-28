DC = docker compose
RUN = $(DC) run --rm
PHASES = policy-test policy-demo secured-run vault-demo access-test agent-demo memory-demo eval-platform eval-project eval-regression eval-test
CHECKS = doctor smoke first-note test test-unit test-integration test-e2e test-architecture test-mutation test-property test-load ci verify release-check
.PHONY: init up up-full ps down logs security-up agents-up inference-up memory-up observability-up evals $(PHASES) $(CHECKS) project-check run observe access-trace route lab study
up:
	$(DC) up -d --build --wait app
init:
	$(DC) build app tools lab harness
$(CHECKS):
	$(RUN) tools $@
$(PHASES):
	$(RUN) --build $@
security-up:
	$(DC) --profile security up -d --wait opa access-db vault
agents-up:
	$(RUN) hermes --version
	$(RUN) --build beads ready
memory-up:
	$(DC) up -d --wait hindsight
observability-up:
	$(DC) --profile observability up -d --wait collector grafana
	$(RUN) telemetry-ready
inference-up:
	$(DC) up -d --wait ollama
up-full: up security-up observability-up inference-up memory-up agents-up
evals: eval-platform eval-project eval-regression
project-check:
	PROJECT=../ai-engineering-crud $(RUN) --build harness validate --project /project
run:
	PROJECT=../ai-engineering-crud $(RUN) --build harness
observe: security-up observability-up
	$(RUN) --build observed
access-trace: security-up observability-up access-test
	$(RUN) audit-export
route:
	$(RUN) lab rehearse.py
lab study:
	$(RUN) $@ $(ARGS)
ps:
	$(DC) ps -a
logs:
	$(DC) logs --tail 50
down:
	$(DC) --profile "*" down
.PHONY: eval-summary
eval-summary: observability-up evals
	$(RUN) eval-summary
