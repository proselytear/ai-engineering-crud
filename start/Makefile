.PHONY: init harness evals

init:
	mkdir -p workspace
	docker compose run --rm init

harness evals:
	docker compose run --rm init $@
