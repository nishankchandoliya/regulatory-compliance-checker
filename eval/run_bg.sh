#!/bin/bash
# runs a long job in the background and starts it again until it is finished, the mac stays awake meanwhile
#   eval/run_bg.sh NAME command ...       for example: eval/run_bg.sh dev python -m eval.eval_checker --system full --set dev
# saved answers are not asked again, so a restart costs nothing. log: data/processed/runs/NAME.log
# stop it with: p=$(cat data/processed/runs/NAME.pid); kill $p $(pgrep -P $p)
cd "$(dirname "$0")/.." || exit 1
name=$1; shift
dir=data/processed/runs
mkdir -p $dir
if [ -f $dir/$name.pid ] && kill -0 "$(cat $dir/$name.pid)" 2>/dev/null; then
  echo "$name is running already"; exit 1
fi
export PATH="$PWD/.venv/bin:$PATH"

work() {
  for try in $(seq 1 60); do
    echo "== try $try, $(date '+%d %b %H:%M')"
    "$@" && echo "== finished, $(date '+%d %b %H:%M')" && return 0
    sleep "${WAIT:-600}"      # the free api is often busy for a while
  done
  echo "== gave up after 60 tries"
  return 1
}
export -f work
nohup caffeinate -i bash -c 'work "$@"' _ "$@" >> $dir/$name.log 2>&1 < /dev/null &
echo $! > $dir/$name.pid
echo "started, log in $dir/$name.log"
