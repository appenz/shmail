.PHONY: test clean

test:
	uv run pytest -v

clean:
	rm -rf .pytest_cache
	find . -type d -name __pycache__ -exec rm -rf {} +
