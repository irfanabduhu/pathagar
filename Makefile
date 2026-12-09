.PHONY: test prepare build dev clean check

HUGO_BASE_URL ?= /

## Run Python unit tests and content validation
test:
	python3 -m unittest discover -s tests -v

## Validate books/ and generate Hugo content/data files
prepare:
	python3 scripts/build_site.py --validate

## Full static build (Python prep + Hugo + optional Pagefind search index)
build: test prepare
	hugo --source site --minify --baseURL "$(HUGO_BASE_URL)"
	@if command -v pagefind >/dev/null 2>&1; then \
		pagefind --site site/public; \
	elif command -v npx >/dev/null 2>&1; then \
		npx --yes pagefind@1.6.0 --site site/public; \
	else \
		echo "Note: pagefind not installed; skipping search index."; \
	fi

## Prepare and run local Hugo dev server (http://localhost:1313)
dev: prepare
	hugo server --source site --buildDrafts --disableFastRender

## Fast content & test check before committing
check: test prepare

## Remove generated Hugo build files
clean:
	rm -rf site/content site/data site/public site/resources site/.hugo_build.lock
