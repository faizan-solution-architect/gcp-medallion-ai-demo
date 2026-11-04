# =====================================================================
# Shortcuts for running the platform. Every target is a command you could
# also type yourself. You do NOT need to activate the venv for these:
# they call .venv/bin/python directly.
#
#   make on     start everything: load data (init or advance), then open the chatbot
#   make chat   open the chatbot only (no new data)
#   make off    wipe all data back to zero (infrastructure is kept)
# =====================================================================
PY := .venv/bin/python
SHELL := /bin/bash

.PHONY: help on chat off status setup check test bootstrap secrets init advance dag ai deploy evals teardown _venv

help:       ## list the commands
	@grep -E '^[a-z_-]+:.*##' Makefile | sed 's/:.*## /\t/' | expand -t 12

_venv:
	@test -x $(PY) || { echo "No .venv found. Run: make setup"; exit 1; }
	@test -f config.env -a -f .env || { echo "config.env or .env missing (see config.env.example / .env.example)"; exit 1; }

on: _venv   ## load data (init if empty, else advance), then open the chatbot
	@if $(PY) -m extractor status | grep -q "No replay yet"; then \
	  echo "==> No data yet: running the first load (init)"; \
	  $(PY) -m ops.run_pipeline init; \
	else \
	  echo "==> Data already loaded: delivering the next batch (advance)"; \
	  $(PY) -m ops.run_pipeline advance; \
	fi
	@$(MAKE) --no-print-directory chat

chat: _venv ## open the chatbot locally at http://localhost:8501 (Ctrl+C to stop)
	@$(PY) -m pip install -q -r chatbot/requirements.txt
	@echo "==> Starting the chatbot. Stop it with Ctrl+C."
	@set -a; source ./config.env; source ./.env; set +a; \
	cd chatbot && ../$(PY) -m streamlit run app.py

off: _venv  ## delete ALL data and recreate empty datasets (keeps infrastructure)
	@echo "==> Wiping all data back to zero"
	$(PY) -m ops.reset --yes
	@echo "==> Off. Run 'make on' to start again from zero."

status: _venv ## replay clock, batch reconciliation, data-quality scorecard
	$(PY) -m ops.run_pipeline status

setup:      ## create the virtual environment and install everything
	python3.12 -m venv .venv
	$(PY) -m pip install -r requirements.txt -r chatbot/requirements.txt

check:      ## are the tools installed?
	bash scripts/00_check_prereqs.sh

test: _venv ## offline tests + Dataform compile
	$(PY) -m pytest -q
	cd dataform && dataform compile > /dev/null && echo "dataform compiles"

bootstrap:  ## create all GCP infrastructure (safe to rerun)
	bash scripts/01_bootstrap.sh

secrets:    ## store the Gemini key and passcode in Secret Manager
	bash scripts/02_secrets.sh

init: _venv     ## first load only (no chatbot)
	$(PY) -m ops.run_pipeline init

advance: _venv  ## next batch only (no chatbot)
	$(PY) -m ops.run_pipeline advance

dag: _venv  ## rerun Dataform only
	$(PY) -m ops.run_pipeline dag

ai: _venv   ## run the AI step only
	$(PY) -m ops.run_pipeline ai

deploy:     ## build and deploy the chatbot to Cloud Run
	bash scripts/deploy_chatbot.sh

evals: _venv ## score the chatbot
	$(PY) -m evals.run_evals

teardown:   ## delete everything this project created in GCP
	bash scripts/99_teardown.sh
