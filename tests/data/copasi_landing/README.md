# An event which sets a trigger exactly to its threshold in COPASI

`reset.xml` is the antimony model

```
model reset
  X = 5
  X' = 1
  n = 0
  E: at (time > 1), t0=true: X = 0
  G: at (X > 0), t0=true: n = n + 1
end
```

written as SBML by antimony. At the time 1 the event `E` sets `X` exactly to the threshold of the trigger of `G`, which roadrunner fires once when `X` rises again (`n = 1` at the end). A time course of COPASI from 0 to 5 in 50 steps (LSODA, relative tolerance 1e-10, absolute tolerance 1e-12), run with the API of python-copasi alone, misses that crossing with 4.48.311 (`n = 0`) and fires `G` again and again at the time 1 with 4.49.312, until the run fails at `n = 50000`, which the executor reports as "CTrajectoryMethod (12): Internal step limit exceeded". `tests/simulator/test_executor_copasi.py` integrates it this way.
