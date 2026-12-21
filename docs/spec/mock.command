#!/bin/sh
echo "Genesis / transcript preview     example data"
echo "demo FILE | run FILE [--model qwen3:8b --seed 7 --worlds 2 --generations 3 --workers 1 --tries 2 --budget 500 --select] | report FILE [--inspect] | verify FILE"
while read -p 'preview > ' action; do
case "$action" in
run*|demo*) echo '1 / 1   train   total   pass  +total
1 / 1   inherit   double total   pass  reused total' ;;
report*) echo 'arm       pass   calls  tokens  seconds  fuel  reuse
inherit    1/1       1      90      1.5   120      1
empty      0/1       2     200      3.2    12      0
equipped   1/1       1     110      1.9    92      1
train      1/1       1     100      1.9    42      0
paired vs empty 1/0/0   vs equipped 0/1/0
inspect   total(x) = x[0]+total(x[1:]) if len(x) else 0' ;;
verify*) echo 'Verified • replay matched' ;;
quit) break;;
*) echo 'Error • invalid arguments or incomplete run' ;;
esac
done
