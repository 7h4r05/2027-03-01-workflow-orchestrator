# blog-2027-01-03-workflow-orchestrator

Code repository for the blog post "Orchestrator-Workers: auditing an Azure
subscription in parallel".

A console application that audits an Azure environment described in Terraform
with a local Ollama model. The Orchestrator assigns resources to five areas
(network, storage, IAM, security and cost), one worker per area looks for
problems in parallel, and the results are merged into one Markdown report. The
Terraform files are sample data, so you don't need an Azure account. The post
describes the design and the code.

## Run

Prerequisites: Python 3 (tested with 3.14) and [Ollama](https://ollama.com) with
the model pulled (`ollama pull qwen3-vl:8b-instruct`).

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py sample-data/001
```

The report is printed and saved to `output/report.md`. It takes a few minutes on
an Apple M1 Pro. `sample-data/001` has planted problems, `sample-data/002` is the
same environment after hardening.

Use `--planner static` to assign resources by type instead of asking the model,
`--max-concurrency 1` to run the workers one by one, and `--fail-area iam` to see
a report with one failed worker.

The model and the Ollama address can be changed with the `OLLAMA_MODEL` and
`OLLAMA_URL` environment variables. The other settings are in `core/config.py`.

The Terraform files are read with regular expressions, not an HCL parser. They
have to be formatted with `terraform fmt`, and modules, `count` and `for_each` are
not supported.

## Tests

The tests don't need Ollama:

```bash
python -m unittest discover -s tests -v
```

## Evaluation and benchmark

`evaluate.py` compares the findings with `expected.json`, and `benchmark.py`
measures the workers with different concurrency settings. The results are in
[benchmark.md](benchmark.md).

```bash
python evaluate.py --variant static --case 001
python benchmark.py
```
