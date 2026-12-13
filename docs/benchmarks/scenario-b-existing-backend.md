# Scenario B — Existing backend

Use a fixed repository snapshot with an existing API and database but no finished frontend/admin UI. Ask the agent to inventory contracts, identify gaps, add an operator-facing admin interface, and preserve existing behavior.

**Acceptance checks:** API map supported by code references; authorization and data ownership mapped; feature inventory confirmed against existing routes/tests; frontend/admin uses existing contracts or identifies required API changes; regression checks run; migration and deployment assumptions documented.

Compare baseline and Fiola runs with the same model and tools. Score the shared [scorecard](scorecard.md).
