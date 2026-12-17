#!/bin/bash
# up.sh - after a container restart: the services and the mocks the tests need
# the test PKI's CRL is served on 127.0.0.1: the daemon told so (tests only, never on a real server)
mkdir -p /etc/systemd/system/otp.service.d
[ -f /etc/systemd/system/otp.service.d/zz-tests-cdp.conf ] || printf '[Service]\nEnvironment=OTP_CDP_LOCAL=1\n' > /etc/systemd/system/otp.service.d/zz-tests-cdp.conf
systemctl start postgresql mariadb php8.3-fpm nginx otp
cd /tmp/claude-0
pgrep -f "mockldap.py 3899" >/dev/null || (cd /usr/local/lib/otp/test && setsid nohup python3 mockldap.py 3899 >/tmp/claude-0/mock.log 2>&1 < /dev/null &)
pgrep -f "chal/smtpsink.py" >/dev/null || (cd /home/claude/ws/tests && setsid nohup python3 chal/smtpsink.py >/tmp/claude-0/smtpsink.out 2>&1 < /dev/null &)
pgrep -f "chal/tlssink.py" >/dev/null || (cd /home/claude/ws/tests && setsid nohup python3 chal/tlssink.py >/tmp/claude-0/tlssink.out 2>&1 < /dev/null &)
sleep 2
ss -ltn | grep -E ":(5432|3306|3899|443|2525|25) " | awk '{print $4}'
