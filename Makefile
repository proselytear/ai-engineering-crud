COMPOSE ?= docker compose
CHECKS = doctor smoke first-note test test-unit test-integration test-e2e test-architecture \
         test-property test-mutation test-load ci verify release-check

.PHONY: up build ps logs down lab study shell $(CHECKS)

up:
	$(COMPOSE) up -d --build --wait

build:
	$(COMPOSE) --profile tools build

ps logs:
	$(COMPOSE) $@ app

down:
	$(COMPOSE) --profile tools down

shell:
	$(COMPOSE) run --rm crud-shell

lab study:
	$(COMPOSE) run --rm $@ $(ARGS)

$(CHECKS):
	$(COMPOSE) run --rm tools $@
