"""Live market data and live validation (plan §11).

Phase 0: the recorder and the market-data source interface (`sources`, `recorder`).
Phase 6: book rebuilding (`book`), the sim adapter (`adapter`), the shadow broker and fill
models (`shadow`), baselines (`strategies`), the risk manager (`risk`), live metrics
(`metrics`), pre-registration (`registry`), the shadow runner (`shadow_run`, V0 and V1), the
broker interface and IBKR paper connector (`broker`, `ibkr`) and the V2 plumbing check
(`paper_check`)."""
