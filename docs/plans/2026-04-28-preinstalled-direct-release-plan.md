# Preinstalled Direct Release Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Build a preinstalled direct-release package that does not run pip on site and always points bundled model paths at package-local assets.

**Architecture:** Keep a root delivery folder with lightweight launchers plus a fully prepared `runtime/` subtree. Preinstall Python dependencies into bundled `runtime/python-runtime` during packaging, rewrite config asset paths to package-relative locations, and reuse the existing install script in an in-place initialization mode for first-run credential bootstrap and preflight.

**Tech Stack:** Python 3.12, PowerShell 5.1, existing distribution helpers, offline wheelhouse.

---

### Task 1: Add failing packaging tests
- Cover model path rewrite to bundled relative asset paths.
- Cover direct-release scaffold expectations for `runtime/` and in-place initialization/start launchers.

### Task 2: Implement package-local asset rewriting
- Update distribution helpers to copy bundled model assets and rewrite config paths to relative runtime locations.

### Task 3: Implement direct preinstalled bundle builder
- Add a dedicated builder that stages `runtime/`, copies bundled Python, seeds pip, installs dependencies from a supplied wheelhouse, and emits root launchers/readme.

### Task 4: Reuse install/start scripts for in-place runtime
- Extend runtime scripts so first-run bootstrap/preflight works without copy/install, and start script prefers bundled `python-runtime`.

### Task 5: Verify and publish package
- Run focused bundle tests.
- Build new package under `E:\设备房`.
- Simulate extract-to-`F:\` first-run initialization and startup smoke checks.
