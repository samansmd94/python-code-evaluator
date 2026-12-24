# Python Code Evaluator — Full-Stack Automated Code Evaluation Platform

**Version:** 3.0.1
**Project type:** Independent, AI-assisted software development project  
**Role:** Python Backend & Full-Stack Developer  
**Status:** v3.0.1 stable baseline; v4.0.0 proposed
**License:** MIT

## Project Overview

Python Code Evaluator is a full-stack application designed to automatically evaluate Python code against predefined test cases, generate detailed evaluation reports, and track programming performance through persistent history and dashboard analytics.

## Problem

Manually reviewing Python solutions can be time-consuming and inconsistent. Evaluating submitted code also introduces technical challenges involving execution errors, resource consumption, result accuracy, and security.

The objective was to develop a structured platform that automates this process while providing meaningful feedback and maintaining a clear separation between application logic and submitted code execution.

## Solution

The project evolved through three major versions:

- **v1.0.0:** Modular Python evaluation engine with JSON-based test cases.
- **v2.0.0:** Advanced command-line interface, function registry, validation, and reporting.
- **v3.0.0:** Full-stack web application with an interactive editor, Docker-based execution, database persistence, and analytics.
- **v3.0.1:** Maintenance update with CI verification and reproducible development tooling.
- **v4.0.0 (proposed):** Custom evaluation preparation, unified analytics and history, and a development launcher. Custom execution remains unavailable.

## Technical Architecture

- **Backend:** Python, FastAPI, Pydantic
- **Frontend:** React, TypeScript, Vite, Monaco Editor
- **Database:** SQLite, SQLAlchemy, Alembic
- **Execution environment:** Docker
- **Testing:** Pytest, Vitest
- **Version control:** Git and GitHub

The application uses a modular architecture that separates API endpoints, business logic, database operations, code execution, and frontend presentation.

## Technical Challenges and Solutions

### Execution Isolation

Submitted Python code is executed through a restricted Docker environment rather than directly inside the backend application.

### Evaluation Accuracy

The evaluation engine distinguishes incorrect answers, execution errors, timeouts, and infrastructure failures to provide meaningful and accurate reports.

### Data Persistence and Recovery

A durable evaluation lifecycle records submissions and evaluation states. Overdue evaluations can be marked as interrupted without automatically rerunning submitted code.

### User Experience

The application provides an interactive Python editor, detailed reports, searchable evaluation history, responsive layouts, and database-backed dashboard analytics.

### Software Quality

Development included automated testing, integration testing, regression testing, database migration verification, accessibility improvements, and manual browser validation.

## Results

- 130 passing Python automated tests
- 10 real Docker integration tests included in the Python test suite
- 42 passing frontend automated tests
- 172 total automated tests with zero failures or skips
- 20 completed manual browser checks
- Successful TypeScript compilation and production build
- Six professional application screenshots
- Comprehensive technical documentation
- Existing v3.0.0 source tag and MIT License

## Development Approach

The project was developed incrementally using AI-assisted software engineering, structured implementation phases, technical reviews, testing, and manual verification.

The application is intended for local, single-user use. Docker-based restrictions reduce execution risks but do not constitute production-grade hostile-code isolation.

## Key Takeaways

This project provided practical experience in Python backend development, REST API design, full-stack integration, database management, execution isolation, automated testing, software architecture, and release management.

## Project Links

GitHub Repository:
https://github.com/samansmd94/python-code-evaluator

Repository tags:
https://github.com/samansmd94/python-code-evaluator/tags
