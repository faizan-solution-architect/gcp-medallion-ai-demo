# Shortcuts. Each line is just the command you could type yourself.
.PHONY: setup check bootstrap secrets init advance dag ai status reset deploy evals test teardown

setup:      ## create the Python virtual environment
	python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
check:      ## are the tools installed?
	bash scripts/00_check_prereqs.sh
bootstrap:  ## create all GCP infrastructure
	bash scripts/01_bootstrap.sh
secrets:    ## store Gemini key + passcode in Secret Manager
	bash scripts/02_secrets.sh
init:       ## from zero: initial snapshot + full pipeline
	python -m ops.run_pipeline init
advance:    ## next batch of changes + full pipeline
	python -m ops.run_pipeline advance
dag:        ## re-run Dataform only
	python -m ops.run_pipeline dag
ai:         ## run the AI step only
	python -m ops.run_pipeline ai
status:     ## clock, batch log, data-quality scorecard
	python -m ops.run_pipeline status
reset:      ## delete all data, keep infrastructure
	python -m ops.reset
deploy:     ## build + deploy the chatbot to Cloud Run
	bash scripts/deploy_chatbot.sh
evals:      ## score the chatbot
	python -m evals.run_evals
test:       ## offline tests
	pytest -q tests chatbot/tests && cd dataform && dataform compile > /dev/null && echo "dataform compiles"
teardown:   ## delete everything this project created
	bash scripts/99_teardown.sh
