# Bidirectional trace
|Requirement|Surface and observable|Task and proof|
|---|---|---|
|1,2|write/run, error retry, inspect snapshot|A VM limits + C rollback|
|3|run/demo worlds generations workers select seed, ancestry and arms|C schedule and selection|
|4|training, public retry, final scoring|C oracle and lock|
|5|model budget tries, diagnostic, usage|B fake and local QA + C admission|
|6|file, progress, error, verify and report|D CLI corruption and interruption|
|7|report --inspect, costs and paired results|D CLI and guide|
No missing surfaces. A→1,2 B→5 C→1–5 D→6,7. CLI is native text. Table chosen over mock event stream for summary, stream retained during runs.
