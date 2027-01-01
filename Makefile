.PHONY: ollama langfuse comparar audit backup restore up down reset logs ps check lint test eval spec portal gates demo load e2e capturas diagramas tools histories

TESTS = docker compose run --rm --no-deps tests

up: ## Construye y arranca todo; termina cuando está listo
	docker compose up --build -d --wait
	@echo
	@echo "  Portal ........ http://localhost:3000"
	@echo "  Temporal UI ... http://localhost:8233"
	@echo "  MinIO ......... http://localhost:9001  (aipadmin / aipadmin-dev-only)"
	@echo

ollama: ## Arranca Ollama y descarga un modelo local: make ollama MODEL=qwen3.5:4b
	docker compose up -d --wait ollama
	docker compose exec ollama ollama pull $(or $(MODEL),qwen3.5:4b)

langfuse: ## Arranca Langfuse (http://localhost:3001) y le envía una copia de las llamadas a la IA
	LANGFUSE_URL=http://langfuse:3000 docker compose --profile langfuse up --build -d --wait
	@echo
	@echo "  Langfuse ...... http://localhost:3001  (demo@aip.local / langfuse-dev-only)"
	@echo

comparar: ## Compara modelos en Langfuse con el Golden Dataset de lectura: make comparar MODELOS="perfecto inventor"
	docker compose run --rm --no-deps langfuse-compare $(MODELOS)

down: ## Para los servicios y conserva los datos
	docker compose --profile langfuse down

reset: ## Para los servicios y borra todos los datos de la demo
	docker compose --profile langfuse down -v

backup: ## Para todo, copia los datos y las claves a data/backups y vuelve a arrancar
	./scripts/backup.sh copiar "data/backups/$$(date +%Y%m%d-%H%M%S)"

restore: ## Recupera una copia en una plataforma vacía: make restore DIR=data/backups/<copia>
	./scripts/backup.sh restaurar "$(DIR)"

logs:
	docker compose logs -f --tail=100

ps:
	docker compose ps

check: lint test eval spec portal audit ## Todos los controles, los mismos que CI

tools:
	docker compose build tests

lint: tools ## Estilo, eval prohibido y formato
	$(TESTS) sh -c "ruff check --no-cache . ../scripts ../herramientas/catastro ../integraciones/ejemplo_broker && ruff format --no-cache --check . ../scripts ../herramientas/catastro ../integraciones/ejemplo_broker && vulture aip --min-confidence 80 --ignore-names cls"

test: tools ## Reglas, seguridad, workflows, arquitectura y documentación
	$(TESTS)

eval: tools ## Los Golden Datasets: 25 casos de decisión, 26 de lectura, 11 de Investigación, 43 de Clasificación y 284 preguntas a los agentes de apoyo
	$(TESTS) sh -c "python -m aip.evals.runner && python -m aip.evals.reading && python -m aip.evals.research && python -m aip.evals.classification && python -m aip.evals.language"

spec: ## Valida las especificaciones y los cambios de OpenSpec
	docker compose run --rm spec

portal: ## Tipos y compilación del portal
	docker compose build portal

# CVE-2026-137940 (pillow 13.0.0): sin versión corregida a 2026-12-28. Quita la excepción cuando la haya.
audit: tools ## Vulnerabilidades conocidas en las dependencias
	$(TESTS) pip-audit -r requirements.txt --ignore-vuln CVE-2026-137940
	docker run --rm -v "$(CURDIR)/frontend:/app:ro" -w /app node:22-alpine npm audit --package-lock-only

gates: tools ## Rompe cada regla a propósito y exige que su control falle
	$(TESTS) python ../scripts/test_gates.py

histories: tools ## Graba los historiales de la versión de workflow actual (una vez por versión)
	docker compose run --rm --no-deps --user "$$(id -u):$$(id -g)" -e PYTHONPATH=.:tests \
		-v "$(CURDIR)/backend/tests/histories:/out" tests python tests/record_histories.py /out

demo: ## Recorre todos los flujos por API (requiere make up)
	docker compose run --rm --no-deps demo

load: ## Envía 100 expedientes a la vez y mide colas, ritmo y conexiones (requiere make up)
	docker compose run --rm --no-deps load

e2e: ## Recorre el guion en un navegador y guarda capturas en data/evidence (requiere make up)
	docker compose build e2e
	docker compose run --rm --no-deps e2e

capturas: ## Rehace las imágenes de docs/capturas (requiere make reset y make up)
	docker compose build e2e
	docker compose run --rm --no-deps -v "$(CURDIR)/docs/capturas:/capturas" e2e node capturas.mjs

diagramas: ## Dibuja las imágenes de docs/diagramas a partir de sus .mmd
	docker compose build e2e
	docker compose run --rm --no-deps -v "$(CURDIR)/docs/diagramas:/diagramas" e2e node diagramas.mjs
