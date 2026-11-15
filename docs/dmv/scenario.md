# DMV Model Boundaries

The finite-day model in model/dmv_des.py supplies the introductory publication comparison.
Its before/after scenarios differ in arrival pattern, service time, and lunch coverage; this does not isolate one intervention effect.
The operating day is 480 minutes with 50 customers.
Configuration and comparison seeds are in config/baseline.yml.

model/kingman.py is a separate stable single-server queue approximation, retained as a reference illustration.
It must not replace the finite-day publication model.
