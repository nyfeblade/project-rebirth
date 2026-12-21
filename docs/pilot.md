# Local pilot · 2026-12-20

One Qwen3 8B world, five generations, one training worker, two attempts, seed 7. The completed run is in examples/qwen.jsonl. Verify with the command in the README.

|Condition|Passes|Model calls|Tokens|Seconds|Fuel|Attempts using unchanged functions|
|---|---:|---:|---:|---:|---:|---:|
|Training|1/5|9|3,313|19.04|212|0|
|Inherited|1/5|9|3,792|27.88|2,260|1|
|Empty|1/5|9|3,357|21.62|2,544|0|
|Equipped|2/5|8|3,641|20.15|6,368|1|

All three arms solved double total. Equipped also solved filtering and appending the original sum. The agent created this recursive definition during training.

```
sum_list(x) = len(x) if len(x)==0 else x[0]+sum_list(x[1:])
```

The next agent emitted the same definition verbatim and called it in 2*sum_list(x). Empty independently produced a different recursion from the other end of the list. The inherited treatment tied empty on every evaluation, spending 7,105 tokens with training included against 3,357. There was no evidence here of a productivity gain. The equipped agent wrote fresh code for the filtering task. Availability of functions may influence generation even when they are never invoked.

Many invalid attempts referenced a function as a variable or assumed a builtin. This pilot measures facility with the tiny language as well as tool invention. A development run using the earlier prompt and generator achieved 0/3 inherited, 0/3 empty and 1/3 equipped. After inspecting failures the builder clarified that functions must be defined, summation has no builtin and recursion must terminate. One public example also varies by seed. These development observations are exploratory. The same tasks informed prompt tuning. Future confirmation needs untouched tasks, multiple independent runs and cost matching.

## QA record
The project began with zero tests. Missing modules failed first, then regression cases caught overlapping hidden examples, inadequate history combination, nonprintable source, excess response length and insufficient prompt variation. All 25 tests passed on Python 3.15. Type checking, compilation, fatal-error lint checks and local CLI replay passed. Independent interpreter review exercised 74 targeted cases, three exhaustion probes and 5,000 randomized inputs. The scripted three-world, four-worker, five-generation check passed 60 training and 45 evaluation tasks. Those successes test the machinery only.
