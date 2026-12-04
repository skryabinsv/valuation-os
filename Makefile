.PHONY: test check eval-reference eval-bad eval-retrieval index

test:            ## тесты скриптов и самопроверка golden set
	python3 -m pytest -q

check: test index eval-reference eval-retrieval

index:           ## каждый файл описан в index.md
	python3 scripts/build_index.py --check

eval-reference:  ## эталонные ответы проходят все проверки
	python3 scripts/evaluate_answers.py --golden evals/golden_set.example.jsonl --transcripts evals/examples/reference_transcripts.jsonl

eval-bad:        ## типичные ошибки ловятся (ожидаемо завершается с кодом 1)
	-python3 scripts/evaluate_answers.py --golden evals/golden_set.example.jsonl --transcripts evals/examples/bad_transcripts.jsonl --only-answered --verbose

eval-retrieval:  ## качество поиска и вклад index.md
	python3 scripts/evaluate_retrieval.py --golden evals/golden_set.example.jsonl --k 3
