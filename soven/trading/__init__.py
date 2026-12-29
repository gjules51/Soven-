"""
SOVEN trading desk: paper trading only.

Eight jobs, each one module of plain code (no AI decides a trade):

    SCOUT     scout.py     finds at most 10 leads a night
    ANALYST   analyst.py   turns each lead into one testable idea card
    QUANT     quant.py     backtests it on the oldest 70% at double costs
    SKEPTIC   skeptic.py   opens the locked 30% once; six gates; PASS or KILL
    RISK      risk.py      sizes and checks every order against desk/risk.yaml
    EXECUTOR  executor.py  fills orders on the paper account
    AUDITOR   auditor.py   health checks, desk/KILL, Sunday's lesson
    CHIEF     chief.py     runs the night in order and writes desk/brief.md

There is no broker connection in this package: it cannot place a real order.
See docs/trading-desk.md.
"""
