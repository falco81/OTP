#!/bin/bash
# The two root helpers, once a second. helpers.sh VERSION
V=${1:?version}
# the data checksums job runs this version's CLI, not /usr/local/bin/otp (1.0.371)
export OTP_PGSUMS_CLI="python3 -I /home/claude/build/out/otp-$V/otp.py"
export OTP_PGTUNE_CLI="python3 -I /home/claude/build/out/otp-$V/otp.py"
while true; do
  for n in a b; do
    ( . /home/claude/work/hasb/env.sh $n
      python3 -I /home/claude/build/out/otp-$V/deploy/otp_web.py >>$S/$n/helper.log 2>&1 )
  done
  sleep 1
done
