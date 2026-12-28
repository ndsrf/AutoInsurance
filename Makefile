.PHONY: up down reset logs ps test eval demo

up: ## Construye y arranca todo; termina cuando está listo
	docker compose up --build -d --wait
	@echo
	@echo "  Portal ........ http://localhost:3000"
	@echo "  Temporal UI ... http://localhost:8233"
	@echo "  MinIO ......... http://localhost:9001  (aipadmin / aipadmin-dev-only)"
	@echo

down: ## Para los servicios y conserva los datos
	docker compose down

reset: ## Para los servicios y borra todos los datos de la demo
	docker compose down -v

logs:
	docker compose logs -f --tail=100

ps:
	docker compose ps

test: ## Reglas, seguridad y workflows (no necesita la plataforma arrancada)
	docker compose build tests
	docker compose run --rm --no-deps tests

eval: ## Golden Dataset de 10 casos
	docker compose build tests
	docker compose run --rm --no-deps tests python -m aip.evals.runner

demo: ## Recorre todos los flujos sobre la plataforma arrancada (requiere make up)
	docker compose run --rm --no-deps demo
