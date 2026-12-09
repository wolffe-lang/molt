FROM docker.io/library/ubuntu:24.04@sha256:534baea6a22c03a63003dbc8dbe78fe34bc0d7e595d9a9dc9834884ff530eb55
# Every package comes from one dated Ubuntu snapshot, so the image, and with it
# the oracle's libc (scent-oracle.toml glibc_line), cannot move with the live
# archive. This snapshot resolves the same package closure the oracle's pins
# were measured and verified with in October. TLS trust for the snapshot is
# its own ca-certificates package, kept in the tree by digest; nothing is
# fetched before apt, and a failed index update stops the build.
ARG BUILD_CPUS=0
COPY bootstrap/ca-certificates_20260816ubuntu0.24.04.2_all.deb /pins/bootstrap-ca.deb
# The snapshot mirror sometimes answers 503 or stalls. Each network fetch is
# retried by ci/apt-retry (5 attempts, pauses 30+60+90+120 s) and every
# attempt is bounded by timeout: the index update 240 s, the package fetch
# 900 s, each plus 30 s to kill. Worst case 2 ladders:
# 5*270+300 + 5*930+300 = 6600 s (110 min); the last failure names itself as
# a fetch failure (exit 75), never a gate verdict. The install itself only
# unpacks already fetched archives (--no-download). ci/oracle-image-test.py
# holds the CI image step's budget to this ladder. (howl bb2aa6d's shape.)
COPY apt-retry /pins/apt-retry
RUN taskset -c "$BUILD_CPUS" sh -ec ' \
  snapshot=20261024T000000Z; \
  packages="build-essential binutils clang lld ca-certificates curl git gnupg info python3 texinfo time xz-utils"; \
  export DEBIAN_FRONTEND=noninteractive; \
  printf "%s\n" "Acquire::Retries \"5\";" "Acquire::http::Timeout \"60\";" "Acquire::https::Timeout \"60\";" > /etc/apt/apt.conf.d/80-retries; \
  for read in 1 2; do printf "%s  %s\n" f9fbacd417b515450b831032cc39d18059e9874e67525679a43c16071dabf9a0 /pins/bootstrap-ca.deb | sha256sum -c -; done; \
  dpkg-deb -x /pins/bootstrap-ca.deb /pins/bootstrap-ca; \
  mkdir -p /etc/ssl/certs; \
  find /pins/bootstrap-ca/usr/share/ca-certificates -name "*.crt" -type f -exec cat {} + > /etc/ssl/certs/ca-certificates.crt; \
  test -s /etc/ssl/certs/ca-certificates.crt; \
  sh /pins/apt-retry 5 timeout --kill-after=30 240 apt-get -o APT::Update::Error-Mode=any update --snapshot "$snapshot"; \
  sh /pins/apt-retry 5 timeout --kill-after=30 900 apt-get --snapshot "$snapshot" install --download-only -y --no-install-recommends $packages; \
  apt-get --snapshot "$snapshot" install --no-download -y --no-install-recommends $packages; \
  dpkg-query -W | tr "\t" "=" | sort > /opt/oracle-packages.txt; \
  rm -rf /var/lib/apt/lists/* /pins'
ENV LC_ALL=C CARGO_INCREMENTAL=0
WORKDIR /work
