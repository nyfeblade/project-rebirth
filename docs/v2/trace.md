# Trace matrix • operator action to requirement to build and proof

|Surface|Requirements|Track|Evidence required|
|---|---|---|---|
|setup, docker doctor, cleanup|R04 R05 R10|B|approved image, local socket, negative inspect, actual removal|
|qualify and profile schema|R02 R03 R04 R05 R10|C D|two real native CLIs, third client, fake and real provider, mismatch rejection|
|run benchmark|R02 R05 R11|D|old replay plus supervised benchmark|
|run objective|R01 R06 R07 R08|A E|transaction, multi-worker, stored code, new objective, hidden probes|
|run tool session, mcp|R03 R05 R09|F|stdio lifecycle, disposable live client and restricted capability|
|inspect, resume, export|R06 R07 R10 R11|A E G|stored code origin, fork, restore, exclusive paths, escaped output|
|verify, compare|R07 R08 R10 R11|E G|offline regrade and negative tamper, matched controls, measured usage|
|errors, budget, exit and cleanup|R04 R05 R10 R11|B C D E F G|interruption, quota, failed model, partial and removal cases|
|release, handbook and active time record|R12 R10 R11|H|fresh install, full suite, time evidence, review, limitations|
 
Reverse lookup. R01 A/E. R02 C/D. R03 C/D/F. R04 B/C/D. R05 B/C/D/E/F/G. R06 A/E/G. R07 A/E/G. R08 A/E/G. R09 F. R10 B/C/D/E/F/G/H. R11 B/C/D/E/F/G/H. R12 H. All preview actions mapped. No missing requirements. See the [release checks and outcomes](release.md) for the evidence against each requirement.
