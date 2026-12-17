@rem D3 + 20-lot overlay gate (scoring only), look 1 capped, best-row cells.
@rem Start again after a restart. Output: rsi_runs\out\p_20261206, log: rsi_runs\p11_d3_cap20.log
set OMP_NUM_THREADS=1
set PYTHONUTF8=1
set PYTHONUNBUFFERED=1
set RAY_ENABLE_UV_RUN_RUNTIME_ENV=0
set RAY_DEFAULT_OBJECT_STORE_MAX_MEMORY_BYTES=2000000000
set CDA_LOG_LEVEL=WARNING
set MPLCONFIGDIR=%~dp0tmp\mpl
set RUNS=%~dp0
set ROOT=%RUNS%..
set TEMP=%RUNS%tmp
set TMP=%RUNS%tmp
set CDA_RSI_TEST_LOG=%RUNS%home\.cda_rsi\test_access.jsonl
set USERPROFILE=%RUNS%home
set PY=%ROOT%\rsi_venv\Scripts\python.exe
set P=%RUNS%out\p_20261206
if not exist "%P%\l0" mkdir "%P%\l0"
cd /d %ROOT%\rsi_src\cda_rsi
"%PY%" "%RUNS%p11_d3_cap20.py" >> "%RUNS%p11_d3_cap20.log" 2>&1
