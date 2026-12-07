.PHONY: web test serve e2e
web:      ## build web/dist/aiki.html
	cd web && python build.py
test:     ## server tests (needs DATABASE_URL pointing at a throwaway PostgreSQL)
	cd server && python -m pytest -q
serve: web ## run the server with auto-reload on http://localhost:8000
	cd server && uvicorn aiki.main:app --reload
e2e: web  ## start the fake-service server for browser tests
	cd e2e && python serve.py
