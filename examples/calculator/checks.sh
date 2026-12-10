#!/bin/sh
set -eu
test "$(sh sum.sh 9 4)" = "13"
test "$(sh sum.sh 0 3)" = "3"
test "$(sh sum.sh -5 2)" = "-3"
echo "3 addition checks passed"
