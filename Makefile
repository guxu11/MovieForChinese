.PHONY: help setup install dev build run dev-frontend build-frontend clean test

help:
	@echo "Movie Subtitle Platform - Makefile"
	@echo ""
	@echo "Targets:"
	@echo "  setup          - Run initial setup (install whisper.cpp, ffmpeg, etc.)"
	@echo "  install        - Install Python dependencies"
	@echo "  dev            - Start backend and frontend in development mode"
	@echo "  run            - Start backend server only"
	@echo "  dev-frontend   - Start frontend development server"
	@echo "  build-frontend - Build frontend for production"
	@echo "  clean          - Clean build artifacts"
	@echo "  test           - Run smoke test"

setup:
	@./scripts/setup.sh

install:
	@if [ ! -d "venv" ]; then \
		python3 -m venv venv; \
	fi
	@source venv/bin/activate && pip install --upgrade pip
	@source venv/bin/activate && cd backend && pip install -r requirements.txt
	@cd frontend && npm install

dev:
	@echo "Starting backend and frontend in development mode..."
	@make -j2 dev-backend dev-frontend

dev-backend:
	@source venv/bin/activate && cd backend && python main.py

dev-frontend:
	@cd frontend && npm run dev

run:
	@echo "Starting backend server..."
	@source venv/bin/activate && cd backend && python main.py

build-frontend:
	@echo "Building frontend for production..."
	@cd frontend && npm run build

clean:
	@echo "Cleaning build artifacts..."
	@rm -rf frontend/dist
	@rm -rf frontend/node_modules/.vite
	@find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	@find . -type f -name '*.pyc' -delete 2>/dev/null || true
	@find . -type f -name '*.pyo' -delete 2>/dev/null || true

test:
	@echo "Running smoke test..."
	@if [ ! -f "uploads/test.mp4" ]; then \
		if [ -f "/Users/xugu/Movies/test subtitle/Sexy Japanese Lesbian Girls - VJAV.com.mp4" ]; then \
			echo "Copying test video..."; \
			cp "/Users/xugu/Movies/test subtitle/Sexy Japanese Lesbian Girls - VJAV.com.mp4" uploads/test.mp4; \
		else \
			echo "Test video not found. Please add a test video to uploads/"; \
			exit 1; \
		fi; \
	fi
	@echo "Test video copied. Submit job via UI or API at http://localhost:8000"

lint-backend:
	@echo "Linting backend with flake8..."
	@source venv/bin/activate && pip install flake8 black 2>/dev/null || true
	@source venv/bin/activate && flake8 backend/ --max-line-length=100 || true
	@source venv/bin/activate && black --check backend/ || true

format-backend:
	@echo "Formatting backend with black..."
	@source venv/bin/activate && pip install black 2>/dev/null || true
	@source venv/bin/activate && black backend/

lint-frontend:
	@echo "Linting frontend with eslint..."
	@cd frontend && npm run lint 2>/dev/null || echo "ESLint not configured"

format-frontend:
	@echo "Formatting frontend with prettier..."
	@cd frontend && npm run format 2>/dev/null || echo "Prettier not configured"
