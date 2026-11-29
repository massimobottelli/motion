# AI_WORKFLOW.md

# AI-Assisted Development Workflow

## 1. General principle

The coding agent must work incrementally.

It must not rewrite the entire application when a task requires a localized change.

## 2. Before starting a task

The agent must:

1. Read AGENTS.md.
2. Read the relevant documentation.
3. Inspect the current implementation.
4. Identify affected files.
5. Identify dependencies.
6. Identify potential breaking changes.

## 3. Task implementation format

For every task, provide:

### Objective
What must be implemented.

### Current state
What already exists.

### Proposed solution
How the implementation will work.

### Files affected
List of files to create or modify.

### Risks
Potential regressions or technical limitations.

### Validation
Tests and manual checks.

## 4. Implementation rules

- Implement one coherent feature at a time.
- Avoid unrelated refactoring.
- Keep changes small.
- Do not duplicate existing functionality.
- Reuse existing types and services.
- Validate external inputs.
- Add tests for new behavior.
- Update documentation when necessary.

## 5. Computer vision-specific workflow

Before changing a pose estimation model:

1. Inspect the current landmark schema.
2. Verify model output semantics.
3. Verify coordinate conventions.
4. Verify confidence semantics.
5. Test on representative videos.
6. Compare outputs with the existing pipeline.
7. Document model-specific assumptions.

Never assume two models use identical landmark ordering or coordinate systems.

## 6. Frontend-specific workflow

Before changing the 3D viewer:

1. Inspect animation data types.
2. Verify frame indexing.
3. Verify camera state.
4. Verify coordinate conventions.
5. Preserve timeline behavior.
6. Check rendering performance.

Avoid unnecessary re-creation of geometries and materials.

## 7. Backend-specific workflow

Before changing video processing:

1. Check resource cleanup.
2. Check model lifecycle.
3. Check timestamp generation.
4. Check error propagation.
5. Check memory consumption.
6. Check job status transitions.

## 8. Final response format

After completing a task, report:

- Implemented functionality.
- Files changed.
- Architectural impact.
- Tests executed.
- Test results.
- Known limitations.
- Suggested next task.

Never claim that tests passed unless they were actually executed.

## 9. Git discipline

Prefer small, focused commits.

Suggested commit naming:

- feat: add temporal pose smoothing
- fix: correct skeleton coordinate orientation
- test: add animation serialization tests
- refactor: separate pose processing service
- docs: update animation data contract

Do not commit:
- Uploaded user videos.
- Temporary processing files.
- Model files unless explicitly intended.
- API credentials.
- Local environment files.

## 10. Mandatory principle

Correctness of the motion data takes priority over visual polish.

The application must distinguish between:
- Detected observations.
- Estimated 3D positions.
- Interpolated positions.
- Missing observations.

These categories must never be silently conflated.